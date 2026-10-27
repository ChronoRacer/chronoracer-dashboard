"""The status bar's two dots: the Wi-Fi network (name + bars) and the
Chronoracer link (the Kafka producer's health). Exposed to QML as the
`connectivity` context property.

The Wi-Fi probe shells out and can block for seconds when the driver
hangs, so it runs on its own daemon thread and hands each result to the
GUI thread through a queued signal; the Kafka link is a cheap in-process
read, refreshed by a QTimer.
"""
import logging
import threading
import time
from typing import Callable, Optional

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from backend.app.wifi import wifi_probe

log = logging.getLogger(__name__)

Probe = Callable[[], tuple[str, int]]


class ConnectivityViewModel(QObject):
    networkChanged = Signal()
    serverConnectedChanged = Signal()
    _probed = Signal(str, int)          # worker thread → GUI thread (queued)

    def __init__(self, *, probe: Probe = wifi_probe, probe_interval_s: float = 5.0,
                 link_interval_s: float = 2.0, kafka_service=None, parent=None):
        super().__init__(parent)
        self._probe = probe
        self._interval = float(probe_interval_s)
        self._name = ""
        self._bars = 0
        self._connected = False
        self._kafka = kafka_service
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._probed.connect(self._on_probed)
        self._linkTimer = QTimer(self)
        self._linkTimer.setInterval(max(1, int(link_interval_s * 1000)))
        self._linkTimer.timeout.connect(self.refresh_link)
        self._linkTimer.start()
        self.refresh_link()

    # ── Wi-Fi ─────────────────────────────────────────────────────────────────
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="wifi-probe", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._linkTimer.stop()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                name, bars = self._probe()
            except Exception as e:
                log.debug("[wifi] probe failed: %s", e)
                name, bars = "", 0
            self._probed.emit(str(name), int(bars))
            self._stop.wait(self._interval)

    @Slot(str, int)
    def _on_probed(self, name: str, bars: int) -> None:
        if (name, bars) != (self._name, self._bars):
            self._name, self._bars = name, bars
            self.networkChanged.emit()

    @Property(str, notify=networkChanged)
    def networkName(self) -> str:
        return self._name

    @Property(int, notify=networkChanged)
    def signalStrength(self) -> int:
        return self._bars

    # ── Chronoracer link ──────────────────────────────────────────────────────
    def set_kafka_service(self, svc) -> None:
        """The Kafka producer (None when KAFKA_ENABLED=0: the dot stays off)."""
        self._kafka = svc
        self.refresh_link()

    @Slot()
    def refresh_link(self) -> None:
        try:
            connected = bool(self._kafka) and bool(self._kafka.link_state()["healthy"])
        except Exception as e:
            log.debug("[link] state unavailable: %s", e)
            connected = False
        if connected != self._connected:
            self._connected = connected
            self.serverConnectedChanged.emit()

    @Property(bool, notify=serverConnectedChanged)
    def serverConnected(self) -> bool:
        return self._connected

    # ── time, for the diag row (what the pit wall calls "now") ───────────────
    @staticmethod
    def now() -> float:
        return time.time()
