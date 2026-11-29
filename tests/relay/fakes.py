"""
What the Relay tests share: a scripted `http` in place of the network, and
Relay's answers as its service writes them (chronoracer/relay/app/service.py).
"""
import json

from backend.relay.client import AccessToken, RelayClient

TOKEN_URL = "https://auth.example/oauth/token"
RELAY = "https://relay.example"


class Http:
    """http(method, url, body, headers) -> (status, json). Answers come from
    `script` (url suffix -> list of answers, used in order, the last one kept)."""

    def __init__(self, script):
        self.script = {k: list(v) for k, v in script.items()}
        self.calls = []

    def __call__(self, method, url, body, headers):
        self.calls.append({"method": method, "url": url, "headers": dict(headers),
                           "json": json.loads(body) if body else None})
        for suffix, answers in self.script.items():
            if url.endswith(suffix):
                answer = answers[0] if len(answers) == 1 else answers.pop(0)
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f"unexpected request {method} {url}")

    def to(self, suffix):
        return [c for c in self.calls if c["url"].endswith(suffix)]


def token_answer(value="tok-1", expires_in=86400):
    return 200, {"access_token": value, "token_type": "Bearer", "expires_in": expires_in}


def make(http, *, clock=lambda: 0.0, secret=lambda: "s3cret"):
    token = AccessToken(TOKEN_URL, client_id="car-app", audience="https://api.example",
                        get_secret=secret, http=http, clock=clock)
    return RelayClient(RELAY, token, http=http), token


NO_RACE = (200, {"raceId": None})
STARTING = (200, {"raceId": "r1124-1405", "phase": "starting", "startedBy": "car-app@clients",
                  "startedAt": "2026-11-24T13:05:10Z", "appliedAt": None, "stoppedAt": None,
                  "destroyedAt": None, "lastError": None, "terraformRun": None,
                  "ready": False, "unhealthy": False})

FAILED = (200, {**STARTING[1], "phase": "failed", "lastError": "terraform apply failed"})
READY = (200, {**STARTING[1], "phase": "applied", "appliedAt": "2026-11-24T13:11:40Z", "ready": True,
               "unhealthy": False, "kafkaInstance": "kafka-r1124-1405", "coreInstance": "core-r1124-1405",
               "kafkaPublicIp": "203.0.113.7", "kafkaHostname": "ingest.example", "kafkaPort": 9094,
               "telemetryUrl": "https://telemetry.example"})
NO_HEARTBEAT = (200, {**STARTING[1], "phase": "applied", "appliedAt": "2026-11-24T13:11:40Z",
                      "ready": False, "unhealthy": True})
STARTED = (202, {"raceId": "r1124-1405", "phase": "starting"})
