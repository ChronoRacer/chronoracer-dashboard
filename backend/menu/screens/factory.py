"""
AppScreens — builds every screen of the app with exactly the dependencies
it needs. It is the menu's composition root: bootstrap.run() fills AppDeps once,
and screens ask the factory for the next screen instead of knowing every
service themselves.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Callable, Optional

from backend.app.ports import (DashPort, LayoutsPort, LimitsPort, NightPort, OptionsPort, ProfilesPort, ServerRacePort,
                               StatusProvider)
from backend.modes.base import Sessions
from backend.modes.drive import DriveMode
from backend.modes.race import RaceMode, SampleFeed
from backend.menu.screens.app_options import options_entry
from backend.menu.screens.cars import CarListScreen
from backend.menu.screens.home import HomeScreen
from backend.menu.screens.modes import ModeScreen, RaceTrackPickScreen
from backend.menu.screens.server_race import server_race_entry
from backend.menu.screens.sessions import SessionDetailScreen, SessionListScreen, SessionScreen
from backend.menu.screens.settings import (LayoutEditorScreen, SettingsScreen, layouts_entry, limits_entry,
                                      night_entry, profiles_entry)
from backend.menu.screens.track_record import Finish, GateEditorScreen, TrackRecordScreen
from backend.menu.screens.tracks import TrackDetailScreen, TrackListScreen
from backend.menu.screen import Nav, Screen
from backend.menu.widgets import TextEntryScreen
from backend.timing.base import LapTimer, TimingSink
from backend.tracks.contracts import TraceRecorder, TrackRepository
from backend.tracks.model import MAX_NAME_LEN, RecordedTrace, Track, TrackError, slugify
from backend.tracks.recorder import build_track

if TYPE_CHECKING:
    from backend.app.restart import AppRestarter
    from backend.cars.contracts import CarDirectory, CarSelectionStore
    from backend.sessions.contracts import SessionExporter, SessionRepository, TrackSessions
    from backend.sessions.model import SessionSummary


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
    recorder: Optional[TraceRecorder] = None           # fed by the GPS feed; records only when started
    session_repo: Optional[SessionRepository] = None
    session_exporter: Optional[SessionExporter] = None  # None: Sesje offers no CSV files
    track_sessions: Optional[TrackSessions] = None     # None: no track has sessions
    cars: Optional[CarDirectory] = None
    car_selection: Optional[CarSelectionStore] = None
    car_pinned: bool = False                           # CAR_PROFILE in the environment decides the car
    restarter: Optional[AppRestarter] = None
    profiles: Optional[ProfilesPort] = None
    layouts: Optional[LayoutsPort] = None
    limits: Optional[LimitsPort] = None
    night: Optional[NightPort] = None
    server_race: Optional[ServerRacePort] = None       # None: no way to log in to Relay (backend/relay)
    options: Optional[OptionsPort] = None              # None: Opcje aplikacji greyed out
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
        return ModeScreen(DriveMode(d.sessions, d.car_id, d.clock), d.dash)

    def race_pick(self) -> Screen:
        return RaceTrackPickScreen(self.d.tracks, self.race, self.d.car_name)

    def race(self, track: Track) -> Screen:
        d = self.d
        mode = RaceMode(d.sessions, d.car_id, track, d.timer, d.gps, d.timing_sink, d.clock)
        return ModeScreen(mode, d.dash)

    # ── tracks ───────────────────────────────────────────────────────────────
    def tracks(self) -> Screen:
        return TrackListScreen(self.d.tracks, self.track_record, self.track_detail, self.d.track_sessions)

    def track_detail(self, track_id: str) -> Screen:
        return TrackDetailScreen(self.d.tracks, track_id, self.track_regate, self.d.track_sessions)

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
                    reserved = self.d.track_sessions.track_ids() if self.d.track_sessions is not None else ()
                    repo.save(build_track(trace, start_s, offsets, gate, name,
                                          repo.unique_id(slugify(name), reserved)))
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

    # ── configuration ────────────────────────────────────────────────────────
    def cars(self) -> Screen:
        d = self.d
        limits = d.limits
        count = (lambda: len(limits.channels())) if limits is not None else None
        return CarListScreen(d.cars, d.car_id, d.status, d.car_selection, d.restarter, count, pinned=d.car_pinned)

    def sessions(self) -> Screen:
        return SessionListScreen(self.d.session_repo, self.d.cars, self._session, self.d.session_exporter)

    def _session(self, session: SessionSummary) -> Screen:
        return SessionScreen(session, self.d.session_repo, self._session_laps, self.d.session_exporter)

    def _session_laps(self, session: SessionSummary) -> Screen:
        return SessionDetailScreen(self.d.session_repo, session)

    def settings(self) -> Screen:
        d = self.d
        return SettingsScreen([profiles_entry(d.profiles), layouts_entry(d.layouts, self._layout_editor),
                               limits_entry(d.limits), night_entry(d.night), server_race_entry(d.server_race),
                               options_entry(d.options)])

    def _layout_editor(self, index: int, name: str) -> Screen:
        return LayoutEditorScreen(self.d.dash, index, name)
