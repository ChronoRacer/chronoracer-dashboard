"""
SimSensorService — a synthetic "Symulowany" temperature channel.

Publishes sensor/simulated_temp on the bus a couple of times a second: a sine
wave (one minute per cycle, 90–110 °C) with a little noise, so it looks like a
real temperature sender warming up and cooling down. Exists so the dash, the
telemetry uplink and the pit-wall mirror can be exercised end-to-end without
any hardware attached. Registry entry: sensor_profiles.DEFAULT_SENSOR_PROFILES
["simulated_temp"]; catalog entry: sensor_catalog (source "sim").
"""
import math
import random
import threading
import time

KEY = "simulated_temp"


class SimSensorService:
    def __init__(self, bus, period: float = 0.5,
                 base: float = 100.0, amplitude: float = 10.0,
                 cycle_secs: float = 60.0, noise: float = 0.3):
        # Defaults: swings 90–110 °C, touching both ends about once a minute.
        self._bus = bus
        self._period = period
        self._base = base
        self._amp = amplitude
        self._cycle = cycle_secs
        self._noise = noise
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(target=self._run, name="sim-sensor", daemon=True)
        self._thread.start()
        print(f"[SimSensor] publishing sensor/{KEY} every {self._period:.1f}s "
              f"({self._base - self._amp:.0f}–{self._base + self._amp:.0f} °C, {self._cycle:.0f}s cycle)")

    def channels(self) -> set:
        return {KEY}

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _run(self) -> None:
        t0 = time.monotonic()
        while not self._stop.is_set():
            t = time.monotonic() - t0
            value = self._base + self._amp * math.sin(2 * math.pi * t / self._cycle) \
                    + random.uniform(-self._noise, self._noise)
            try:
                self._bus.publish(f"sensor/{KEY}", round(value, 1))
            except Exception as e:
                print("[SimSensor] publish error:", e)
            self._stop.wait(self._period)
