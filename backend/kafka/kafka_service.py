"""
KafkaTelemetryService — the car's producer for the Chronoracer ingest.

Bridges the in-process TelemetryBus to the race Kafka's public listener:

  • every sensor/<key> value is stamped with the bus time (time_ns at
    publish, on the source's thread) and queued per channel under its
    `kafka_id` (backend/channels/definitions.py); channels without a
    description are not sent;
  • a publisher thread drains the batcher every `flush_interval` and
    produces one Avro SensorBatch per sensor per tick, key = kafka_id,
    topic `data` (contract: chronoracer/docs/component-kafka.md);
  • librdkafka does the OAuth client-credentials exchange with Auth0 and
    the TLS to the broker itself (build_producer_config), and keeps its own
    in-memory send queue so a 4G blip does not lose the last
    `message.timeout.ms` of data. Nothing is persisted to disk here.

This sends every reading, not a periodic snapshot of the last values: Core
needs real sample times, and a repeated stale value would be a false reading
in the race database.
"""
import os
import threading
import time
from typing import Callable

from backend.channels.definitions import BY_KEY
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.kafka import avro_codec
from backend.kafka.batcher import MAX_WINDOW_NS, SensorBatcher
import logging

log = logging.getLogger(__name__)

_LOG_EVERY_S = 10.0
_UNHEALTHY_AFTER_ERROR_S = 30.0   # link shown bad this long after a failure

# librdkafka finds the system CA bundle for the broker's TLS by itself, but not
# for the HTTPS call that buys the Auth0 token (OIDC): its bundled curl looks
# only at the RHEL path, which Raspberry Pi OS does not have, so every token
# request failed with "error adding trust anchors from file:
# /etc/pki/tls/certs/ca-bundle.crt" (seen on the car 2026-10-28).
_CA_BUNDLES = (
    "/etc/ssl/certs/ca-certificates.crt",   # Debian, Raspberry Pi OS, Ubuntu
    "/etc/pki/tls/certs/ca-bundle.crt",     # RHEL, Fedora
    "/etc/ssl/cert.pem",                    # macOS, Alpine
)


def system_ca_bundle() -> str | None:
    """The first CA bundle present on this machine, for https.ca.location."""
    return next((p for p in _CA_BUNDLES if os.path.isfile(p)), None)


def build_connection_config(bootstrap: str, *, security: str, client_id: str, oauth: dict | None) -> dict:
    """The librdkafka settings every client of the race Kafka shares: where
    the broker is and how to log in. `security` is "sasl_ssl" (race Kafka:
    TLS + Auth0 client credentials, the OIDC flow run by librdkafka) or
    "plaintext" (chronoracer/core/dev-only/dev-docker/kafka on localhost:9092)."""
    cfg = {
        "bootstrap.servers": bootstrap,
        "client.id": client_id,
    }
    sec = (security or "").lower()
    if sec == "plaintext":
        return cfg
    if sec != "sasl_ssl":
        raise ValueError(f"KAFKA_SECURITY must be sasl_ssl or plaintext, not {security!r}")
    if not oauth:
        raise ValueError("sasl_ssl needs the Auth0 client settings")
    missing = [k for k in ("client_id", "client_secret", "token_url", "audience") if not oauth.get(k)]
    if missing:
        raise ValueError("Auth0 client setting missing: " + ", ".join(missing)
                         + " (OKTA_CLIENT_SECRET in the environment or secrets_local.py)")
    cfg.update({
        "security.protocol": "SASL_SSL",
        "sasl.mechanism": "OAUTHBEARER",
        "sasl.oauthbearer.method": "oidc",
        "sasl.oauthbearer.client.id": oauth["client_id"],
        "sasl.oauthbearer.client.secret": oauth["client_secret"],
        "sasl.oauthbearer.token.endpoint.url": oauth["token_url"],
        "sasl.oauthbearer.extensions": f"audience={oauth['audience']}",
    })
    ca = system_ca_bundle()
    if ca:
        cfg["https.ca.location"] = ca
    return cfg


def build_producer_config(bootstrap: str, *, security: str, client_id: str, oauth: dict | None,
                          queue_max_messages: int = 100_000, message_timeout_ms: int = 1_800_000) -> dict:
    """The connection settings plus what the `data` producer needs."""
    cfg = build_connection_config(bootstrap, security=security, client_id=client_id, oauth=oauth)
    cfg.update({
        "compression.type": "lz4",            # one of the two codecs Core is built with
        "linger.ms": 50,
        "queue.buffering.max.messages": int(queue_max_messages),
        "message.timeout.ms": int(message_timeout_ms),
        "enable.idempotence": False,          # at-least-once is the contract; Influx writes are idempotent
    })
    return cfg


class KafkaTelemetryService:
    def __init__(self, bus: TelemetryBus, *, bootstrap: str, topic: str = "data",
                 security: str = "sasl_ssl", oauth: dict | None = None, client_id: str = "electra-car",
                 flush_interval: float = 0.5, window_ns: int = MAX_WINDOW_NS,
                 producer=None, clock_ns: Callable[[], int] = time.time_ns):
        self._bus = bus
        self._topic = topic
        self._interval = float(flush_interval)
        self._clock = clock_ns
        self._batcher = SensorBatcher(window_ns)
        self._lock = threading.Lock()
        self._stats = {"batches": 0, "readings": 0, "skipped": 0, "dropped": 0, "delivery_errors": 0}
        self._last_log = 0.0
        self._last_error = None            # monotonic of the last drop / delivery error
        self._running = False
        self._thread: threading.Thread | None = None
        self._bootstrap = bootstrap
        if producer is None:
            from confluent_kafka import Producer
            producer = Producer(build_producer_config(bootstrap, security=security,
                                                     client_id=client_id, oauth=oauth))
        self._producer = producer
        bus.subscribe_prefix("sensor/", self._on_sensor)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="kafka-producer", daemon=True)
        self._thread.start()
        log.info(f"[kafka] producer started → {self._bootstrap} topic {self._topic}, "
              f"flush every {self._interval:.2f}s")

    def stop(self, timeout: float = 10.0) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=self._interval + 1.0)
            self._thread = None
        self.flush()                       # what arrived since the last tick
        try:
            left = self._producer.flush(timeout)
            if left:
                log.warning(f"[kafka] stopped with {left} messages undelivered")
        except Exception as e:
            log.warning("[kafka] flush on stop failed: %s", e)

    def stats(self) -> dict:
        with self._lock:
            return dict(self._stats)

    def link_state(self) -> dict:
        """stats() plus `running` and `healthy` (running and no dropped batch or
        delivery error in the last 30 s) — for the diag row and the dash's
        server dot. librdkafka reconnects on its own; a failure is only
        visible here once a batch is dropped or reported undelivered."""
        with self._lock:
            st = dict(self._stats)
            last_err = self._last_error
        st["running"] = self._running
        st["healthy"] = self._running and (last_err is None or
                                           time.monotonic() - last_err >= _UNHEALTHY_AFTER_ERROR_S)
        return st

    # ── Bus → batcher ─────────────────────────────────────────────────────────

    def _on_sensor(self, topic: str, data) -> None:
        ch = BY_KEY.get(topic[len("sensor/"):])
        kafka_id = ch["kafka_id"] if ch else None
        try:
            value = float(data)
        except (TypeError, ValueError):
            value = None
        if kafka_id is None or value is None:
            with self._lock:
                self._stats["skipped"] += 1
            return
        self._batcher.add(kafka_id, self._clock(), value)

    # ── Batcher → Kafka ───────────────────────────────────────────────────────

    def flush(self) -> None:
        batches = self._batcher.drain()
        if not batches:
            return
        sent = readings = dropped = 0
        for sensor_id, first_ts, rs in batches:
            try:
                self._producer.produce(self._topic, avro_codec.encode(sensor_id, first_ts, rs),
                                       key=sensor_id, on_delivery=self._on_delivery)
                sent += 1
                readings += len(rs)
            except BufferError:            # librdkafka queue full: broker unreachable for too long
                dropped += 1
            except Exception as e:
                dropped += 1
                self._log(f"produce failed: {e}")
        try:
            self._producer.poll(0)         # run delivery callbacks
        except Exception as e:
            self._log(f"poll failed: {e}")
        with self._lock:
            self._stats["batches"] += sent
            self._stats["readings"] += readings
            self._stats["dropped"] += dropped
            if dropped:
                self._last_error = time.monotonic()
        if dropped:
            self._log(f"{dropped} batches dropped, send queue full")

    def _on_delivery(self, err, msg) -> None:
        if err is not None:
            with self._lock:
                self._stats["delivery_errors"] += 1
                self._last_error = time.monotonic()
            self._log(f"delivery failed: {err}")

    def _loop(self) -> None:
        next_t = time.monotonic()
        while self._running:
            self.flush()
            next_t += self._interval
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()

    def _log(self, msg: str) -> None:
        now = time.monotonic()
        if now - self._last_log >= _LOG_EVERY_S:
            self._last_log = now
            log.warning("[kafka] %s", msg)
