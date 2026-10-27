"""
StateStore — single source of truth for current sensor values and session state.

Subscribes to sensor/* and event/* prefixes on the TelemetryBus.
Thread-safe: acquisition threads write via bus; Qt main thread reads
via get_sensor_values() / get_session().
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
        self._session: dict[str, Any] = {
            "started_at": time.time(),
            "driver": "Default",
        }

        bus.subscribe_prefix("sensor/", self._on_sensor)
        bus.subscribe_prefix("event/", self._on_event)

    def _on_sensor(self, topic: str, data: Any) -> None:
        key = topic[len("sensor/"):]
        with self._lock:
            try:
                self._sensor_values[key] = float(data)
                self._sensor_timestamps[key] = self._clock()
            except (TypeError, ValueError):
                pass

    def _on_event(self, topic: str, data: Any) -> None:
        event_type = topic[len("event/"):]
        with self._lock:
            if event_type == "driver_change" and isinstance(data, dict):
                driver = data.get("driver")
                if driver:
                    self._session["driver"] = driver

    def get_sensor_values(self) -> dict[str, float]:
        """Shallow copy — safe to call from any thread."""
        with self._lock:
            return dict(self._sensor_values)

    def get_sensor_value(self, key: str, default: float = 0.0) -> float:
        with self._lock:
            return self._sensor_values.get(key, default)

    def get_sensor_timestamps(self) -> dict[str, float]:
        """key -> monotonic time of its last reading (see the module docstring)."""
        with self._lock:
            return dict(self._sensor_timestamps)

    def get_session(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._session)

    def set_session_field(self, key: str, value: Any) -> None:
        with self._lock:
            self._session[key] = value
