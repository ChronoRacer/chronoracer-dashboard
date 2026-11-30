"""
OperatorEventConsumer — the car's reader of the race Kafka's `event` topic.

The operator's flags and messages for the driver arrive there (contract:
chronoracer/docs/component-kafka.md#driver-display-records). A thread polls the
topic through the public listener, with the same login as the `data`
producer, and publishes every operator request on the bus as
`event/operator_command` (a Show, Clear or ClearAll from
backend/dash/operator_messages.py). Other records on the topic (analysis
alarms, Relay events, the old plain-text driver radio) are skipped.

Only what is new:
  • every start of the app is a new consumer group that begins at the end of
    the topic and commits nothing, so a restarted dash does not replay the
    last hour of flags;
  • a timed message that reaches the car more than `max_late_s` late (the link
    was down and the backlog came at once) is skipped. An "until cleared"
    message and a clear are applied however late they are.

How late a record is cannot be read off the car's wall clock: the Pi has no
battery-backed clock and may start without network. So the smallest gap
between a record's Kafka timestamp and its arrival on the monotonic clock is
taken as "on time", and every record is measured against that (Lateness).
"""
import logging
import threading
import time
import uuid
from typing import Callable, Optional

from backend.dash.operator_messages import COMMAND_TOPIC, UNTIL_CLEARED, Show
from backend.kafka.kafka_service import build_connection_config
from backend.kafka.operator_message import decode

log = logging.getLogger(__name__)

_LOG_EVERY_S = 10.0
_TIMESTAMP_NOT_AVAILABLE = 0                   # confluent_kafka.TIMESTAMP_NOT_AVAILABLE


def new_group_id(client_id: str) -> str:
    return f"{client_id}-events-{uuid.uuid4().hex[:12]}"


def build_consumer_config(bootstrap: str, *, security: str, client_id: str, oauth: dict | None,
                          group_id: str) -> dict:
    """The connection settings plus a group that reads from the end of the
    topic and never commits."""
    cfg = build_connection_config(bootstrap, security=security, client_id=client_id, oauth=oauth)
    cfg.update({
        "group.id": group_id,
        "auto.offset.reset": "latest",
        "enable.auto.commit": False,
    })
    return cfg


class Lateness:
    """Seconds a record is behind the fastest record seen so far."""

    def __init__(self):
        self._on_time: Optional[float] = None          # the smallest arrival − sent gap

    def of(self, sent_at_s: Optional[float], arrived_s: float) -> float:
        if sent_at_s is None:
            return 0.0
        gap = arrived_s - sent_at_s
        if self._on_time is None or gap < self._on_time:
            self._on_time = gap
        return gap - self._on_time


class OperatorEventConsumer:
    def __init__(self, bus, *, bootstrap: str, topic: str = "event", security: str = "sasl_ssl",
                 oauth: dict | None = None, client_id: str = "electra-car", max_late_s: float = 10.0,
                 poll_s: float = 0.5, consumer=None, clock: Callable[[], float] = time.monotonic):
        self._bus = bus
        self._topic = topic
        self._bootstrap = bootstrap
        self._max_late_s = float(max_late_s)
        self._poll_s = float(poll_s)
        self._clock = clock
        self._lateness = Lateness()
        self._lock = threading.Lock()
        self._stats = {"commands": 0, "skipped": 0, "late": 0, "errors": 0}
        self._last_log = float("-inf")
        self._running = False
        self._thread: threading.Thread | None = None
        if consumer is None:
            from confluent_kafka import Consumer
            consumer = Consumer(build_consumer_config(bootstrap, security=security, client_id=client_id,
                                                      oauth=oauth, group_id=new_group_id(client_id)))
        self._consumer = consumer

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._running:
            return
        self._consumer.subscribe([self._topic])
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="kafka-events", daemon=True)
        self._thread.start()
        log.info("[kafka] operator messages: reading topic %s from %s", self._topic, self._bootstrap)

    def stop(self, timeout: float = 5.0) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=self._poll_s + timeout)
            self._thread = None
        try:
            self._consumer.close()
        except Exception as e:
            log.warning("[kafka] closing the operator message consumer failed: %s", e)

    def stats(self) -> dict:
        with self._lock:
            return dict(self._stats)

    # ── Kafka → bus ───────────────────────────────────────────────────────────

    def poll_once(self) -> None:
        """Wait up to `poll_s` for one record and handle it. Never raises."""
        try:
            record = self._consumer.poll(self._poll_s)
        except Exception as e:
            self._count("errors")
            self._log(f"operator messages: poll failed: {e}")
            return
        if record is None:
            return
        if record.error() is not None:
            self._count("errors")
            self._log(f"operator messages: {record.error()}")
            return
        late_s = self._lateness.of(_sent_at_s(record), self._clock())
        command = decode(record.key(), record.value())
        if command is None:
            self._count("skipped")
            return
        if isinstance(command, Show) and command.duration_s != UNTIL_CLEARED and late_s > self._max_late_s:
            self._count("late")
            self._log(f"operator messages: {command.type} skipped, {late_s:.0f} s late")
            return
        self._count("commands")
        self._bus.publish(COMMAND_TOPIC, command)

    def _loop(self) -> None:
        while self._running:
            self.poll_once()

    def _count(self, name: str) -> None:
        with self._lock:
            self._stats[name] += 1

    def _log(self, msg: str) -> None:
        now = time.monotonic()
        if now - self._last_log >= _LOG_EVERY_S:
            self._last_log = now
            log.warning("[kafka] %s", msg)


def _sent_at_s(record) -> Optional[float]:
    kind, ms = record.timestamp()
    if kind == _TIMESTAMP_NOT_AVAILABLE or ms is None or ms < 0:
        return None
    return ms / 1000.0
