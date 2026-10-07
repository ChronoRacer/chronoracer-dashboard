"""
RaceMode — "Wyścig" on one track: the session records the race, the lap
timer is armed with the track and hears every GPS sample until the mode
ends. Lap 1 starts at the first crossing of the start/finish gate.
"""
import threading
import time
from typing import Callable, Optional, Protocol

from backend.modes.base import Mode, Sessions
from backend.sessions.model import SessionInfo
from backend.timing.base import LapResult, LapTimer, TimingSink, TimingSinks
from backend.timing.sample import GpsSample
from backend.tracks.model import Track


class SampleFeed(Protocol):
    """Where GPS samples come from (backend/timing/feed.py GpsFeed)."""

    def add_listener(self, fn: Callable[[GpsSample], None]) -> None: ...
    def remove_listener(self, fn: Callable[[GpsSample], None]) -> None: ...


class _LapCount:
    """The race's own tally for its summary (a TimingSink next to the bus one)."""

    def __init__(self):
        self._lock = threading.Lock()
        self.laps = 0
        self.best: Optional[float] = None

    def reset(self, track) -> None: ...
    def lap_started(self, lap_number, t) -> None: ...
    def sector_completed(self, lap_number, sector, sector_time, t) -> None: ...
    def progress(self, lap_number, distance_m, fraction, delta_s) -> None: ...

    def lap_completed(self, result: LapResult) -> None:
        with self._lock:
            self.laps += 1
            if self.best is None or result.lap_time < self.best:
                self.best = result.lap_time


class RaceMode(Mode):
    kind = "race"

    def __init__(self, sessions: Sessions, car_id: str, track: Track, timer: LapTimer,
                 feed: SampleFeed, sink: TimingSink, clock: Callable[[], float] = time.time):
        super().__init__(sessions, car_id, clock)
        self.track = track
        self._timer = timer
        self._feed = feed
        self._sink = sink
        self._count = _LapCount()
        self._listener = timer.on_sample          # the same bound method for add and remove

    @property
    def title(self) -> str:
        return f"Wyścig · {self.track.name}"

    def session_info(self) -> SessionInfo:
        return SessionInfo("race", self.car_id, self.track.id, self.track.name)

    def _start(self) -> None:
        self._timer.arm(self.track, TimingSinks([self._sink, self._count]))
        self._feed.add_listener(self._listener)

    def _stop(self) -> None:
        self._feed.remove_listener(self._listener)
        self._timer.disarm()

    def _laps(self) -> tuple[int, Optional[float]]:
        return self._count.laps, self._count.best
