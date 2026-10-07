"""
AppScreens — builds every screen of the app with exactly the dependencies
it needs. It is the shell's composition root: main() fills AppDeps once,
and screens ask the factory for the next screen instead of knowing every
service themselves.
"""
import time
from dataclasses import dataclass, field
from typing import Callable

from backend.app.ports import DashPort, StatusProvider
from backend.modes.base import Sessions
from backend.modes.drive import DriveMode
from backend.modes.race import RaceMode, SampleFeed
from backend.screens.home import HomeScreen
from backend.screens.modes import ModeScreen, RaceTrackPickScreen, TrackCatalog
from backend.shell.screen import Screen
from backend.timing.base import LapTimer, TimingSink
from backend.tracks.model import Track


@dataclass
class AppDeps:
    car_id: str
    car_name: str
    dash: DashPort
    status: StatusProvider
    sessions: Sessions
    tracks: TrackCatalog
    timer: LapTimer
    gps: SampleFeed
    timing_sink: TimingSink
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
