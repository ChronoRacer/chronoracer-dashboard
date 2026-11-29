"""
SimService — the desk simulator as a data source (cars/symulator.json,
source type "sim"). Stands in for the car and the RaceBox at once: every
sensor channel at SIM_SENSOR_HZ as a smooth random walk inside the
channel's range, and GPS frames at SIM_GPS_HZ through the RaceBox's own
bus_updates(), so the dash, the recorders and the Chronoracer uplink see
exactly the topics and payloads a real car gives them.

Rate is how often the channels are sampled: raising SIM_SENSOR_HZ is the load
test. Every sample is one step of the walk, so the values also wander faster.

The generator runs on its own thread like the other sources; tick() is the
one step it repeats, with the clock injected so tests drive it without a
thread or real time.
"""
import math
import random
import threading
import time
from typing import Callable, Optional

from backend.channels.definitions import BY_KEY
from backend.data_sources.racebox_service import bus_updates
from backend.data_sources.sim.channels import CAR_KEYS, GPS_KEYS, SENSOR_KEYS
from backend.gps.feed import WEEK_MS
import logging

log = logging.getLogger(__name__)

MIN_HZ, MAX_HZ = 1, 2000
DEFAULT_SENSOR_HZ, DEFAULT_GPS_HZ = 6, 25          # the Corolla's OBD polling, the RaceBox
# Where the car "is" without a track: a 30 m circle once a minute near Tor
# Kielce, so the map and the fix have something to show.
ORIGIN = (50.8130, 20.7310)
CIRCLE_RADIUS_M, CIRCLE_PERIOD_S = 30.0, 60.0
_M_PER_DEG_LAT = 111_195.0
_WALK_STEP = 0.01                                    # of the channel's range, per sample (σ)


def _rate(cfg: dict, name: str, default: int) -> int:
    value = cfg.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or not MIN_HZ <= value <= MAX_HZ:
        raise ValueError(f"{name}: liczba całkowita {MIN_HZ}–{MAX_HZ} Hz, nie {value!r}")
    return value


class _Walk:
    """One channel's value: a random walk reflected at the channel's range
    (or ±1 per step around 0 for a channel without a range)."""

    def __init__(self, key: str, rng: random.Random):
        c = BY_KEY[key]
        lo, hi = c["min"], c["max"]
        self._bounded = lo is not None and hi is not None
        self._lo, self._hi = (float(lo), float(hi)) if self._bounded else (-math.inf, math.inf)
        self._step = (self._hi - self._lo) * _WALK_STEP if self._bounded else 1.0
        self.value = (self._lo + self._hi) / 2.0 if self._bounded else 0.0
        self._rng = rng

    def next(self) -> float:
        v = self.value + self._rng.gauss(0.0, self._step)
        if v < self._lo:
            v = 2 * self._lo - v
        if v > self._hi:
            v = 2 * self._hi - v
        self.value = min(max(v, self._lo), self._hi)
        return self.value


class SimService:
    def __init__(self, bus, cfg: dict, *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, rng: Optional[random.Random] = None):
        self._bus = bus
        self.sensor_hz = _rate(cfg, "SIM_SENSOR_HZ", DEFAULT_SENSOR_HZ)
        self.gps_hz = _rate(cfg, "SIM_GPS_HZ", DEFAULT_GPS_HZ)
        self._clock, self._sleep = clock, sleep
        self._rng = rng or random.Random()
        self._walks = {k: _Walk(k, self._rng) for k in CAR_KEYS}
        self._started = clock()
        self._next_sensor = self._next_gps = self._started
        self._itow_ms = 0
        self._gps_frames = 0
        self._running = False
        self._thread: Optional[threading.Thread] = None

    # ── source contract ───────────────────────────────────────────────────────

    def channels(self) -> set:
        return set(SENSOR_KEYS)

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._bus.publish("event/obd_status", {"connected": True, "state": "connected",
                                               "via": "sim", "port": "", "ts": time.time()})
        self._thread = threading.Thread(target=self._run, name="SimThread", daemon=True)
        self._thread.start()
        log.info(f"[sim] generator: czujniki {self.sensor_hz} Hz, GPS {self.gps_hz} Hz")

    def stop(self) -> None:
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    # ── the step ──────────────────────────────────────────────────────────────

    def tick(self) -> None:
        """Publish whatever is due at the clock's time. A sample set that fell
        behind (the thread was starved) is published once, not caught up."""
        now = self._clock()
        if now >= self._next_sensor:
            self._publish_sensors()
            self._next_sensor = self._advance(self._next_sensor, 1.0 / self.sensor_hz, now)
        if now >= self._next_gps:
            self._publish_gps()
            self._next_gps = self._advance(self._next_gps, 1.0 / self.gps_hz, now)

    @staticmethod
    def _advance(due: float, period: float, now: float) -> float:
        due += period
        return due if due > now else now + period

    def _publish_sensors(self) -> None:
        for key, walk in self._walks.items():
            self._bus.publish(f"sensor/{key}", float(walk.next()))

    def _publish_gps(self) -> None:
        # A frame is the next 1/gps_hz of the drive, as from the RaceBox, and the
        # car's place on the circle follows that time, not the wall clock. A frame
        # that comes late (the thread was starved) is then still the next point
        # of the same drive: the lap timer sees a car that drove, not one that
        # jumped ahead while its clock stood still.
        self._itow_ms = (self._itow_ms + round(1000.0 / self.gps_hz)) % WEEK_MS
        self._gps_frames += 1
        angle = 2 * math.pi * ((self._gps_frames / self.gps_hz) % CIRCLE_PERIOD_S) / CIRCLE_PERIOD_S
        north, east = CIRCLE_RADIUS_M * math.cos(angle), CIRCLE_RADIUS_M * math.sin(angle)
        lat = ORIGIN[0] + north / _M_PER_DEG_LAT
        lon = ORIGIN[1] + east / (_M_PER_DEG_LAT * math.cos(math.radians(ORIGIN[0])))
        speed_kmh = 2 * math.pi * CIRCLE_RADIUS_M / CIRCLE_PERIOD_S * 3.6
        msg = {"fix": 3, "sats": 14, "pdop": 0.9, "lat": lat, "lon": lon, "speed_kmh": speed_kmh,
               "heading_deg": (math.degrees(angle) + 90.0) % 360.0, "alt_m": 300.0,
               "itow_ms": self._itow_ms, "hacc_m": 1.0}
        for topic, data in bus_updates(msg):
            if topic.startswith("sensor/") and topic[7:] not in GPS_KEYS:
                continue
            self._bus.publish(topic, data)

    def _run(self) -> None:
        try:
            while self._running:
                self.tick()
                due = min(self._next_sensor, self._next_gps)
                self._sleep(max(0.0, min(due - self._clock(), 0.05)))
        except Exception as e:
            log.warning(f"[sim] generator error: {type(e).__name__}: {e}")
        finally:
            self._running = False
