"""
AppScreens — builds every screen of the app with exactly the dependencies
it needs. It is the shell's composition root: main() fills AppDeps once,
and screens ask the factory for the next screen instead of knowing every
service themselves.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, Optional, Sequence

from backend.app.ports import (DashPort, LayoutsPort, LimitsPort, MessagesPort, ProfilesPort,
                               StatusProvider)
from backend.modes.base import Sessions
from backend.modes.drive import DriveMode
from backend.modes.race import RaceMode, SampleFeed
from backend.screens.home import HomeScreen
from backend.screens.modes import ModeScreen, RaceTrackPickScreen
from backend.shell.screen import Screen
from backend.timing.base import LapTimer, TimingSink
from backend.tracks.model import Track

if TYPE_CHECKING:
    from backend.app.restart import AppRestarter
    from backend.cars.catalog import CarCatalog
    from backend.cars.selection import CarSelectionStore
    from backend.sessions.repository import SessionRepository
    from backend.tracks.recorder import TrackRecorder
    from backend.tracks.repository import TrackRepository
    from backend.tracks.sources import TrackSource


@dataclass
class AppDeps:
    car_id: str
    car_name: str
    dash: DashPort
    status: StatusProvider
    sessions: Sessions
    tracks: TrackRepository
    timer: LapTimer
    gps: SampleFeed
    timing_sink: TimingSink
    track_sources: Sequence[TrackSource] = ()          # the pendrive today, the pit wall later
    recorder: Optional[TrackRecorder] = None           # fed by the GPS feed; records only when started
    session_repo: Optional[SessionRepository] = None
    cars: Optional[CarCatalog] = None
    car_selection: Optional[CarSelectionStore] = None
    restarter: Optional[AppRestarter] = None
    profiles: Optional[ProfilesPort] = None
    layouts: Optional[LayoutsPort] = None
    limits: Optional[LimitsPort] = None
    messages: Optional[MessagesPort] = None
    gate_length_m: float = 30.0                        # gates of a recorded track (config TRACK_GATE_LENGTH_M)
    clock: Callable[[], float] = field(default=time.time)


class AppScreens:
    def __init__(self, deps: AppDeps):
        self.d = deps

    def home(self) -> Screen:
        return HomeScreen(self.tile, self.d.status)

    def tile(self, tile_id: str) -> Screen:
        """The screen a main-menu tile opens."""
        return {"drive": self.drive, "race": self.race_pick, "tracks": self.tracks,
                "car": self.cars, "sessions": self.sessions, "settings": self.settings}[tile_id]()

    # ── modes ────────────────────────────────────────────────────────────────
    def drive(self) -> Screen:
        d = self.d
        return ModeScreen(DriveMode(d.sessions, d.car_id, d.clock), d.dash, d.car_name)

    def race_pick(self) -> Screen:
        return RaceTrackPickScreen(self.d.tracks, self.race, self.d.car_name)

    def race(self, track: Track) -> Screen:
        d = self.d
        mode = RaceMode(d.sessions, d.car_id, track, d.timer, d.gps, d.timing_sink, d.clock)
        return ModeScreen(mode, d.dash, d.car_name)

    # ── configuration (Task 16, Task 17) ─────────────────────────────────────
    def tracks(self) -> Screen:
        raise NotImplementedError("Tory")

    def cars(self) -> Screen:
        raise NotImplementedError("Samochód")

    def sessions(self) -> Screen:
        raise NotImplementedError("Sesje")

    def settings(self) -> Screen:
        raise NotImplementedError("Ustawienia")
