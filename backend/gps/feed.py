"""
GPS samples for lap timing and track recording: the RaceBox's per-frame
event/gps_sample (backend/data_sources/racebox_service.py) turned into
GpsSample values and handed to whoever listens — the lap timer during a race,
the track recorder while a track is being recorded.

Time base: the receiver's GPS time of week (iTOW) when it gives one. It steps
exactly 40 ms between RaceBox frames whatever Bluetooth did to their arrival,
so crossing times interpolate cleanly. iTOW restarts at 0 every Sunday
midnight (GPS time); a drop of more than half a week is that rollover, not
time running backwards. A receiver without iTOW gets the monotonic receive
time instead.
"""
import math
import threading
import time
from typing import Callable, Optional

from backend.gps.sample import GpsSample
import logging

log = logging.getLogger(__name__)

TOPIC = "event/gps_sample"
WEEK_MS = 604_800_000
_HALF_WEEK_MS = WEEK_MS // 2
_ERROR_LOG_EVERY_S = 30.0

Listener = Callable[[GpsSample], None]


def _finite(value) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("not a finite number")
    return number


class GpsSampleAdapter:
    """Bus payload (dict) -> GpsSample; None when the payload is malformed.
    Keeps the week count, so one adapter serves one receiver."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._last_itow: Optional[int] = None
        self._weeks_ms = 0

    def convert(self, data) -> Optional[GpsSample]:
        if not isinstance(data, dict):
            return None
        try:
            fix = data["fix"]
            if not isinstance(fix, (bool, int)):
                return None
            lat, lon = _finite(data["lat"]), _finite(data["lon"])
            speed = _finite(data.get("speed_kmh", 0.0))
            heading = _finite(data.get("heading_deg", 0.0))
            sats = int(data.get("sats", 0))
            hacc = data.get("hacc_m")
            accuracy = None if hacc is None else _finite(hacc)
            itow = data.get("itow_ms")
            itow = None if itow is None else int(itow)
        except (KeyError, TypeError, ValueError):
            return None
        if fix and not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            return None
        if itow is not None and itow < 0:
            return None
        t = self._clock() if itow is None else self._unwrap(itow) / 1000.0
        return GpsSample(t=t, lat=lat, lon=lon, fix=bool(fix), speed_kmh=speed,
                         heading_deg=heading, sats=sats, accuracy_m=accuracy)

    def _unwrap(self, itow_ms: int) -> int:
        with self._lock:
            if self._last_itow is not None and itow_ms < self._last_itow - _HALF_WEEK_MS:
                self._weeks_ms += WEEK_MS
            self._last_itow = itow_ms
            return itow_ms + self._weeks_ms


class GpsFeed:
    """Subscribes to event/gps_sample (between start() and stop()) and hands
    every sample, fix or not, to its listeners — on the publisher's thread
    (the RaceBox's), so listeners must be quick. A listener that raises is
    logged and skipped; the others still get the sample."""

    def __init__(self, bus, adapter: Optional[GpsSampleAdapter] = None):
        self._bus = bus
        self._adapter = adapter or GpsSampleAdapter()
        self._lock = threading.Lock()
        self._listeners: list[Listener] = []
        self._last: Optional[GpsSample] = None
        self._failure_logged: dict = {}       # id(listener) -> monotonic time of its last logged failure

    @property
    def last(self) -> Optional[GpsSample]:
        """The latest sample received (with or without a fix), None before any."""
        with self._lock:
            return self._last

    def start(self) -> None:
        self._bus.subscribe(TOPIC, self._on_bus)

    def stop(self) -> None:
        self._bus.unsubscribe(TOPIC, self._on_bus)

    def add_listener(self, fn: Listener) -> None:
        with self._lock:
            if fn not in self._listeners:
                self._listeners.append(fn)

    def remove_listener(self, fn: Listener) -> None:
        with self._lock:
            for stored in self._listeners:
                if stored == fn:
                    self._listeners.remove(stored)
                    self._failure_logged.pop(id(stored), None)
                    break

    def _on_bus(self, topic: str, data) -> None:
        sample = self._adapter.convert(data)
        if sample is None:
            return
        with self._lock:
            self._last = sample
            listeners = list(self._listeners)    # a listener may add/remove listeners
        for fn in listeners:
            try:
                fn(sample)
            except Exception as e:
                self._log_failure(fn, e)

    def _log_failure(self, fn: Listener, error: Exception) -> None:
        # Samples come 25 times a second: one line per failing listener now and
        # then, not a journal flooded with the same traceback.
        now = time.monotonic()
        with self._lock:
            last = self._failure_logged.get(id(fn))
            if last is not None and now - last < _ERROR_LOG_EVERY_S:
                return
            self._failure_logged[id(fn)] = now
        name = getattr(fn, "__qualname__", repr(fn))
        log.warning(f"[gps] listener {name} failed: {type(error).__name__}: {error}")
