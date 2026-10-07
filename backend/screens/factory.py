"""
AppScreens — builds every screen of the app with exactly the dependencies
it needs. It is the shell's composition root: main() fills AppDeps once,
and screens ask the factory for the next screen instead of knowing every
service themselves.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Callable, Optional, Sequence

from backend.app.ports import (DashPort, LayoutsPort, LimitsPort, MessagesPort, ProfilesPort,
                               StatusProvider)
from backend.modes.base import Sessions
from backend.modes.drive import DriveMode
from backend.modes.race import RaceMode, SampleFeed
from backend.screens.cars import CarListScreen
from backend.screens.home import HomeScreen
from backend.screens.modes import ModeScreen, RaceTrackPickScreen
from backend.screens.sessions import SessionDetailScreen, SessionListScreen
from backend.screens.settings import (ChannelLimitsScreen, LayoutEditorScreen, LayoutsScreen, MessagesScreen,
                                      ProfilesScreen, SettingsScreen)
from backend.screens.track_record import Finish, GateEditorScreen, TrackRecordScreen
from backend.screens.tracks import TrackDetailScreen, TrackImportScreen, TrackListScreen
from backend.shell.screen import Nav, Screen
from backend.shell.widgets import TextEntryScreen
from backend.timing.base import LapTimer, TimingSink
from backend.tracks.model import MAX_NAME_LEN, Track, TrackError, slugify
from backend.tracks.recorder import RecordedTrace, TrackRecorder, build_track
from backend.tracks.repository import TrackRepository
from backend.tracks.sources import TrackSource

if TYPE_CHECKING:
    from backend.app.restart import AppRestarter
    from backend.cars.catalog import CarCatalog
    from backend.cars.selection import CarSelectionStore
    from backend.sessions.model import SessionSummary
    from backend.sessions.repository import SessionRepository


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

    # ── tracks ───────────────────────────────────────────────────────────────
    def tracks(self) -> Screen:
        d = self.d
        return TrackListScreen(d.tracks, d.track_sources, self.track_record, self.track_import,
                               self.track_detail)

    def track_detail(self, track_id: str) -> Screen:
        return TrackDetailScreen(self.d.tracks, track_id, self.track_regate)

    def track_import(self, source: TrackSource) -> Screen:
        return TrackImportScreen(source, self.d.tracks)

    def track_record(self) -> Screen:
        return TrackRecordScreen(self.d.recorder, self.d.status, self.new_track_editor)

    def new_track_editor(self, trace: RecordedTrace) -> Screen:
        return GateEditorScreen(trace, self._finish_new(trace), self.d.gate_length_m)

    def track_regate(self, track: Track) -> Screen:
        trace = RecordedTrace(track.centerline, tuple(float(i) for i in range(len(track.centerline))))
        return GateEditorScreen(trace, self._finish_regate(track, trace), self.d.gate_length_m,
                                title=f"Linie · {track.name}", discard="Porzucić zmiany linii?")

    def _finish_new(self, trace: RecordedTrace) -> Finish:
        """Lines placed on a fresh recording: check them, ask for the name,
        save, back to the track list."""
        repo, gate = self.d.tracks, self.d.gate_length_m

        def finish(nav: Nav, start_s: float, offsets: list) -> Optional[str]:
            try:
                build_track(trace, start_s, offsets, gate, "Tor", "tor")
            except TrackError as e:
                return str(e)

            def apply(name: str) -> Optional[str]:
                if repo.unique_name(name) != name:
                    return "Tor o tej nazwie już istnieje"
                try:
                    repo.save(build_track(trace, start_s, offsets, gate, name, repo.unique_id(slugify(name))))
                except TrackError as e:
                    return str(e)
                return None

            def after(name: str) -> None:
                nav.pop()                                  # the editor; the track list comes back
                nav.toast(f"Zapisano tor: {name}", "ok")

            default = time.strftime("Tor %d.%m", time.localtime(self.d.clock()))
            nav.push(TextEntryScreen("Nazwa toru", "Nazwa nowego toru", apply, initial=default,
                                     max_length=MAX_NAME_LEN, after=after))
            return None
        return finish

    def _finish_regate(self, track: Track, trace: RecordedTrace) -> Finish:
        """Lines placed again on a saved track: same id, name and origin."""
        repo, gate = self.d.tracks, self.d.gate_length_m

        def finish(nav: Nav, start_s: float, offsets: list) -> Optional[str]:
            try:
                new = build_track(trace, start_s, offsets, gate, track.name, track.id,
                                  width_m=track.width_m, created_at=track.created_at)
            except TrackError as e:
                return str(e)
            repo.save(replace(new, source=track.source, notes=track.notes))
            nav.pop()
            nav.toast("Zapisano linie toru", "ok")
            return None
        return finish

    # ── configuration (Task 17) ──────────────────────────────────────────────
    def cars(self) -> Screen:
        d = self.d
        limits = d.limits
        count = (lambda: len(limits.channels())) if limits is not None else None
        return CarListScreen(d.cars, d.car_id, d.status, d.car_selection, d.restarter, count)

    def sessions(self) -> Screen:
        return SessionListScreen(self.d.session_repo, self.d.cars, self._session_laps)

    def _session_laps(self, session: SessionSummary) -> Screen:
        return SessionDetailScreen(self.d.session_repo, session)

    def settings(self) -> Screen:
        d = self.d
        return SettingsScreen(d.profiles, d.layouts, d.limits, d.messages, self._setting)

    def _setting(self, entry: str) -> Screen:
        """The screen an Ustawienia entry opens (only entries whose port exists can be opened)."""
        d = self.d
        return {"profiles": lambda: ProfilesScreen(d.profiles),
                "layouts": lambda: LayoutsScreen(d.layouts, self._layout_editor),
                "limits": lambda: ChannelLimitsScreen(d.limits),
                "messages": lambda: MessagesScreen(d.messages)}[entry]()

    def _layout_editor(self, index: int, name: str) -> Screen:
        return LayoutEditorScreen(self.d.dash, index, name)
