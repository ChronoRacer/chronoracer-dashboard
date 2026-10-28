"""
AppStatus — the few facts the menu shows about the car in use: its name,
whether each data source is delivering, GPS fix and satellites, and an
active alarm. Read from what already exists (the GPS feed's last sample, the
state store's timestamps, the dash's alarms) — no new polling.

A source is delivering when any of its channels changed within FRESH_SECS
(the state store's stamps are monotonic, so the clock here is too).
The GPS fix counts only while the GPS source is delivering: a RaceBox that
dropped its link leaves its last sample behind, fix and all.
"""
import time
from typing import Callable, Mapping, Optional

from backend.cars.catalog import source_role
from backend.gps.sample import GpsSample

FRESH_SECS = 5.0


class AppStatus:
    def __init__(self, car_name: str, gps_last: Callable[[], Optional[GpsSample]],
                 stamps: Callable[[], dict], channel_sources: Mapping[str, str],
                 alarms: Callable[[], list], clock: Callable[[], float] = time.monotonic):
        self._car = car_name
        self._gps_last = gps_last
        self._stamps = stamps
        self._channels: dict[str, list[str]] = {}          # source type -> its channel keys
        for key, source in channel_sources.items():
            self._channels.setdefault(source, []).append(key)
        self._alarms = alarms
        self._clock = clock

    def status(self) -> dict:
        now = self._clock()
        stamps = self._stamps() or {}
        sources = {source: any(now - stamps.get(k, float("-inf")) <= FRESH_SECS for k in keys)
                   for source, keys in self._channels.items()}
        gps_on = any(on for source, on in sources.items() if source_role(source) in ("gps", "both"))
        sample = self._gps_last() if gps_on else None
        alarm = ""
        for w in self._alarms() or []:
            name, value = w.get("name", ""), w.get("value")
            alarm = f"{name}: {value:g}" if isinstance(value, (int, float)) else str(name)
            break
        return {"car": self._car,
                "gpsFix": bool(sample is not None and sample.fix),
                "gpsSats": int(sample.sats) if sample is not None else 0,
                "obd": any(on for source, on in sources.items() if source_role(source) in ("car", "both")),
                "sources": sources,
                "alarm": alarm}
