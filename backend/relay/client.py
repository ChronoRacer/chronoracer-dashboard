"""
The car as a Relay operator: start the race on Chronoracer and ask how it is
doing (chronoracer/docs/component-relay.md).

Relay takes any Auth0 token for its audience, and the track devices share
one Auth0 application with the operator scripts
(chronoracer/docs/component-okta.md), so the client id and secret the car
already has for Kafka buy the token: one HTTPS call to Auth0 (client
credentials), kept until shortly before it expires. Auth0 counts the tokens
it issues, so a status poll must never buy its own.

Every failure — no network, no secret, a refusal from Auth0 or from Relay —
comes out as RelayError: one short line for the driver, with the technical
reason as its __cause__ for the log.
"""
import json
import time
import urllib.error
import urllib.request
from typing import Callable, Optional

HTTP_TIMEOUT_S = 10.0
TOKEN_MARGIN_S = 60.0            # a token this close to its end is replaced before use

# http(method, url, body, headers) -> (status, parsed JSON or None). Raises
# OSError when no answer came at all.
Http = Callable[..., tuple]

# Relay's own words for a refused start (chronoracer/relay/app/service.py).
REFUSALS = {
    "race cannot be started in its current state": "Wyścig już trwa na serwerze",
    "raceId does not match the active race": "Na serwerze trwa inny wyścig",
    "raceId already exists": "To ID wyścigu było już użyte — spróbuj za minutę",
}


class RelayError(Exception):
    """str() is the line the driver reads; `status` the HTTP status, None when
    no answer came."""

    def __init__(self, text: str, status: Optional[int] = None):
        super().__init__(text)
        self.status = status


def urllib_http(method: str, url: str, body: Optional[bytes], headers: dict,
                timeout: float = HTTP_TIMEOUT_S) -> tuple:
    request = urllib.request.Request(url, data=body, headers=dict(headers), method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as e:              # an answer, just not a 2xx one
        status, raw = e.code, e.read()
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


class AccessToken:
    def __init__(self, token_url: str, *, client_id: str, audience: str, get_secret: Callable[[], str],
                 http: Http = urllib_http, clock: Callable[[], float] = time.monotonic):
        self._url = token_url
        self._client_id = client_id
        self._audience = audience
        self._get_secret = get_secret
        self._http = http
        self._clock = clock
        self._value = ""
        self._good_until = 0.0

    def get(self) -> str:
        if self._value and self._clock() < self._good_until:
            return self._value
        try:
            secret = self._get_secret()
        except Exception as e:
            raise RelayError("Nie ma sekretu Auth0") from e
        if not secret:
            raise RelayError("Nie ma sekretu Auth0")
        body = json.dumps({"client_id": self._client_id, "client_secret": secret,
                           "audience": self._audience, "grant_type": "client_credentials"}).encode()
        try:
            status, answer = self._http("POST", self._url, body, {"Content-Type": "application/json"})
        except OSError as e:
            raise RelayError("Brak połączenia z Auth0") from e
        if status != 200 or not isinstance(answer, dict) or not answer.get("access_token"):
            raise RelayError(f"Auth0 nie wydało tokenu ({status})", status)
        self._value = answer["access_token"]
        self._good_until = self._clock() + float(answer.get("expires_in", 0)) - TOKEN_MARGIN_S
        return self._value

    def forget(self) -> None:
        self._value = ""


class RelayClient:
    def __init__(self, base_url: str, token: AccessToken, *, http: Http = urllib_http):
        self._base = base_url.rstrip("/")
        self._token = token
        self._http = http

    def status(self) -> dict:
        """Relay's status: {"raceId": None} with no active race, else the race
        with its phase, `ready`, `unhealthy` and `lastError`."""
        return self._call("GET", "/race/status")

    def start(self, race_id: str, driver_id: str) -> dict:
        """Ask for a new race (or, with the id of a failed one, for another
        try). Relay answers at once with phase "starting"; the infrastructure
        takes minutes."""
        return self._call("POST", "/race/start",
                          {"raceId": race_id, "initialDriverId": driver_id, "config": {}})

    def _call(self, method: str, path: str, payload: Optional[dict] = None) -> dict:
        headers = {"Authorization": "Bearer " + self._token.get()}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        try:
            status, answer = self._http(method, self._base + path, body, headers)
        except OSError as e:
            raise RelayError("Brak połączenia z serwerem") from e
        if 200 <= status < 300 and isinstance(answer, dict):
            return answer
        if status == 401:
            self._token.forget()
            raise RelayError("Serwer nie przyjął tokenu auta (401)", status)
        detail = answer.get("detail") if isinstance(answer, dict) else None
        if isinstance(detail, str) and detail:
            raise RelayError(REFUSALS.get(detail, f"Serwer odmówił: {detail}"), status)
        raise RelayError(f"Błąd serwera ({status})", status)
