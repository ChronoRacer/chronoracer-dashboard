"""
OperatorEventConsumer: records of the race Kafka's `event` topic → the
operator's requests on the bus (`event/operator_command`). No broker: a fake
consumer hands out the records.

The car reads only what is new: a timed message that reaches it late (the
link was down and the backlog came at once) is skipped, because showing a 5 s
flag half a minute after the operator sent it would be a lie.
"""
import json

from backend.dash.operator_messages import UNTIL_CLEARED, Clear, ClearAll, Show
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.kafka.event_consumer import (
    COMMAND_TOPIC, OperatorEventConsumer, build_consumer_config, new_group_id)

_OAUTH = {"client_id": "cid", "client_secret": "sec", "token_url": "https://t", "audience": "https://a"}
CREATE_TIME, NOT_AVAILABLE = 1, 0          # confluent_kafka.TIMESTAMP_*


class Record:
    """A confluent_kafka.Message as the consumer reads it."""

    def __init__(self, key, value, sent_at_s=None, error=None):
        self._key = key.encode() if isinstance(key, str) else key
        self._value = json.dumps(value).encode() if isinstance(value, dict) else value
        self._sent_at_s, self._error = sent_at_s, error

    def key(self):
        return self._key

    def value(self):
        return self._value

    def error(self):
        return self._error

    def timestamp(self):
        if self._sent_at_s is None:
            return NOT_AVAILABLE, -1
        return CREATE_TIME, int(self._sent_at_s * 1000)


class Consumer:
    def __init__(self, *records):
        self.records, self.subscribed, self.closed = list(records), None, False

    def subscribe(self, topics):
        self.subscribed = topics

    def poll(self, timeout=None):
        record = self.records.pop(0) if self.records else None
        if isinstance(record, Exception):
            raise record
        return record

    def close(self):
        self.closed = True


class Clock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


def consumer_with(*records, clock=None, max_late_s=10.0):
    bus, got = TelemetryBus(), []
    bus.subscribe(COMMAND_TOPIC, lambda topic, command: got.append(command))
    fake = Consumer(*records)
    oc = OperatorEventConsumer(bus, bootstrap="localhost:9092", topic="event", consumer=fake,
                               max_late_s=max_late_s, clock=clock or Clock())
    return oc, fake, got


def show(key, text="", duration_s=5, **kw):
    value = {"action": "show", "duration_s": duration_s}
    if text:
        value["text"] = text
    return Record(key, value, **kw)


def test_an_operator_record_reaches_the_bus_as_a_command():
    oc, _, got = consumer_with(show("YELLOW", "Wypadek", UNTIL_CLEARED),
                               Record("YELLOW", {"action": "clear"}),
                               Record("ALL", {"action": "clear"}))
    for _ in range(3):
        oc.poll_once()
    assert got == [Show("yellow", "Wypadek", UNTIL_CLEARED), Clear("yellow"), ClearAll()]
    assert oc.stats()["commands"] == 3


def test_other_records_on_the_topic_are_skipped_and_counted():
    oc, _, got = consumer_with(
        Record("ENGINE_COOLANT_TEMPERATURE", {"name": "x", "value": 118.0, "state": "RED"}),
        Record("BOX", "BOX BOX".encode()))
    oc.poll_once()
    oc.poll_once()
    assert got == []
    assert oc.stats()["skipped"] == 2


def test_an_empty_poll_and_a_broker_error_publish_nothing():
    oc, _, got = consumer_with(None, Record("YELLOW", {"action": "clear"}, error="broker down"))
    oc.poll_once()
    oc.poll_once()
    assert got == []
    assert oc.stats()["errors"] == 1


def test_a_failing_poll_is_counted_and_does_not_raise(capsys):
    oc, _, got = consumer_with(RuntimeError("handle destroyed"), show("RED"))
    oc.poll_once()
    oc.poll_once()
    assert got == [Show("red", "", 5)]
    assert oc.stats()["errors"] == 1
    assert "handle destroyed" in capsys.readouterr().out


def test_a_timed_message_that_arrives_late_is_skipped():
    clock = Clock(50.0)
    oc, _, got = consumer_with(show("YELLOW", duration_s=5, sent_at_s=1000.0),
                               show("RED", duration_s=5, sent_at_s=1010.0),
                               clock=clock)
    oc.poll_once()                      # the first record sets what "on time" is
    clock.now = 75.0                    # sent 10 s after the first, arrived 25 s after it: 15 s late
    oc.poll_once()
    assert got == [Show("yellow", "", 5)]
    assert oc.stats()["late"] == 1


def test_a_message_is_shown_up_to_the_allowed_lateness():
    clock = Clock(50.0)
    oc, _, got = consumer_with(show("YELLOW", sent_at_s=1000.0), show("RED", sent_at_s=1010.0), clock=clock)
    oc.poll_once()
    clock.now = 70.0                    # exactly 10 s late
    oc.poll_once()
    assert got == [Show("yellow", "", 5), Show("red", "", 5)]


def test_an_until_cleared_message_and_a_clear_are_never_too_late():
    clock = Clock(50.0)
    oc, _, got = consumer_with(show("YELLOW", sent_at_s=1000.0),
                               show("RED", duration_s=UNTIL_CLEARED, sent_at_s=1010.0),
                               Record("YELLOW", {"action": "clear"}, sent_at_s=1011.0),
                               clock=clock)
    oc.poll_once()
    clock.now = 500.0
    oc.poll_once()
    oc.poll_once()
    assert got == [Show("yellow", "", 5), Show("red", "", UNTIL_CLEARED), Clear("yellow")]


def test_lateness_is_measured_against_every_record_on_the_topic():
    clock = Clock(50.0)
    oc, _, got = consumer_with(Record("OIL_TEMP", {"name": "oil", "value": 131.5, "state": "RED"}, sent_at_s=1000.0),
                               show("RED", sent_at_s=1001.0),
                               clock=clock)
    oc.poll_once()                      # an analysis alert, on time
    clock.now = 80.0                    # sent 1 s later, arrived 30 s later
    oc.poll_once()
    assert got == []


def test_a_record_without_a_timestamp_counts_as_on_time():
    clock = Clock(50.0)
    oc, _, got = consumer_with(show("YELLOW", sent_at_s=1000.0), show("RED"), clock=clock)
    oc.poll_once()
    clock.now = 900.0
    oc.poll_once()
    assert got == [Show("yellow", "", 5), Show("red", "", 5)]


def test_start_subscribes_to_the_topic_and_stop_closes_the_consumer():
    oc, fake, _ = consumer_with()
    oc.start()
    oc.stop()
    assert fake.subscribed == ["event"]
    assert fake.closed


def test_consumer_config_for_the_public_listener_reads_only_new_records():
    cfg = build_consumer_config("ingest.chronoracer.live:9094", security="sasl_ssl", client_id="car-95",
                                oauth=_OAUTH, group_id="car-95-events-1")
    assert cfg["bootstrap.servers"] == "ingest.chronoracer.live:9094" and cfg["client.id"] == "car-95"
    assert cfg["security.protocol"] == "SASL_SSL" and cfg["sasl.oauthbearer.client.secret"] == "sec"
    assert cfg["group.id"] == "car-95-events-1"
    assert cfg["auto.offset.reset"] == "latest" and cfg["enable.auto.commit"] is False
    assert not {"linger.ms", "compression.type", "message.timeout.ms", "enable.idempotence"} & set(cfg)


def test_consumer_config_plaintext_for_local_kafka_needs_no_oauth():
    cfg = build_consumer_config("localhost:9092", security="plaintext", client_id="dev", oauth=None, group_id="g")
    assert "security.protocol" not in cfg and cfg["group.id"] == "g"


def test_every_start_of_the_app_reads_as_a_new_group():
    first, second = new_group_id("car-95"), new_group_id("car-95")
    assert first != second
    assert first.startswith("car-95-events-")
