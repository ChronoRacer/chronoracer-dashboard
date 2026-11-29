"""
ServerRace — the race on Chronoracer as the car knows it, and the two things
the car asks Relay for: the status and a start (backend/relay/client.py).

A request takes seconds and may hang until its timeout, so it never runs on
the GUI thread: refresh() and start() hand the work to `spawn` (a daemon
thread in the app) and return at once. One request at a time; a second call
while one is on its way does nothing. Screens read state() on their tick.
"""
import logging
import threading
import time
from dataclasses import replace
from typing import Callable, Optional

from backend.app.ports import ServerRaceState
from backend.kafka.gcp_secret import fetch_secret
from backend.relay.client import AccessToken, Http, RelayClient, RelayError, urllib_http
from backend.relay.ids import driver_id_from, race_id_at

log = logging.getLogger(__name__)

FAILED = "failed"


def in_thread(job: Callable[[], None]) -> None:
    threading.Thread(target=job, name="relay", daemon=True).start()


class ServerRace:
    def __init__(self, client: RelayClient, *, active_profile: Callable[[], str],
                 clock: Callable[[], float] = time.time, spawn: Callable[[Callable[[], None]], None] = in_thread):
        self._client = client
        self._active_profile = active_profile
        self._clock = clock
        self._spawn = spawn
        self._lock = threading.Lock()
        self._state = ServerRaceState()

    def state(self) -> ServerRaceState:
        with self._lock:
            return self._state

    def refresh(self) -> None:
        if self._begin("status"):
            self._spawn(self._refresh)

    def plan(self) -> tuple[str, str]:
        """A new race gets an id from the clock. A failed one keeps its id:
        Relay tries again only under the id of the active race."""
        s = self.state()
        race_id = s.race_id if s.phase == FAILED and s.race_id else race_id_at(self._clock())
        return race_id, driver_id_from(self._active_profile())

    def start(self, race_id: str, driver_id: str) -> None:
        if self._begin("start"):
            self._spawn(lambda: self._start(race_id, driver_id))

    # ── the work, off the GUI thread ─────────────────────────────────────────
    def _begin(self, what: str) -> bool:
        with self._lock:
            if self._state.busy:
                return False
            self._state = replace(self._state, busy=what)
            if what == "start":
                self._state = replace(self._state, start_error="")
            return True

    def _refresh(self) -> None:
        try:
            self._heard(self._client.status())
        except RelayError as e:
            log.warning("[relay] status: %s (%s)", e, e.__cause__ or e.status)
            self._set(error=str(e))
        finally:
            self._set(busy="")

    def _start(self, race_id: str, driver_id: str) -> None:
        try:
            answer = self._client.start(race_id, driver_id)
            log.info("[relay] start %s as %s: %s", race_id, driver_id, answer.get("phase"))
            self._heard(answer)
        except RelayError as e:
            log.warning("[relay] start %s: %s (%s)", race_id, e, e.__cause__ or e.status)
            self._set(start_error=str(e))
            if e.status == 409:                  # a race is in the way: show which
                try:
                    self._heard(self._client.status())
                except RelayError as again:
                    self._set(error=str(again))
        finally:
            self._set(busy="")

    def _heard(self, answer: dict) -> None:
        """Relay's answer to status or start becomes what is known."""
        self._set(known=True, error="",
                  race_id=answer.get("raceId") or "",
                  phase=answer.get("phase") or "",
                  ready=bool(answer.get("ready")),
                  detail=answer.get("lastError") or "")

    def _set(self, **changes) -> None:
        with self._lock:
            self._state = replace(self._state, **changes)


def from_config(cfg, *, active_profile: Callable[[], str], http: Http = urllib_http,
                spawn: Callable[[Callable[[], None]], None] = in_thread) -> Optional[ServerRace]:
    """The server race as config.py describes it: Relay at RELAY_URL, logged
    in to with the Auth0 application the car uses for Kafka. The secret comes
    from the same two places as the uplink's (backend/kafka/uplink.py), read
    only when a token is needed. None when the car has neither."""
    if cfg.KAFKA_OAUTH_CLIENT_SECRET:
        get_secret = lambda: cfg.KAFKA_OAUTH_CLIENT_SECRET   # noqa: E731
    elif cfg.CAR_SA_KEY:
        get_secret = lambda: fetch_secret(cfg.CAR_SA_KEY, cfg.GCP_PROJECT, cfg.OKTA_SECRET_NAME)  # noqa: E731
    else:
        log.warning("[relay] the race cannot be started from the car: no OKTA_CLIENT_SECRET and no "
                    "CAR_SA_KEY (the car service account key) to read it from Secret Manager")
        return None
    token = AccessToken(cfg.KAFKA_OAUTH_TOKEN_URL, client_id=cfg.KAFKA_OAUTH_CLIENT_ID,
                        audience=cfg.KAFKA_OAUTH_AUDIENCE, get_secret=get_secret, http=http)
    return ServerRace(RelayClient(cfg.RELAY_URL, token, http=http), active_profile=active_profile, spawn=spawn)
