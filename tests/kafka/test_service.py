"""KafkaTelemetryService: bus sensor values → Avro SensorBatch records on the
Chronoracer `data` topic, keyed by the channel's kafka_id. No broker: a fake
producer records produce() calls."""
import pytest

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.kafka import avro_codec, kafka_service
from backend.kafka.kafka_service import KafkaTelemetryService, build_producer_config


class Producer:
    def __init__(self):
        self.sent, self.polls, self.flushed = [], 0, 0

    def produce(self, topic, value, key=None, on_delivery=None):
        self.sent.append((topic, key, value))
        if on_delivery:
            on_delivery(None, None)

    def poll(self, timeout=0):
        self.polls += 1

    def flush(self, timeout=None):
        self.flushed += 1
        return 0


def _svc(bus, clock):
    p = Producer()
    s = KafkaTelemetryService(bus, bootstrap="localhost:9092", producer=p, clock_ns=clock)
    return s, p


def test_sensor_values_become_one_batch_per_sensor_keyed_by_kafka_id():
    bus = TelemetryBus()
    now = [1_700_000_000 * 10**9]
    s, p = _svc(bus, lambda: now[0])
    bus.publish("sensor/tire_pressure_fl", 2.1)
    now[0] += 250_000_000
    bus.publish("sensor/tire_pressure_fl", 2.12)
    bus.publish("sensor/rpm", 3000)
    s.flush()
    assert [(t, k) for t, k, _ in p.sent] == [("data", "tire_prs_fl"), ("data", "rpm")]
    assert avro_codec.decode(p.sent[0][2]) == {
        "sensor_id": "tire_prs_fl", "timestamp": 1_700_000_000 * 10**9,
        "readings": [{"delta": 0, "value": 2.1}, {"delta": 250_000_000, "value": 2.12}]}
    assert avro_codec.decode(p.sent[1][2])["readings"] == [{"delta": 0, "value": 3000.0}]
    assert p.polls >= 1
    assert s.stats()["batches"] == 2 and s.stats()["readings"] == 3


def test_unknown_or_non_numeric_channels_are_skipped():
    bus = TelemetryBus()
    s, p = _svc(bus, lambda: 1)
    bus.publish("sensor/tpms_temp_fl", 21.0)        # published by TPMS, not a described channel
    bus.publish("sensor/rpm", "n/a")
    bus.publish("sensor/rpm", None)
    bus.publish("event/lap_completed", {"lap_num": 1})
    s.flush()
    assert p.sent == [] and s.stats()["skipped"] == 3


def test_flush_with_nothing_pending_sends_nothing():
    s, p = _svc(TelemetryBus(), lambda: 1)
    s.flush()
    assert p.sent == []


def test_stop_flushes_what_is_pending_and_waits_for_the_producer():
    bus = TelemetryBus()
    s, p = _svc(bus, lambda: 1)
    s.start()
    bus.publish("sensor/speed", 88.0)
    s.stop()
    assert [k for _, k, _ in p.sent] == ["speed"] and p.flushed == 1


def test_link_state_reports_running_and_turns_unhealthy_after_a_failure(monkeypatch):
    import backend.kafka.kafka_service as ks
    bus = TelemetryBus()
    s, p = _svc(bus, lambda: 1)
    assert s.link_state()["running"] is False and s.link_state()["healthy"] is False
    s.start()
    assert s.link_state()["healthy"] is True
    now = [1000.0]
    monkeypatch.setattr(ks.time, "monotonic", lambda: now[0])
    s._on_delivery("broker down", None)
    assert s.link_state()["healthy"] is False and s.link_state()["delivery_errors"] == 1
    now[0] += ks._UNHEALTHY_AFTER_ERROR_S
    assert s.link_state()["healthy"] is True
    s.stop()
    assert s.link_state()["running"] is False


def test_delivery_failures_and_full_queue_are_counted_not_raised():
    class Failing(Producer):
        def produce(self, topic, value, key=None, on_delivery=None):
            if key == "rpm":
                raise BufferError("queue full")
            on_delivery("broker down", None)

    bus = TelemetryBus()
    p = Failing()
    s = KafkaTelemetryService(bus, bootstrap="x:1", producer=p, clock_ns=lambda: 1)
    bus.publish("sensor/rpm", 1.0)
    bus.publish("sensor/speed", 1.0)
    s.flush()
    assert s.stats()["dropped"] == 1 and s.stats()["delivery_errors"] == 1


def test_producer_config_for_the_public_listener():
    cfg = build_producer_config("ingest.chronoracer.live:9094", security="sasl_ssl", client_id="car-95", oauth={
        "client_id": "cid", "client_secret": "sec",
        "token_url": "https://chronoracer.eu.auth0.com/oauth/token",
        "audience": "https://api.chronoracer.com"})
    assert cfg["bootstrap.servers"] == "ingest.chronoracer.live:9094"
    assert cfg["security.protocol"] == "SASL_SSL" and cfg["sasl.mechanism"] == "OAUTHBEARER"
    assert cfg["sasl.oauthbearer.method"] == "oidc"
    assert cfg["sasl.oauthbearer.client.id"] == "cid" and cfg["sasl.oauthbearer.client.secret"] == "sec"
    assert cfg["sasl.oauthbearer.token.endpoint.url"] == "https://chronoracer.eu.auth0.com/oauth/token"
    assert cfg["sasl.oauthbearer.extensions"] == "audience=https://api.chronoracer.com"
    assert cfg["compression.type"] == "lz4" and cfg["client.id"] == "car-95"


_OAUTH = {"client_id": "cid", "client_secret": "sec", "token_url": "https://t", "audience": "https://a"}


def test_token_request_trusts_the_system_ca_bundle(tmp_path, monkeypatch):
    # The Auth0 call must not fall back to the RHEL-only path of librdkafka's curl.
    debian = tmp_path / "ca-certificates.crt"
    debian.write_text("certs")
    monkeypatch.setattr(kafka_service, "_CA_BUNDLES", (str(tmp_path / "missing.crt"), str(debian)))
    cfg = build_producer_config("x:9094", security="sasl_ssl", client_id="c", oauth=_OAUTH)
    assert cfg["https.ca.location"] == str(debian)


def test_no_ca_bundle_found_leaves_librdkafka_default(tmp_path, monkeypatch):
    monkeypatch.setattr(kafka_service, "_CA_BUNDLES", (str(tmp_path / "missing.crt"),))
    cfg = build_producer_config("x:9094", security="sasl_ssl", client_id="c", oauth=_OAUTH)
    assert "https.ca.location" not in cfg


def test_producer_config_plaintext_for_local_kafka_needs_no_oauth():
    cfg = build_producer_config("localhost:9092", security="plaintext", client_id="dev", oauth=None)
    assert "security.protocol" not in cfg and not any(k.startswith("sasl") for k in cfg)


def test_sasl_ssl_without_a_secret_is_an_error():
    with pytest.raises(ValueError, match="secret"):
        build_producer_config("x:9094", security="sasl_ssl", client_id="c",
                              oauth={"client_id": "cid", "client_secret": "", "token_url": "u", "audience": "a"})
