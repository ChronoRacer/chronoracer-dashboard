"""
KafkaUplink — starts the Chronoracer producer once its Auth0 client secret
is in hand, and keeps trying in the background while it is not.

The secret comes from `get_secret`: a constant when OKTA_CLIENT_SECRET is set
(dev laptops), a Secret Manager read with the car service account key on
the car (backend/kafka/gcp_secret.py). That read needs the network, and the
car may start in the pits before the modem has a link, so a failed read is
retried every `retry_s` — the dash runs without the uplink meanwhile, and
the producer appears by itself once a read succeeds. A `make_service` that
raises (bad settings) is final: nothing a retry would change.

Looks like the service to its users (link_state, stop), so the connectivity
dot and the shutdown path need not know whether the producer exists yet.

The same secret also opens the way back: `make_consumer` builds the reader of
the operator's flags and messages (backend/kafka/event_consumer.py) right
after the producer. If it cannot be built the car still sends its data; the
link dot shows the producer only.
"""
import logging
import threading
from typing import Callable, Optional

from backend.kafka.event_consumer import OperatorEventConsumer
from backend.kafka.gcp_secret import fetch_secret
from backend.kafka.kafka_service import KafkaTelemetryService

log = logging.getLogger(__name__)

OFF = {"running": False, "healthy": False}


class KafkaUplink:
    def __init__(self, make_service: Callable[[str], object], get_secret: Callable[[], str],
                 *, retry_s: float = 30.0, make_consumer: Optional[Callable[[str], object]] = None):
        self._make = make_service
        self._make_consumer = make_consumer
        self._get_secret = get_secret
        self._retry_s = float(retry_s)
        self._service = None
        self._consumer = None
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    @property
    def service(self):
        return self._service

    @property
    def consumer(self):
        return self._consumer

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def attempt(self) -> Optional[bool]:
        """One try. True: the service is up. False: no secret yet, retry
        later. None: the service cannot be built, give up."""
        try:
            secret = self._get_secret()
        except Exception as e:
            log.warning("[kafka] client secret unavailable, retrying in %.0fs: %s", self._retry_s, e)
            return False
        if not secret:
            log.warning("[kafka] client secret empty, retrying in %.0fs", self._retry_s)
            return False
        try:
            self._service = self._make(secret)
        except Exception as e:
            log.warning("[kafka] not started: %s", e)
            return None
        if self._make_consumer is not None:
            try:
                self._consumer = self._make_consumer(secret)
            except Exception as e:
                log.warning("[kafka] operator messages not started: %s", e)
        return True

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="kafka-uplink", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            if self.attempt() is not False:
                return
            self._stop.wait(self._retry_s)

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None
        if self._consumer is not None:
            self._consumer.stop()
        if self._service is not None:
            self._service.stop(timeout)

    def link_state(self) -> dict:
        return self._service.link_state() if self._service is not None else dict(OFF)

    def stats(self) -> dict:
        return self._service.stats() if self._service is not None else {}


def from_config(bus, cfg) -> Optional[KafkaUplink]:
    """The uplink as config.py describes it, not yet started. None when the
    race Kafka would need a secret and there is no way to get one."""
    def oauth(secret: str) -> dict:
        return {"client_id": cfg.KAFKA_OAUTH_CLIENT_ID,
                "client_secret": secret,
                "token_url": cfg.KAFKA_OAUTH_TOKEN_URL,
                "audience": cfg.KAFKA_OAUTH_AUDIENCE}

    def make(secret: str):
        svc = KafkaTelemetryService(
            bus,
            bootstrap=cfg.KAFKA_BOOTSTRAP,
            topic=cfg.KAFKA_DATA_TOPIC,
            security=cfg.KAFKA_SECURITY,
            client_id=cfg.KAFKA_CLIENT_ID,
            oauth=oauth(secret),
            flush_interval=cfg.KAFKA_FLUSH_INTERVAL,
        )
        svc.start()
        return svc

    def make_consumer(secret: str):
        consumer = OperatorEventConsumer(
            bus,
            bootstrap=cfg.KAFKA_BOOTSTRAP,
            topic=cfg.KAFKA_EVENT_TOPIC,
            security=cfg.KAFKA_SECURITY,
            client_id=cfg.KAFKA_CLIENT_ID,
            oauth=oauth(secret),
            max_late_s=cfg.OPERATOR_MESSAGE_MAX_LATE_S,
        )
        consumer.start()
        return consumer

    if cfg.KAFKA_SECURITY != "sasl_ssl":
        get_secret = lambda: "-"           # the dev docker Kafka: no auth, oauth ignored  # noqa: E731
    elif cfg.KAFKA_OAUTH_CLIENT_SECRET:
        get_secret = lambda: cfg.KAFKA_OAUTH_CLIENT_SECRET   # noqa: E731
    elif cfg.CAR_SA_KEY:
        get_secret = lambda: fetch_secret(cfg.CAR_SA_KEY, cfg.GCP_PROJECT, cfg.OKTA_SECRET_NAME)  # noqa: E731
    else:
        log.warning("[kafka] not started: no OKTA_CLIENT_SECRET and no CAR_SA_KEY "
                    "(the car service account key) to read it from Secret Manager")
        return None
    return KafkaUplink(make, get_secret, retry_s=cfg.KAFKA_SECRET_RETRY_S,
                       make_consumer=make_consumer if cfg.KAFKA_EVENTS_ENABLED else None)
