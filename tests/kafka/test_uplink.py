"""
KafkaUplink: the Chronoracer producer starts once the Auth0 client secret is
in hand. With the secret in the environment that is immediate; with only the
car service account key it comes from Secret Manager, and when that fails
(no LTE yet, Google down) the dash keeps running and the uplink keeps trying
in the background — the producer appears by itself once the fetch succeeds.
"""
import threading
import types

import pytest

from backend.kafka import uplink as uplink_mod
from backend.kafka.uplink import KafkaUplink, from_config


class Service:
    def __init__(self, secret):
        self.secret, self.stopped = secret, False

    def start(self):
        pass

    def link_state(self):
        return {"running": True, "healthy": True, "batches": 3}

    def stop(self, timeout=10.0):
        self.stopped = True


def test_attempt_builds_the_service_with_the_fetched_secret():
    up = KafkaUplink(Service, lambda: "s3cret")
    assert up.service is None
    assert up.attempt() is True
    assert up.service.secret == "s3cret"


def test_a_failed_fetch_leaves_no_service_and_asks_for_a_retry(capsys):
    def fetch():
        raise OSError("no route to host")
    up = KafkaUplink(Service, fetch)
    assert up.attempt() is False
    assert up.service is None
    assert "no route to host" in capsys.readouterr().out


def test_an_empty_secret_counts_as_a_failure():
    up = KafkaUplink(Service, lambda: "")
    assert up.attempt() is False
    assert up.service is None


def test_a_broken_service_config_is_final_not_retried(capsys):
    def make(secret):
        raise ValueError("KAFKA_SECURITY must be sasl_ssl or plaintext")
    up = KafkaUplink(make, lambda: "s3cret")
    assert up.attempt() is None            # None: give up, nothing to retry
    assert up.service is None
    assert "KAFKA_SECURITY" in capsys.readouterr().out


def test_link_state_is_off_until_the_service_exists():
    up = KafkaUplink(Service, lambda: "s3cret")
    assert up.link_state() == {"running": False, "healthy": False}
    up.attempt()
    assert up.link_state()["healthy"] is True


def test_start_keeps_retrying_in_the_background_until_the_secret_arrives():
    answers = [OSError("down"), OSError("down"), "s3cret"]
    got = threading.Event()

    def fetch():
        a = answers.pop(0)
        if isinstance(a, Exception):
            raise a
        got.set()
        return a

    up = KafkaUplink(Service, fetch, retry_s=0.01)
    up.start()
    assert got.wait(2.0)
    up.stop()
    assert up.service is not None and up.service.secret == "s3cret"
    assert up.service.stopped is True
    assert answers == []


def test_stop_ends_the_retry_loop_without_a_service():
    def fetch():
        raise OSError("down")
    up = KafkaUplink(Service, fetch, retry_s=0.01)
    up.start()
    up.stop()
    assert up.service is None
    assert not up.running


def test_start_twice_is_one_thread():
    def fetch():
        raise OSError("down")
    up = KafkaUplink(Service, fetch, retry_s=0.01)
    up.start()
    t = up._thread
    up.start()
    assert up._thread is t
    up.stop()


# ── from_config: which secret source the car gets ────────────────────────────

def _cfg(**over):
    base = dict(KAFKA_BOOTSTRAP="ingest.chronoracer.live:9094", KAFKA_DATA_TOPIC="data",
                KAFKA_SECURITY="sasl_ssl", KAFKA_CLIENT_ID="electra-corolla",
                KAFKA_OAUTH_CLIENT_ID="cid", KAFKA_OAUTH_TOKEN_URL="https://t/oauth/token",
                KAFKA_OAUTH_AUDIENCE="https://api", KAFKA_OAUTH_CLIENT_SECRET="",
                KAFKA_FLUSH_INTERVAL=0.5, CAR_SA_KEY="", GCP_PROJECT="chronoracer",
                OKTA_SECRET_NAME="chronoracer-okta-oauth", KAFKA_SECRET_RETRY_S=30.0,
                KAFKA_EVENTS_ENABLED=False, KAFKA_EVENT_TOPIC="event", OPERATOR_MESSAGE_MAX_LATE_S=10.0)
    base.update(over)
    return types.SimpleNamespace(**base)


def test_local_secret_is_used_as_is(monkeypatch):
    made = []
    monkeypatch.setattr(uplink_mod, "KafkaTelemetryService", lambda bus, **kw: made.append(kw) or Service(kw["oauth"]["client_secret"]))
    monkeypatch.setattr(uplink_mod, "fetch_secret", lambda *a, **k: pytest.fail("must not call Google"))
    up = from_config("bus", _cfg(KAFKA_OAUTH_CLIENT_SECRET="from-env", CAR_SA_KEY="/k.json"))
    assert up.attempt() is True
    assert made[0]["oauth"] == {"client_id": "cid", "client_secret": "from-env",
                                "token_url": "https://t/oauth/token", "audience": "https://api"}
    assert made[0]["bootstrap"] == "ingest.chronoracer.live:9094"


def test_without_a_local_secret_the_car_key_reads_secret_manager(monkeypatch):
    asked = []
    monkeypatch.setattr(uplink_mod, "KafkaTelemetryService", lambda bus, **kw: Service(kw["oauth"]["client_secret"]))
    monkeypatch.setattr(uplink_mod, "fetch_secret", lambda path, project, name: asked.append((path, project, name)) or "from-google")
    up = from_config("bus", _cfg(CAR_SA_KEY="/home/pi/car-sa.json"))
    assert up.attempt() is True
    assert asked == [("/home/pi/car-sa.json", "chronoracer", "chronoracer-okta-oauth")]
    assert up.service.secret == "from-google"


def test_plaintext_dev_kafka_needs_no_secret(monkeypatch):
    monkeypatch.setattr(uplink_mod, "KafkaTelemetryService", lambda bus, **kw: Service(kw["oauth"]["client_secret"]))
    monkeypatch.setattr(uplink_mod, "fetch_secret", lambda *a, **k: pytest.fail("must not call Google"))
    up = from_config("bus", _cfg(KAFKA_SECURITY="plaintext", KAFKA_BOOTSTRAP="localhost:9092"))
    assert up.attempt() is True


def test_no_secret_and_no_key_means_no_uplink(capsys):
    assert from_config("bus", _cfg()) is None
    out = capsys.readouterr().out
    assert "OKTA_CLIENT_SECRET" in out and "CAR_SA_KEY" in out


def test_the_service_is_started_when_made(monkeypatch):
    started = []

    class Started(Service):
        def start(self):
            started.append(self)

    monkeypatch.setattr(uplink_mod, "KafkaTelemetryService", lambda bus, **kw: Started(kw["oauth"]["client_secret"]))
    up = from_config("bus", _cfg(KAFKA_OAUTH_CLIENT_SECRET="x"))
    up.attempt()
    assert started == [up.service]


# ── The operator message consumer rides on the same secret ───────────────────

class Events:
    def __init__(self, secret=None, **kw):
        self.secret, self.kw, self.started, self.stopped = secret, kw, False, False

    def start(self):
        self.started = True

    def stop(self, timeout=5.0):
        self.stopped = True


def test_the_operator_message_consumer_is_built_with_the_same_secret():
    up = KafkaUplink(Service, lambda: "s3cret", make_consumer=Events)
    assert up.consumer is None
    assert up.attempt() is True
    assert up.consumer.secret == "s3cret"


def test_a_consumer_that_cannot_be_built_leaves_the_producer_running(capsys):
    def make_consumer(secret):
        raise RuntimeError("no such topic")
    up = KafkaUplink(Service, lambda: "s3cret", make_consumer=make_consumer)
    assert up.attempt() is True
    assert up.service is not None and up.consumer is None
    assert "no such topic" in capsys.readouterr().out


def test_stop_stops_the_consumer_and_the_producer():
    up = KafkaUplink(Service, lambda: "s3cret", make_consumer=Events)
    up.attempt()
    up.stop()
    assert up.consumer.stopped is True and up.service.stopped is True


def test_from_config_starts_the_consumer_on_the_event_topic(monkeypatch):
    monkeypatch.setattr(uplink_mod, "KafkaTelemetryService", lambda bus, **kw: Service(kw["oauth"]["client_secret"]))
    monkeypatch.setattr(uplink_mod, "OperatorEventConsumer", lambda bus, **kw: Events(**kw))
    up = from_config("bus", _cfg(KAFKA_OAUTH_CLIENT_SECRET="from-env", KAFKA_EVENTS_ENABLED=True,
                                 OPERATOR_MESSAGE_MAX_LATE_S=7.0))
    assert up.attempt() is True
    assert up.consumer.started is True
    assert up.consumer.kw == {
        "bootstrap": "ingest.chronoracer.live:9094", "topic": "event", "security": "sasl_ssl",
        "client_id": "electra-corolla", "max_late_s": 7.0,
        "oauth": {"client_id": "cid", "client_secret": "from-env",
                  "token_url": "https://t/oauth/token", "audience": "https://api"}}


def test_from_config_builds_no_consumer_when_operator_messages_are_off(monkeypatch):
    monkeypatch.setattr(uplink_mod, "KafkaTelemetryService", lambda bus, **kw: Service(kw["oauth"]["client_secret"]))
    monkeypatch.setattr(uplink_mod, "OperatorEventConsumer", lambda bus, **kw: pytest.fail("must not be built"))
    up = from_config("bus", _cfg(KAFKA_OAUTH_CLIENT_SECRET="from-env", KAFKA_EVENTS_ENABLED=False))
    assert up.attempt() is True
    assert up.consumer is None
