"""
build_menu() — puts the app menu together (main menu, modes, tracks,
sessions, settings) from the services bootstrap.run() has already started: the bus,
the gauge dash and its alarms, the driver profiles, the channel registry.

Kept out of bootstrap.run() so the whole composition can be tested without a window
or hardware (tests/app/test_bootstrap.py), and so bootstrap.run() reads as a list of
what runs. Nothing here starts a mode or a session: the app starts on the
main menu with the lap timer disarmed (driver ruling 2026-10-07).

build_server_race() makes the one part of the menu that reaches outside the
car: the start of the race on Chronoracer. Building it asks nobody.
"""
import os
from dataclasses import dataclass
from typing import Mapping, Optional, Sequence

from backend.app.dashboard_ports import (DashboardDashPort, DashboardNightPort, DriverLayoutsPort,
                                        DriverProfilesPort, RegistryLimitsPort)
from backend.app.options import StateOptions
from backend.app.restart import AppRestarter
from backend.app.status import AppStatus
from backend.cars.contracts import CarDirectory, CarSelectionStore
from backend.menu.screens.factory import AppDeps, AppScreens
from backend.recording.export import CsvSessionExporter
from backend.sessions.manager import SessionManager
from backend.sessions.contracts import SessionRecorder
from backend.sessions.repository import SqliteSessionRepository
from backend.menu.navigator import Navigator
from backend.relay import server_race as relay_server_race
from backend.relay.server_race import ServerRace
from backend.timing.bus_sink import BusTimingSink
from backend.gps.feed import GpsFeed
from backend.timing.gate_timer import GateLapTimer
from backend.tracks.recorder import TrackRecorder
from backend.tracks.repository import SqliteTrackRepository

def build_server_race(cfg, driver_manager) -> Optional[ServerRace]:
    """Ustawienia › Serwer wyścigu as config.py describes it (backend/relay);
    None when the car has no way to log in to Relay. The driver id of a
    start is the profile active at that moment, not at app start."""
    return relay_server_race.from_config(cfg, active_profile=lambda: driver_manager.active_driver)


@dataclass
class Menu:
    navigator: Navigator
    screens: AppScreens
    gps: GpsFeed
    timer: GateLapTimer
    tracks: SqliteTrackRepository
    sessions: SessionManager
    recorder: TrackRecorder

    def stop(self) -> None:
        """App shutdown: leave every screen (a running mode ends its session),
        then stop listening to the GPS."""
        self.navigator.close()
        self.gps.stop()


def build_menu(*, bus, dash, alarms, driver_manager, registry, state_store,
                car_id: str, car_name: str, channel_sources: Mapping[str, str], root: str, cfg: dict,
                recorders: Sequence[SessionRecorder], catalog: CarDirectory,
                selection: CarSelectionStore, restarter: AppRestarter,
                car_pinned: bool = False, operator_messages=None, server_race=None) -> Menu:
    gps = GpsFeed(bus)
    gps.start()
    timer = GateLapTimer(min_lap_s=float(cfg.get("GPS_MIN_LAP_TIME", 10.0)),
                         gate_cooldown_s=float(cfg.get("GPS_CROSSING_COOLDOWN", 15.0)))
    tracks = SqliteTrackRepository(os.path.join(root, cfg.get("TRACK_PROFILES_DB", "tracks/track_profiles.db")))
    recorder = TrackRecorder()
    gps.add_listener(recorder.on_sample)          # records only between start() and stop()
    sessions = SessionManager(list(recorders))
    drive_db = os.path.join(root, cfg.get("DRIVE_DB_PATH", "obd_logs/drives.db"))
    session_repo = SqliteSessionRepository(drive_db)
    status = AppStatus(car_name, lambda: gps.last, state_store.get_sensor_timestamps, dict(channel_sources),
                       lambda: alarms.activeAlarms)
    deps = AppDeps(
        car_id=car_id, car_name=car_name, dash=DashboardDashPort(dash, alarms, operator_messages), status=status,
        sessions=sessions, tracks=tracks, timer=timer, gps=gps, timing_sink=BusTimingSink(bus),
        recorder=recorder, session_repo=session_repo, track_sessions=session_repo,
        session_exporter=CsvSessionExporter(drive_db, os.path.dirname(drive_db)),   # the files go next to the store
        cars=catalog, car_selection=selection, restarter=restarter, car_pinned=car_pinned,
        profiles=DriverProfilesPort(dash, driver_manager),
        layouts=DriverLayoutsPort(dash, driver_manager),
        limits=RegistryLimitsPort(registry),
        night=DashboardNightPort(dash),
        server_race=server_race,
        options=StateOptions(os.path.join(root, cfg.get("STATE_DIR", "state"),
                                          cfg.get("APP_OPTIONS_PATH", "app_options.json")), cfg, restarter),
        gate_length_m=float(cfg.get("TRACK_GATE_LENGTH_M", 30.0)),
    )
    screens = AppScreens(deps)
    return Menu(Navigator(screens.home()), screens, gps, timer, tracks, sessions, recorder)
