"""
Lap timing contracts.

LapTimer turns GPS samples into laps and sectors for one armed track;
TimingSink receives what it measured. Today there is one timer (gates crossed
by the GPS track, backend/timing/gate_timer.py); a transponder/beacon timer
would be another LapTimer, and the race mode, the dash and the session record
would not change.
"""
from dataclasses import dataclass
from typing import Iterable, Optional, Protocol

from backend.gps.sample import GpsSample
from backend.tracks.model import Track
import logging

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class LapResult:
    lap_number: int                            # 1 = the first full lap
    lap_time: float                            # seconds
    sectors: tuple[Optional[float], ...]       # one per sector; None = a gate was missed
    valid: bool                                # every sector gate crossed, in order, and no doubt about the line
    best_lap_time: Optional[float]             # best lap of the session so far, this one included (None: no certain lap yet)
    started_t: float                           # sample time base (GpsSample.t)
    ended_t: float
    certain: bool = True                       # both line crossings beyond doubt: only such a lap can be the best


class TimingSink(Protocol):
    def reset(self, track: Optional[Track]) -> None: ...
    def lap_started(self, lap_number: int, t: float) -> None: ...
    def sector_completed(self, lap_number: int, sector: int, sector_time: float, t: float) -> None: ...
    def lap_completed(self, result: LapResult) -> None: ...
    def progress(self, lap_number: int, distance_m: float, fraction: float,
                 delta_s: Optional[float]) -> None: ...


class LapTimer(Protocol):
    @property
    def armed(self) -> bool: ...
    def arm(self, track: Track, sink: TimingSink) -> None: ...
    def disarm(self) -> None: ...
    def on_sample(self, sample: GpsSample) -> None: ...


class TimingSinks:
    """Several sinks behaving as one (the bus for the dash, the race mode's
    own counters…). A sink that raises is logged and skipped, so it can't
    stop the others from hearing about a lap."""

    def __init__(self, sinks: Iterable[TimingSink]):
        self._sinks = list(sinks)

    def _each(self, method: str, *args) -> None:
        for sink in self._sinks:
            try:
                getattr(sink, method)(*args)
            except Exception as e:
                log.warning(f"[timing] {type(sink).__name__}.{method} failed: {e}")

    def reset(self, track: Optional[Track]) -> None:
        self._each("reset", track)

    def lap_started(self, lap_number: int, t: float) -> None:
        self._each("lap_started", lap_number, t)

    def sector_completed(self, lap_number: int, sector: int, sector_time: float, t: float) -> None:
        self._each("sector_completed", lap_number, sector, sector_time, t)

    def lap_completed(self, result: LapResult) -> None:
        self._each("lap_completed", result)

    def progress(self, lap_number: int, distance_m: float, fraction: float,
                 delta_s: Optional[float]) -> None:
        self._each("progress", lap_number, distance_m, fraction, delta_s)
