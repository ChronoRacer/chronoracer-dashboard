"""
build_shell() — puts the app shell together (main menu, modes, tracks,
sessions, settings) from the services main() has already started: the bus,
the gauge dash, the driver profiles, the channel registry, the controls.

Kept out of main() so the whole composition can be tested without a window
or hardware (tests/test_main_wiring.py), and so main() reads as a list of
what runs. Nothing here starts a mode or a session: the app starts on the
main menu with the lap timer disarmed (driver ruling 2026-10-07).
"""
import os
from dataclasses import dataclass
from typing import Iterable, Optional, Sequence

from backend.app.dashboard_ports import (DashboardDashPort, DashboardMessagesPort, DriverLayoutsPort,
                                        DriverProfilesPort, RegistryLimitsPort)
from backend.app.restart import AppRestarter
from backend.app.status import AppStatus
from backend.cars.catalog import CarCatalog
from backend.cars.selection import CarSelectionStore
from backend.screens.factory import AppDeps, AppScreens
from backend.sessions.manager import SessionManager
from backend.sessions.contracts import SessionRecorder
from backend.sessions.repository import SqliteSessionRepository
from backend.shell.navigator import Navigator
from backend.timing.bus_sink import BusTimingSink
from backend.gps.feed import GpsFeed
from backend.timing.gate_timer import GateLapTimer
from backend.tracks.recorder import TrackRecorder
from backend.tracks.repository import SqliteTrackRepository
from backend.tracks.contracts import MediaMounts
from backend.tracks.sources import RemovableMedia, UsbTrackSource

# Channels from these sources say nothing about whether the car itself talks.
NOT_CAR_SOURCES = ("racebox", "sim")


@dataclass
class Shell:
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


def car_channels(owner: dict) -> list[str]:
    """Channels that come from the car itself (not the GPS or the simulator)."""
    return sorted(k for k, source in owner.items() if source not in NOT_CAR_SOURCES)


def build_shell(*, bus, dashboard, driver_manager, registry, controls, state_store,
                car_id: str, car_name: str, car_keys: Iterable[str], root: str, cfg: dict,
                recorders: Sequence[SessionRecorder], catalog: CarCatalog,
                selection: CarSelectionStore, restarter: AppRestarter,
                media: Optional[MediaMounts] = None) -> Shell:
    gps = GpsFeed(bus)
    gps.start()
    timer = GateLapTimer(min_lap_s=float(cfg.get("GPS_MIN_LAP_TIME", 10.0)),
                         gate_cooldown_s=float(cfg.get("GPS_CROSSING_COOLDOWN", 15.0)))
    tracks = SqliteTrackRepository(os.path.join(root, cfg.get("TRACK_PROFILES_DB", "tracks/track_profiles.db")))
    recorder = TrackRecorder()
    gps.add_listener(recorder.on_sample)          # records only between start() and stop()
    sessions = SessionManager(list(recorders))
    session_repo = SqliteSessionRepository(os.path.join(root, cfg.get("DRIVE_DB_PATH", "obd_logs/drives.db")))
    status = AppStatus(car_name, lambda: gps.last, state_store.get_sensor_timestamps, list(car_keys),
                       lambda: dashboard.activeWarnings)
    deps = AppDeps(
        car_id=car_id, car_name=car_name, dash=DashboardDashPort(dashboard), status=status,
        sessions=sessions, tracks=tracks, timer=timer, gps=gps, timing_sink=BusTimingSink(bus),
        track_sources=[UsbTrackSource(media or RemovableMedia())], recorder=recorder, session_repo=session_repo,
        cars=catalog, car_selection=selection, restarter=restarter,
        profiles=DriverProfilesPort(dashboard, driver_manager),
        layouts=DriverLayoutsPort(dashboard, driver_manager),
        limits=RegistryLimitsPort(registry, controls),
        messages=DashboardMessagesPort(dashboard),
        gate_length_m=float(cfg.get("TRACK_GATE_LENGTH_M", 30.0)),
    )
    screens = AppScreens(deps)
    return Shell(Navigator(screens.home()), screens, gps, timer, tracks, sessions, recorder)
