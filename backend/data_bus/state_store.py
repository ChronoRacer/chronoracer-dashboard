"""
StateStore — single source of truth for current sensor values.

Subscribes to the sensor/* prefix on the TelemetryBus.
Thread-safe: acquisition threads write via bus; Qt main thread reads
via get_sensor_values() / get_sensor_timestamps().
Does not know about Qt or QML.

Timestamps are time.monotonic(): the Pi has no RTC, so the wall clock jumps
when NTP or the GPS sets it after boot, and a reading's age must not jump
with it. Every reader of get_sensor_timestamps() compares against
time.monotonic() too.
"""
import threading
import time
from typing import Any, Callable

from backend.data_bus.telemetry_bus import TelemetryBus


class StateStore:
    def __init__(self, bus: TelemetryBus, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.RLock()
        self._sensor_values: dict[str, float] = {}
        self._sensor_timestamps: dict[str, float] = {}

        bus.subscribe_prefix("sensor/", self._on_sensor)

    def _on_sensor(self, topic: str, data: Any) -> None:
        key = topic[len("sensor/"):]
        with self._lock:
            try:
                self._sensor_values[key] = float(data)
                self._sensor_timestamps[key] = self._clock()
            except (TypeError, ValueError):
                pass

    def get_sensor_values(self) -> dict[str, float]:
        """Shallow copy — safe to call from any thread."""
        with self._lock:
            return dict(self._sensor_values)

    def get_sensor_timestamps(self) -> dict[str, float]:
        """key -> monotonic time of its last reading (see the module docstring)."""
        with self._lock:
            return dict(self._sensor_timestamps)

