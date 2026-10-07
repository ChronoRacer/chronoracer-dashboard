"""
AppStatus — the few facts the main menu shows in its corner: which car,
GPS fix and satellites, whether the car's own data is coming in, and an
active alarm. Read from what already exists (the GPS feed's last sample, the
state store's timestamps, the dash's alarms) — no new polling.
"""
import time
from typing import Callable, Iterable, Optional

from backend.timing.sample import GpsSample

FRESH_SECS = 5.0


class AppStatus:
    def __init__(self, car_name: str, gps_last: Callable[[], Optional[GpsSample]],
                 stamps: Callable[[], dict], car_keys: Iterable[str],
                 alarms: Callable[[], list], clock: Callable[[], float] = time.time):
        self._car = car_name
        self._gps_last = gps_last
        self._stamps = stamps
        self._car_keys = tuple(car_keys)
        self._alarms = alarms
        self._clock = clock

    def status(self) -> dict:
        sample = self._gps_last()
        now = self._clock()
        stamps = self._stamps() or {}
        car_data = any(now - stamps.get(k, 0.0) <= FRESH_SECS for k in self._car_keys)
        alarm = ""
        for w in self._alarms() or []:
            name, value = w.get("name", ""), w.get("value")
            alarm = f"{name}: {value:g}" if isinstance(value, (int, float)) else str(name)
            break
        return {"car": self._car,
                "gpsFix": bool(sample is not None and sample.fix),
                "gpsSats": int(sample.sats) if sample is not None else 0,
                "obd": car_data,
                "alarm": alarm}
