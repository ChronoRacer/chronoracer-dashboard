"""
The car's Relay client: an Auth0 client-credentials token (the recipe in
chronoracer/docs/component-okta.md), then Relay's operator endpoints
(chronoracer/docs/component-relay.md). No network here: `http` is a fake that
records what was asked and answers from a script; the urllib function behind
it in the app talks to a local server at the end of the file.
"""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from backend.relay.client import AccessToken, RelayClient, RelayError, urllib_http
from tests.relay.fakes import NO_RACE, RELAY, STARTING, TOKEN_URL, Http, make, token_answer

# ── the token ────────────────────────────────────────────────────────────────
def test_the_token_is_bought_with_the_cars_client_credentials():
    http = Http({"/oauth/token": [token_answer()], "/race/status": [NO_RACE]})
    client, _ = make(http)
    client.status()
    [call] = http.to("/oauth/token")
    assert call["method"] == "POST" and call["url"] == TOKEN_URL
    assert call["json"] == {"client_id": "car-app", "client_secret": "s3cret",
                            "audience": "https://api.example", "grant_type": "client_credentials"}
    assert call["headers"]["Content-Type"] == "application/json"


def test_one_token_serves_many_requests():
    """Auth0 counts every token it issues; a status poll every few seconds
    must not buy one each time."""
    http = Http({"/oauth/token": [token_answer()], "/race/status": [NO_RACE]})
    client, _ = make(http)
    for _ in range(5):
        client.status()
    assert len(http.to("/oauth/token")) == 1
    assert len(http.to("/race/status")) == 5


def test_a_token_about_to_expire_is_replaced():
    now = [1000.0]
    http = Http({"/oauth/token": [token_answer("tok-1", expires_in=600), token_answer("tok-2", expires_in=600)],
                 "/race/status": [NO_RACE]})
    client, _ = make(http, clock=lambda: now[0])
    client.status()
    now[0] += 500                         # 100 s of life left: still good
    client.status()
    now[0] += 60                          # 40 s left: inside the one-minute margin
    client.status()
    assert [c["headers"]["Authorization"] for c in http.to("/race/status")] == \
        ["Bearer tok-1", "Bearer tok-1", "Bearer tok-2"]


def test_a_token_relay_rejects_is_not_used_again():
    """After a rotation of the secret the cached token is dead: the next
    request buys a new one instead of failing until the app restarts."""
    http = Http({"/oauth/token": [token_answer("old"), token_answer("new")],
                 "/race/status": [(401, {"detail": "Invalid access token"}), NO_RACE]})
    client, _ = make(http)
    with pytest.raises(RelayError) as e:
        client.status()
    assert "401" in str(e.value)
    assert client.status() == {"raceId": None}
    assert http.to("/race/status")[-1]["headers"]["Authorization"] == "Bearer new"


def test_auth0_refusing_the_credentials_is_an_error_for_the_driver():
    http = Http({"/oauth/token": [(401, {"error": "access_denied", "error_description": "Unauthorized"})]})
    client, _ = make(http)
    with pytest.raises(RelayError) as e:
        client.status()
    assert "Auth0" in str(e.value) and "401" in str(e.value)
    assert http.to("/race/status") == []                 # Relay is never asked without a token


def test_a_secret_that_cannot_be_read_is_an_error_for_the_driver():
    def no_secret():
        raise OSError("Network is unreachable")
    http = Http({})
    client, _ = make(http, secret=no_secret)
    with pytest.raises(RelayError) as e:
        client.status()
    assert "sekret" in str(e.value).lower()
    assert http.calls == []


# ── status ───────────────────────────────────────────────────────────────────
def test_status_asks_relay_with_the_token_and_returns_its_answer():
    http = Http({"/oauth/token": [token_answer("tok-9")], "/race/status": [STARTING]})
    client, _ = make(http)
    assert client.status() == STARTING[1]
    [call] = http.to("/race/status")
    assert (call["method"], call["url"]) == ("GET", RELAY + "/race/status")
    assert call["headers"]["Authorization"] == "Bearer tok-9"
    assert call["json"] is None


def test_a_base_url_with_a_trailing_slash_gives_the_same_address():
    http = Http({"/oauth/token": [token_answer()], "/race/status": [NO_RACE]})
    token = AccessToken(TOKEN_URL, client_id="car-app", audience="a", get_secret=lambda: "s", http=http)
    RelayClient(RELAY + "/", token, http=http).status()
    assert http.to("/race/status")[0]["url"] == RELAY + "/race/status"


# ── start ────────────────────────────────────────────────────────────────────
def test_start_posts_the_two_ids_and_an_empty_core_config():
    http = Http({"/oauth/token": [token_answer("tok-9")],
                 "/race/start": [(202, {"raceId": "r1124-1405", "phase": "starting"})]})
    client, _ = make(http)
    assert client.start("r1124-1405", "szymon") == {"raceId": "r1124-1405", "phase": "starting"}
    [call] = http.to("/race/start")
    assert (call["method"], call["url"]) == ("POST", RELAY + "/race/start")
    assert call["json"] == {"raceId": "r1124-1405", "initialDriverId": "szymon", "config": {}}
    assert call["headers"]["Authorization"] == "Bearer tok-9"
    assert call["headers"]["Content-Type"] == "application/json"


@pytest.mark.parametrize("detail, words", [
    ("race cannot be started in its current state", "już trwa"),
    ("raceId does not match the active race", "inny wyścig"),
    ("raceId already exists", "za minutę"),
])
def test_relays_refusals_are_told_to_the_driver_in_polish(detail, words):
    http = Http({"/oauth/token": [token_answer()], "/race/start": [(409, {"detail": detail})]})
    client, _ = make(http)
    with pytest.raises(RelayError) as e:
        client.start("r1124-1405", "szymon")
    assert words in str(e.value)
    assert e.value.status == 409


def test_a_refusal_the_car_does_not_know_is_shown_as_relay_worded_it():
    http = Http({"/oauth/token": [token_answer()],
                 "/race/start": [(409, {"detail": "core config yaml exceeds 100KiB"})]})
    client, _ = make(http)
    with pytest.raises(RelayError) as e:
        client.start("r1124-1405", "szymon")
    assert "core config yaml exceeds 100KiB" in str(e.value)


def test_a_server_error_names_its_status():
    http = Http({"/oauth/token": [token_answer()], "/race/start": [(503, None)]})
    client, _ = make(http)
    with pytest.raises(RelayError) as e:
        client.start("r1124-1405", "szymon")
    assert "503" in str(e.value) and e.value.status == 503


def test_no_network_is_an_error_for_the_driver_not_a_crash():
    http = Http({"/oauth/token": [token_answer()], "/race/start": [OSError("Network is unreachable")]})
    client, _ = make(http)
    with pytest.raises(RelayError) as e:
        client.start("r1124-1405", "szymon")
    assert str(e.value) == "Brak połączenia z serwerem"   # the reason goes to the log, not on the screen
    assert "unreachable" in str(e.value.__cause__)
    assert e.value.status is None


# ── the real HTTP function, against a server on this machine ─────────────────
class _Handler(BaseHTTPRequestHandler):
    seen = []

    def _answer(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        type(self).seen.append({"method": self.command, "path": self.path, "body": body,
                                "auth": self.headers.get("Authorization"),
                                "type": self.headers.get("Content-Type")})
        status, payload = {"/ok": (200, b'{"raceId": null}'), "/busy": (409, b'{"detail": "no"}'),
                           "/html": (502, b"<html>bad gateway</html>"), "/empty": (204, b"")}[self.path]
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = _answer

    def log_message(self, *args):
        pass


@pytest.fixture
def server():
    _Handler.seen = []
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()
    thread.join(timeout=5)


def test_urllib_http_sends_the_request_and_parses_the_answer(server):
    status, body = urllib_http("POST", server + "/ok", b'{"a": 1}',
                               {"Authorization": "Bearer t", "Content-Type": "application/json"})
    assert (status, body) == (200, {"raceId": None})
    assert _Handler.seen == [{"method": "POST", "path": "/ok", "body": b'{"a": 1}',
                              "auth": "Bearer t", "type": "application/json"}]


def test_urllib_http_returns_an_error_status_with_its_body_instead_of_raising(server):
    assert urllib_http("GET", server + "/busy", None, {}) == (409, {"detail": "no"})


@pytest.mark.parametrize("path, want", [("/html", (502, None)), ("/empty", (204, None))])
def test_urllib_http_gives_no_body_when_the_answer_is_not_json(server, path, want):
    assert urllib_http("GET", server + path, None, {}) == want


def test_urllib_http_raises_oserror_when_nothing_listens(server):
    port = int(server.rsplit(":", 1)[1])
    dead = HTTPServer(("127.0.0.1", 0), _Handler)       # a port that is free right now
    free = dead.server_address[1]
    dead.server_close()
    assert free != port
    with pytest.raises(OSError):
        urllib_http("GET", f"http://127.0.0.1:{free}/ok", None, {}, timeout=2.0)
