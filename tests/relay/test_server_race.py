"""
ServerRace — what the car knows about the race on Chronoracer and the two
things it may ask Relay for: the status and a start. Requests run off the
GUI thread; here `spawn` runs them at once (or holds them, to look at the
state while one is on its way). The real client talks to a scripted `http`.
"""
import time
import types

import pytest

import backend.relay.server_race as server_race_mod
from backend.app.ports import ServerRaceState
from backend.relay.server_race import ServerRace, from_config
from tests.relay.fakes import (FAILED, NO_HEARTBEAT, NO_RACE, READY, STARTED, STARTING, Http, make,
                               token_answer)

NOW = time.mktime((2026, 11, 24, 14, 5, 0, 0, 0, -1))       # 24 November, 14:05 local time


def now_run(job):
    job()


class Held:
    """A spawn that keeps the jobs until the test runs them."""

    def __init__(self):
        self.jobs = []

    def __call__(self, job):
        self.jobs.append(job)

    def run(self):
        jobs, self.jobs = self.jobs, []
        for job in jobs:
            job()


def race(script, *, spawn=now_run, profile="Szymon"):
    http = Http({"/oauth/token": [token_answer()], **script})
    client, _ = make(http)
    return ServerRace(client, active_profile=lambda: profile, clock=lambda: NOW, spawn=spawn), http


def test_before_the_first_answer_nothing_is_known():
    sr, http = race({})
    assert sr.state() == ServerRaceState()
    assert sr.state().known is False and sr.state().busy == ""
    assert http.calls == []                               # building it asks nobody


def test_refresh_with_no_race_on_the_server():
    sr, _ = race({"/race/status": [NO_RACE]})
    sr.refresh()
    assert sr.state() == ServerRaceState(known=True)


def test_refresh_tells_a_race_that_is_starting():
    sr, _ = race({"/race/status": [STARTING]})
    sr.refresh()
    assert sr.state() == ServerRaceState(known=True, race_id="r1124-1405", phase="starting")


def test_refresh_tells_a_race_that_is_ready_for_data():
    sr, _ = race({"/race/status": [READY]})
    sr.refresh()
    assert sr.state() == ServerRaceState(known=True, race_id="r1124-1405", phase="applied", ready=True)


def test_an_applied_race_without_cores_heartbeat_is_not_ready():
    sr, _ = race({"/race/status": [NO_HEARTBEAT]})
    sr.refresh()
    assert sr.state().phase == "applied" and sr.state().ready is False


def test_relays_last_error_comes_with_a_failed_race():
    sr, _ = race({"/race/status": [FAILED]})
    sr.refresh()
    assert sr.state() == ServerRaceState(known=True, race_id="r1124-1405", phase="failed",
                                         detail="terraform apply failed")


def test_a_refresh_that_fails_says_why_and_keeps_what_was_known():
    sr, _ = race({"/race/status": [STARTING, OSError("Network is unreachable")]})
    sr.refresh()
    sr.refresh()
    s = sr.state()
    assert s.error == "Brak połączenia z serwerem"         # short: it goes on one line of the page
    assert s.start_error == ""
    assert (s.known, s.race_id, s.phase) == (True, "r1124-1405", "starting")


def test_the_next_good_answer_clears_the_error():
    sr, _ = race({"/race/status": [OSError("Network is unreachable"), NO_RACE]})
    sr.refresh()
    assert sr.state().error != "" and sr.state().known is False
    sr.refresh()
    assert sr.state() == ServerRaceState(known=True)


def test_while_a_request_is_on_its_way_the_state_says_which_and_no_second_one_starts():
    held = Held()
    sr, http = race({"/race/status": [NO_RACE], "/race/start": [STARTED]}, spawn=held)
    sr.refresh()
    assert sr.state().busy == "status"
    sr.refresh()
    sr.start("r1124-1405", "szymon")
    assert len(held.jobs) == 1                            # the second refresh and the start were not queued
    held.run()
    assert sr.state().busy == "" and len(http.to("/race/status")) == 1 and http.to("/race/start") == []


def test_the_plan_is_a_race_id_from_the_clock_and_the_active_drivers_id():
    sr, _ = race({}, profile="Miłosz")
    assert sr.plan() == ("r1124-1405", "milosz")


def test_a_failed_race_is_tried_again_under_its_own_id():
    """Relay retries a failed start only for the id of the active race."""
    failed = (200, {**FAILED[1], "raceId": "r1124-1200"})
    sr, _ = race({"/race/status": [failed]})
    sr.refresh()
    assert sr.plan() == ("r1124-1200", "szymon")


def test_start_sends_the_ids_and_the_race_is_starting():
    held = Held()
    sr, http = race({"/race/start": [STARTED]}, spawn=held)
    sr.start("r1124-1405", "szymon")
    assert sr.state().busy == "start"
    held.run()
    assert sr.state() == ServerRaceState(known=True, race_id="r1124-1405", phase="starting")
    assert http.to("/race/start")[0]["json"] == {"raceId": "r1124-1405", "initialDriverId": "szymon",
                                                 "config": {}}


def test_a_refused_start_says_why_and_shows_the_race_that_is_in_the_way():
    other = (200, {**READY[1], "raceId": "deptest8"})
    sr, http = race({"/race/start": [(409, {"detail": "raceId does not match the active race"})],
                     "/race/status": [other]})
    sr.start("r1124-1405", "szymon")
    s = sr.state()
    assert s.start_error == "Na serwerze trwa inny wyścig"
    assert s.error == ""                                  # the status that followed was answered
    assert (s.race_id, s.phase, s.ready, s.busy) == ("deptest8", "applied", True, "")
    assert len(http.to("/race/status")) == 1


def test_a_start_without_network_says_so_and_asks_nothing_more():
    sr, http = race({"/race/start": [OSError("Network is unreachable")]})
    sr.start("r1124-1405", "szymon")
    assert "połączenia" in sr.state().start_error and sr.state().busy == ""
    assert sr.state().error == ""                         # nothing is wrong with what is known
    assert http.to("/race/status") == []


def test_the_next_start_forgets_the_last_refusal():
    held = Held()
    sr, _ = race({"/race/start": [OSError("Network is unreachable"), STARTED]}, spawn=held)
    sr.start("r1124-1405", "szymon")
    held.run()
    assert sr.state().start_error != ""
    sr.start("r1124-1405", "szymon")
    assert sr.state().start_error == ""                   # already while the new one is on its way
    held.run()
    assert sr.state() == ServerRaceState(known=True, race_id="r1124-1405", phase="starting")


def test_in_the_app_a_request_does_not_hold_the_caller():
    """The default spawn is a thread: refresh() returns while Relay has not
    answered yet (a hung connection must not freeze the screen)."""
    import threading
    answered, release = threading.Event(), threading.Event()

    class SlowHttp(Http):
        def __call__(self, method, url, body, headers):
            if url.endswith("/race/status"):
                release.wait(5)
            result = super().__call__(method, url, body, headers)
            if url.endswith("/race/status"):
                answered.set()
            return result

    http = SlowHttp({"/oauth/token": [token_answer()], "/race/status": [NO_RACE]})
    client, _ = make(http)
    sr = ServerRace(client, active_profile=lambda: "Szymon")
    sr.refresh()
    assert sr.state().busy == "status" and not answered.is_set()
    release.set()
    assert answered.wait(5)
    deadline = time.monotonic() + 5
    while sr.state().busy and time.monotonic() < deadline:
        time.sleep(0.01)
    assert sr.state() == ServerRaceState(known=True)


# ── from_config: the car's own settings ──────────────────────────────────────
def _cfg(**over):
    base = dict(RELAY_URL="https://relay.example", KAFKA_OAUTH_CLIENT_ID="car-app",
                KAFKA_OAUTH_TOKEN_URL="https://auth.example/oauth/token", KAFKA_OAUTH_AUDIENCE="https://api.example",
                KAFKA_OAUTH_CLIENT_SECRET="", CAR_SA_KEY="", GCP_PROJECT="chronoracer",
                OKTA_SECRET_NAME="chronoracer-okta-oauth")
    base.update(over)
    return types.SimpleNamespace(**base)


def test_from_config_talks_to_the_configured_relay_with_the_kafka_application(monkeypatch):
    monkeypatch.setattr(server_race_mod, "fetch_secret", lambda *a, **k: pytest.fail("must not call Google"))
    http = Http({"/oauth/token": [token_answer("tok-7")], "/race/status": [NO_RACE]})
    sr = from_config(_cfg(KAFKA_OAUTH_CLIENT_SECRET="from-env", CAR_SA_KEY="/k.json"),
                     active_profile=lambda: "Ania", http=http, spawn=now_run)
    sr.refresh()
    [token] = http.to("/oauth/token")
    assert token["url"] == "https://auth.example/oauth/token"
    assert token["json"] == {"client_id": "car-app", "client_secret": "from-env",
                             "audience": "https://api.example", "grant_type": "client_credentials"}
    [status] = http.to("/race/status")
    assert status["url"] == "https://relay.example/race/status"
    assert status["headers"]["Authorization"] == "Bearer tok-7"
    assert sr.plan()[1] == "ania"


def test_without_a_local_secret_the_car_key_reads_secret_manager(monkeypatch):
    asked = []
    monkeypatch.setattr(server_race_mod, "fetch_secret",
                        lambda path, project, name: asked.append((path, project, name)) or "from-google")
    http = Http({"/oauth/token": [token_answer()], "/race/status": [NO_RACE]})
    sr = from_config(_cfg(CAR_SA_KEY="/home/pi/car-sa.json"), active_profile=lambda: "Ania",
                     http=http, spawn=now_run)
    assert asked == []                                    # only when a token is needed
    sr.refresh()
    assert asked == [("/home/pi/car-sa.json", "chronoracer", "chronoracer-okta-oauth")]
    assert http.to("/oauth/token")[0]["json"]["client_secret"] == "from-google"


def test_no_secret_and_no_key_means_no_server_race(capsys):
    assert from_config(_cfg(), active_profile=lambda: "Ania") is None
    out = capsys.readouterr().out                         # the log says what to set
    assert "OKTA_CLIENT_SECRET" in out and "CAR_SA_KEY" in out
