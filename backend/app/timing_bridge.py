"""
TimingBridge — the race strip's data for QML (context property `timing`).

Listens to the lap timer's bus events (backend/timing/bus_sink.py), which
arrive on the GPS thread, and moves them onto the GUI thread through a
queued signal. Everything QML shows is already formatted; the running lap
clock ticks at 10 Hz from the moment the lap-start event arrived.

Sector boxes: this lap's finished sectors ("done"), the one being driven
("current"), and for the rest last lap's time, dimmed ("previous") — so the
last sector of a lap doesn't vanish the instant the car crosses the line.
"""
import time
from typing import Callable, Optional

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from backend.menu import formatting

TOPICS = ("event/timing_reset", "event/lap_started", "event/sector_crossed",
          "event/lap_completed", "sensor/gps_delta_best")
NEW_BEST_SECS = 2.0


class TimingBridge(QObject):
    changed = Signal()
    _event = Signal(str, object)

    def __init__(self, bus, clock: Callable[[], float] = time.monotonic, parent=None):
        super().__init__(parent)
        self._clock = clock
        self._armed = False
        self._track = ""
        self._count = 1
        self._lap = 0
        self._lap_start: Optional[float] = None
        self._last: Optional[float] = None
        self._best: Optional[float] = None
        self._delta: Optional[float] = None
        self._this_lap: dict[int, float] = {}
        self._prev_lap: dict[int, float] = {}
        self._new_best_until = 0.0
        self._lap_text = formatting.NONE
        self._event.connect(self._on_event)
        for topic in TOPICS:
            bus.subscribe(topic, self._from_bus)
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    # ── QML ──────────────────────────────────────────────────────────────────
    @Property(bool, notify=changed)
    def armed(self):
        return self._armed

    @Property(str, notify=changed)
    def trackName(self):
        return self._track

    @Property(int, notify=changed)
    def lap(self):
        return self._lap

    @Property(int, notify=changed)
    def sectorCount(self):
        return self._count

    @Property(str, notify=changed)
    def lapTimeText(self):
        return self._lap_text

    @Property(str, notify=changed)
    def lastLapText(self):
        return formatting.lap_time(self._last)

    @Property(str, notify=changed)
    def bestLapText(self):
        return formatting.lap_time(self._best)

    @Property(str, notify=changed)
    def deltaText(self):
        return formatting.delta(self._delta)

    @Property(bool, notify=changed)
    def newBest(self):
        return self._clock() < self._new_best_until

    @Property("QVariantList", notify=changed)
    def sectors(self):
        out = []
        current = len(self._this_lap) + 1 if self._lap_start is not None else 0
        for n in range(1, self._count + 1):
            if n in self._this_lap:
                out.append({"label": f"S{n}", "time": formatting.lap_time(self._this_lap[n]), "state": "done"})
            elif n == current:
                out.append({"label": f"S{n}", "time": formatting.lap_time(self._prev_lap.get(n)), "state": "current"})
            elif n in self._prev_lap:
                out.append({"label": f"S{n}", "time": formatting.lap_time(self._prev_lap[n]), "state": "previous"})
            else:
                out.append({"label": f"S{n}", "time": formatting.NONE, "state": "pending"})
        return out

    def stop(self) -> None:
        self._timer.stop()

    # ── events ───────────────────────────────────────────────────────────────
    def _from_bus(self, topic: str, data) -> None:
        self._event.emit(topic, data)          # queued onto the GUI thread

    @Slot(str, object)
    def _on_event(self, topic: str, data) -> None:
        data = data if isinstance(data, dict) else {"value": data}
        if topic == "event/timing_reset":
            self._armed = data.get("track") is not None
            self._track = data.get("track") or ""
            self._count = max(1, int(data.get("sectors") or 1))
            self._lap, self._lap_start = 0, None
            self._last = self._best = self._delta = None
            self._this_lap, self._prev_lap = {}, {}
            self._lap_text = formatting.NONE
        elif topic == "event/lap_started":
            self._start_lap(int(data.get("lap_num", self._lap + 1)))
        elif topic == "event/sector_crossed":
            sector, secs = data.get("sector"), data.get("sector_time")
            if isinstance(sector, int) and isinstance(secs, (int, float)):
                self._this_lap[sector] = float(secs)
        elif topic == "event/lap_completed":
            self._last = float(data.get("lap_time", 0.0))
            best = data.get("best_lap_time")
            if isinstance(best, (int, float)):           # None: no certain lap yet — keep what is shown
                self._best = float(best)
                if self._last <= self._best + 1e-9:
                    self._new_best_until = self._clock() + NEW_BEST_SECS
            sectors = data.get("sectors") or []
            self._prev_lap = {i: float(s) for i, s in enumerate(sectors, 1) if isinstance(s, (int, float))}
            self._start_lap(int(data.get("lap_num", self._lap)) + 1)
        elif topic == "sensor/gps_delta_best":
            value = data.get("value")
            self._delta = float(value) if isinstance(value, (int, float)) else None
        self.changed.emit()

    def _start_lap(self, number: int) -> None:
        if number == self._lap and self._lap_start is not None:
            return                             # lap_completed already started it
        self._lap = number
        self._lap_start = self._clock()
        self._this_lap = {}
        self._delta = None

    def _tick(self) -> None:
        text = formatting.NONE if self._lap_start is None else formatting.lap_time(self._clock() - self._lap_start, 1)
        expired_best = self._new_best_until and self._clock() >= self._new_best_until
        if text != self._lap_text or expired_best:
            if expired_best:
                self._new_best_until = 0.0
            self._lap_text = text
            self.changed.emit()
