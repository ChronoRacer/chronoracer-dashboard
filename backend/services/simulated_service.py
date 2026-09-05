"""
SimulatedService — publishes smooth fake sensor data at ~24 Hz.

Activated by --sim CLI flag or when called explicitly.
Uses the same random-walk logic as the original sensors.py.
Sensor keys match sensor_profiles.py sensorIndex mapping:
  oil_temperature (0), water_temperature (1), oil_pressure (2),
  brake_temp_fl (3), brake_temp_fr (4), brake_temp_rl (5), brake_temp_rr (6),
  tire_pressure_fl (7), tire_pressure_fr (8), tire_pressure_rl (9),
  tire_pressure_rr (10), ambient_temperature (11)
"""
import random
import threading
import time
from typing import Optional

from services.telemetry_bus import TelemetryBus

# (sensor_key, min, max, initial_range_min, initial_range_max, variation, update_rate)
_SENSOR_SPECS = [
    ("oil_temperature",      80,  120, 85,  95,  0.5,  24),
    ("water_temperature",    70,  105, 78,  88,  0.5,  24),
    ("oil_pressure",         2.0, 6.0, 3.5, 4.5, 0.1,  24),
    ("brake_temp_fl",       100,  400, 150, 250, 2.0,  24),
    ("brake_temp_fr",       100,  400, 150, 250, 2.0,  24),
    ("brake_temp_rl",        80,  350, 120, 200, 1.5,  24),
    ("brake_temp_rr",        80,  350, 120, 200, 1.5,  24),
    ("tire_pressure_fl",    1.6,  2.5, 1.9, 2.2, 0.02, 24),
    ("tire_pressure_fr",    1.6,  2.5, 1.9, 2.2, 0.02, 24),
    ("tire_pressure_rl",    1.5,  2.4, 1.8, 2.1, 0.02, 24),
    ("tire_pressure_rr",    1.5,  2.4, 1.8, 2.1, 0.02, 24),
    ("ambient_temperature", -40,   85,  18,  25, 0.1,  24),
    ("fuel_level",           0,   100,  55,  75, 0.08, 24),
    ("fuel_aux",             0,   100,  30,  45, 0.06, 24),
]

_INTERVAL = 1.0 / 24  # ~24 Hz


class SimulatedService:
    def __init__(self, bus: TelemetryBus):
        self._bus = bus
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

        # Initialise current values and tick counters
        self._values: dict[str, float] = {}
        self._ticks: dict[str, int] = {}
        for spec in _SENSOR_SPECS:
            key = spec[0]
            self._values[key] = random.uniform(spec[3], spec[4])
            self._ticks[key] = 0

    def start(self) -> None:
        with self._lock:
            if self._running:
                return
            self._running = True
            self._thread = threading.Thread(
                target=self._run, name="SimulatedService", daemon=True
            )
            self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._running = False

    def _run(self) -> None:
        while self._running:
            t0 = time.monotonic()
            self._tick()
            elapsed = time.monotonic() - t0
            sleep = _INTERVAL - elapsed
            if sleep > 0:
                time.sleep(sleep)

    def _tick(self) -> None:
        for spec in _SENSOR_SPECS:
            key, lo, hi, _, _, variation, update_rate = spec
            self._ticks[key] += 1
            if self._ticks[key] >= update_rate:
                self._ticks[key] = 0
                change = random.uniform(-variation, variation)
                new_val = self._values[key] + change
                self._values[key] = max(lo, min(new_val, hi))
            value = round(self._values[key], 2)
            self._bus.publish(f"sensor/{key}", value)
