"""
GpsSample — one GPS position as lap timing and track recording see it,
whatever the receiver. (The bus adapter and the fan-out to listeners are in
backend/timing/feed.py.)
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class GpsSample:
    t: float                      # seconds: GPS time of week when the receiver gives it, else monotonic receive time
    lat: float
    lon: float
    fix: bool                     # position valid (2D/3D fix); lat/lon meaningless otherwise
    speed_kmh: float = 0.0
    heading_deg: float = 0.0
    sats: int = 0
    accuracy_m: float | None = None   # horizontal accuracy estimate, when the receiver gives one
