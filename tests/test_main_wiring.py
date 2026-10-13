"""
The app as main() composes it (backend/app/wiring.py build_shell), with the
real gauge dash, real SQLite stores in a temp dir and no window or hardware:
it starts on the main menu with nothing recording and the lap timer
disarmed; a drive opens a session and leaving it — or shutting the app down
— closes it; a race arms the timer with the chosen track.
"""
import pathlib

import pytest

import main
from backend.app.wiring import build_shell
from backend.cars.catalog import CarCatalog
from backend.cars.profile import load_profile
from backend.cars.selection import JsonCarSelection
from backend.channels.registry import ChannelRegistry
from backend.controls.controls import build_control_center
from backend.dash.chart_service import ChartDataService
from backend.dash.driver_manager import DriverManager
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.recording.drive_store import DriveStore, connect
from backend.tracks.model import Gate, Track

REPO = pathlib.Path(__file__).resolve().parents[1]


class NoMedia:
    def roots(self):
        return []


class NoRestart:
    def __init__(self):
        self.calls = 0

    def restart(self):
        self.calls += 1


@pytest.fixture
def app(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay = OverlayManager(bus, registry.thresholds())
    dm = DriverManager(bus)
    store = StateStore(bus)
    dashboard = main.Dashboard(bus, store, overlay, dm, ChartDataService(bus), registry=registry)
    controls = build_control_center(bus, overlay.push_flag)
    dashboard.set_controls(controls)
    drives = DriveStore(bus, str(tmp_repo / "obd_logs" / "drives.db"), car="corolla_hev", trigger_topic=None)
    (tmp_repo / "obd_logs").mkdir()
    con = connect(str(tmp_repo / "obd_logs" / "drives.db"))
    cfg = {"TRACK_PROFILES_DB": "tracks/track_profiles.db", "DRIVE_DB_PATH": "obd_logs/drives.db",
           "GPS_MIN_LAP_TIME": 10.0, "GPS_CROSSING_COOLDOWN": 15.0, "TRACK_GATE_LENGTH_M": 30.0}
    (tmp_repo / "tracks").mkdir()
    shell = build_shell(bus=bus, dashboard=dashboard, driver_manager=dm, registry=registry, controls=controls,
                        state_store=store, car_id="corolla_hev", car_name=car.name,
                        channel_sources={"rpm": "toyota_poll", "gps_sats": "racebox"},
                        root=str(tmp_repo), cfg=cfg, recorders=[drives], catalog=CarCatalog(str(REPO)),
                        selection=JsonCarSelection(str(tmp_repo / "car_selection.json")),
                        restarter=NoRestart(), media=NoMedia())
    yield shell, drives, con, dashboard
    shell.stop()
    con.close()


def _drives(con):
    return con.execute("SELECT kind, track_name, ended_at IS NOT NULL FROM drives ORDER BY id").fetchall()


def test_starts_on_the_main_menu_with_nothing_running(app):
    shell, drives, con, dashboard = app
    snap = shell.navigator.snapshot()
    assert snap["base"]["kind"] == "home" and snap["depth"] == 1
    assert not shell.timer.armed and shell.sessions.active is None
    drives.flush(con)
    assert _drives(con) == []


def test_a_drive_is_one_session(app):
    shell, drives, con, dashboard = app
    nav = shell.navigator
    nav.handle("OK")                                  # Jazda
    assert nav.snapshot()["base"]["kind"] == "mode" and dashboard.editable is False
    drives.flush(con)
    assert _drives(con) == [("drive", None, 0)]
    nav.handle("Cancel")
    nav.handle("Left")
    nav.handle("OK")                                  # Tak
    drives.flush(con)
    assert _drives(con) == [("drive", None, 1)]
    assert nav.snapshot()["base"]["kind"] == "home"


def test_shutdown_in_a_mode_closes_the_session(app):
    shell, drives, con, _ = app
    shell.navigator.handle("OK")
    shell.stop()
    drives.flush(con)
    assert _drives(con) == [("drive", None, 1)]


def test_a_race_arms_the_timer_with_the_track(app):
    shell, drives, con, _ = app
    shell.tracks.save(Track("poznan", "Tor Poznań", Gate((52.4170, 16.8105), (52.4172, 16.8109))))
    nav = shell.navigator
    nav.handle("Right")
    nav.handle("OK")                                  # Wyścig → pick
    nav.handle("OK")                                  # Tor Poznań
    assert shell.timer.armed
    drives.flush(con)
    assert _drives(con) == [("race", "Tor Poznań", 0)]
    nav.handle("Menu")
    nav.handle("Left")
    nav.handle("OK")
    assert not shell.timer.armed


def test_window_loads_the_way_main_loads_it(app, qapp):
    """frontend/DashWindow.qml with the import path and the four context
    properties main() gives it (review 2026-10-07: without the import path
    the window doesn't load at all) — no QML warning, menu on screen."""
    from PySide6.QtCore import QObject
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow  # noqa: F401
    from backend.app.timing_bridge import TimingBridge
    from backend.race.timers import RaceTimer, StintTimer
    from backend.shell.bridge import ShellBridge
    shell, drives, con, dashboard = app
    bus = dashboard._bus
    admin = main.AdminBackend(RaceTimer(bus), StintTimer(bus), bus,
                              fuel_provider=lambda: 0.0, lap_times_provider=lambda: [])
    bridge, timing = ShellBridge(shell.navigator, mirror=dashboard.report_ui), TimingBridge(bus)
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(REPO / "frontend"))
    warnings = []
    engine.warnings.connect(lambda errs: warnings.extend(e.toString() for e in errs))
    for name, obj in (("dashboard", dashboard), ("admin", admin), ("shell", bridge), ("timing", timing)):
        engine.rootContext().setContextProperty(name, obj)
    dashboard._appEngine = engine
    engine.load(str(REPO / "frontend" / "DashWindow.qml"))
    assert engine.rootObjects(), "frontend/DashWindow.qml did not load"
    window = engine.rootObjects()[0]
    dashboard._apply_profile()
    for _ in range(5):
        qapp.processEvents()
    assert warnings == []
    assert window.findChild(QObject, "loaderLeft") is not None        # _apply_profile's loaders are there
    bridge.input("OK")                                                 # Jazda
    for _ in range(5):
        qapp.processEvents()
    assert shell.navigator.snapshot()["base"]["kind"] == "mode" and warnings == []
    bridge.stop()
    timing.stop()


def test_fuel_lap_average_leaves_uncertain_laps_out(qapp):
    """The laps-to-flag estimate averages recent laps; a lap whose start/finish
    crossing was missed (two laps long, certain false) would skew it."""
    from backend.data_bus.telemetry_bus import TelemetryBus as Bus
    from backend.race.timers import RaceTimer, StintTimer
    bus = Bus()
    laps = [{"lap_num": 4, "lap_time": 121.0, "certain": False}, {"lap_num": 3, "lap_time": 61.0},
            {"lap_num": 2, "lap_time": 59.0, "certain": True}, {"lap_num": 1, "lap_time": 60.0}]
    admin = main.AdminBackend(RaceTimer(bus), StintTimer(bus), bus, fuel_provider=lambda: 0.0,
                              lap_times_provider=lambda: laps)
    assert admin._avg_lap_secs() == pytest.approx(60.0)
