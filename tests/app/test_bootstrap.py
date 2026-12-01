"""
The app as bootstrap.run() composes it (backend/app/wiring.py build_menu), with the
real gauge dash, real SQLite stores in a temp dir and no window or hardware:
it starts on the main menu with nothing recording and the lap timer
disarmed; a drive opens a session and leaving it — or shutting the app down
— closes it; a race arms the timer with the chosen track.
"""
import os
import pathlib
import types

import pytest

from backend.app.bootstrap import context_properties, make_drive_store
from backend.app.wiring import build_menu
from backend.cars.catalog import CarCatalog
from backend.cars.profile import load_profile
from backend.cars.selection import JsonCarSelection
from backend.channels.registry import ChannelRegistry
from backend.dash.driver_manager import DriverManager
from backend.dash.sensor_alarms import SensorAlarms
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.recording.drive_store import DriveStore, connect
from backend.sessions.manager import SessionManager
from backend.sessions.model import SessionInfo
from backend.sessions.repository import SqliteSessionRepository
from backend.tracks.model import Gate, Track
from backend.dash.viewmodels.alarms import AlarmsViewModel
from backend.dash.viewmodels.dash import DashViewModel
from backend.dash.viewmodels.gps import GpsViewModel

REPO = pathlib.Path(__file__).resolve().parents[2]


class NoRestart:
    def __init__(self):
        self.calls = 0

    def restart(self):
        self.calls += 1


def _build(tmp_repo, **more):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    sensor_alarms = SensorAlarms(bus, registry.thresholds())
    dm = DriverManager()
    store = StateStore(bus)
    alarms = AlarmsViewModel(sensor_alarms)
    dash = DashViewModel(bus, store, sensor_alarms, dm, registry=registry,
                         consume_button=alarms.consume_button,
                         can_recall_alarms=alarms.can_recall,
                         recall_alarms=alarms.recall)
    drives = DriveStore(bus, str(tmp_repo / "obd_logs" / "drives.db"), car="corolla_hev", trigger_topic=None)
    (tmp_repo / "obd_logs").mkdir()
    con = connect(str(tmp_repo / "obd_logs" / "drives.db"))
    cfg = {"TRACK_PROFILES_DB": "tracks/track_profiles.db", "DRIVE_DB_PATH": "obd_logs/drives.db",
           "GPS_MIN_LAP_TIME": 10.0, "GPS_CROSSING_COOLDOWN": 15.0, "TRACK_GATE_LENGTH_M": 30.0}
    (tmp_repo / "tracks").mkdir()
    menu = build_menu(bus=bus, dash=dash, alarms=alarms, driver_manager=dm, registry=registry,
                        state_store=store, car_id="corolla_hev", car_name=car.name,
                        channel_sources={"rpm": "toyota_poll", "gps_sats": "racebox"},
                        root=str(tmp_repo), cfg=cfg, recorders=[drives], catalog=CarCatalog(str(REPO)),
                        selection=JsonCarSelection(str(tmp_repo / "car_selection.json")),
                        restarter=NoRestart(), **more)
    return menu, drives, con, dash, alarms


@pytest.fixture
def app(qapp, tmp_repo):
    built = _build(tmp_repo)
    yield built
    built[0].stop()
    built[2].close()


def _drives(con):
    return con.execute("SELECT kind, track_name, ended_at IS NOT NULL FROM drives ORDER BY id").fetchall()


def test_starts_on_the_main_menu_with_nothing_running(app):
    menu, drives, con, dash, _ = app
    snap = menu.navigator.snapshot()
    assert snap["base"]["kind"] == "home" and len(menu.navigator.screens) == 1
    assert not menu.timer.armed and menu.sessions.active is None
    drives.flush(con)
    assert _drives(con) == []


def test_a_drive_is_one_session(app):
    menu, drives, con, dash, _ = app
    nav = menu.navigator
    nav.handle("OK")                                  # Jazda
    assert nav.snapshot()["base"]["kind"] == "mode" and dash.editable is False
    drives.flush(con)
    assert _drives(con) == [("drive", None, 0)]
    nav.handle("Cancel")
    nav.handle("Left")
    nav.handle("OK")                                  # Tak
    drives.flush(con)
    assert _drives(con) == [("drive", None, 1)]
    assert nav.snapshot()["base"]["kind"] == "home"


def test_shutdown_in_a_mode_closes_the_session(app):
    menu, drives, con, _, _ = app
    menu.navigator.handle("OK")
    menu.stop()
    drives.flush(con)
    assert _drives(con) == [("drive", None, 1)]


def test_a_race_arms_the_timer_with_the_track(app):
    menu, drives, con, _, _ = app
    menu.tracks.save(Track("poznan", "Tor Poznań", Gate((52.4170, 16.8105), (52.4172, 16.8109))))
    nav = menu.navigator
    nav.handle("Right")
    nav.handle("OK")                                  # Wyścig → pick
    nav.handle("OK")                                  # Tor Poznań
    assert menu.timer.armed
    drives.flush(con)
    assert _drives(con) == [("race", "Tor Poznań", 0)]
    nav.handle("Menu")
    nav.handle("Left")
    nav.handle("OK")
    assert not menu.timer.armed


@pytest.mark.parametrize("recording, samples", [(False, 0), (True, 1)])
def test_a_session_is_saved_whether_or_not_values_are_recorded(tmp_repo, recording, samples):
    """The store bootstrap.run() always starts: a drive the driver ends is on
    the Sessions screen with the defaults too; DRIVE_STORE_ENABLED only adds
    the values."""
    cfg = types.SimpleNamespace(DRIVE_DB_PATH="obd_logs/drives.db", DRIVE_STORE_ENABLED=recording)
    bus = TelemetryBus()
    store = make_drive_store(bus, cfg, str(tmp_repo), "corolla_hev", [])
    store.start()
    sessions = SessionManager([store])
    sessions.begin(SessionInfo("drive", "corolla_hev"))
    bus.publish("sensor/rpm", 900.0)
    sessions.end()
    store.stop()
    path = str(tmp_repo / "obd_logs" / "drives.db")
    summary, = SqliteSessionRepository(path).list()
    assert summary.kind == "drive" and summary.ended_at is not None
    con = connect(path)
    assert con.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == samples
    con.close()


def test_root_is_the_app_directory():
    from backend.app.bootstrap import ROOT
    assert os.path.isfile(os.path.join(ROOT, "main.py")) and os.path.isdir(os.path.join(ROOT, "frontend"))


def test_window_loads_the_way_main_loads_it(app, qapp, tmp_repo):
    """frontend/DashWindow.qml with the import path and the context
    properties bootstrap.run() gives it (review 2026-10-07: without the import path
    the window doesn't load at all) — no QML warning, menu on screen."""
    from PySide6.QtCore import QObject
    from PySide6.QtQml import QQmlApplicationEngine, QQmlExpression
    from PySide6.QtQuick import QQuickWindow  # noqa: F401
    from backend.dash.viewmodels.timing import TimingViewModel
    from backend.menu.viewmodel import MenuViewModel
    menu, drives, con, dash, alarms = app
    bus = dash._bus
    gps = GpsViewModel(bus)
    menu_vm, timing = MenuViewModel(menu.navigator), TimingViewModel(bus)
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(REPO / "frontend"))
    warnings = []
    engine.warnings.connect(lambda errs: warnings.extend(e.toString() for e in errs))
    for name, obj in context_properties(dash=dash, alarms=alarms, gps=gps, menu=menu_vm, timing=timing).items():
        engine.rootContext().setContextProperty(name, obj)
    engine.load(str(REPO / "frontend" / "DashWindow.qml"))
    assert engine.rootObjects(), "frontend/DashWindow.qml did not load"
    window = engine.rootObjects()[0]
    for _ in range(5):
        qapp.processEvents()
    assert warnings == []
    # Repeater delegates hang off the Row as items, not as QObject children.
    slot0 = window.findChild(QObject, "slotRow").childItems()[0]
    loader = slot0.findChild(QObject, "slotLoader0")
    assert loader is not None and loader.property("item") is not None   # GaugeSlot 0 loaded its module
    # Inside a loaded module, `dash` is the context property, not an id
    # of the window that would shadow it (silently: no QML warning).
    module = loader.property("item")
    level, undefined = QQmlExpression(engine.contextForObject(module), module, "dash.dashboardLevel").evaluate()
    assert not undefined and level == dash.dashboardLevel
    menu_vm.input("OK")                                                 # Jazda
    for _ in range(5):
        qapp.processEvents()
    assert menu.navigator.snapshot()["base"]["kind"] == "mode" and warnings == []
    # Night mode dims the whole screen (menu and dash alike), under the splash.
    dim = window.findChild(QObject, "nightDim")
    assert dim is not None and dim.property("opacity") == 0
    dash.set_night(True)
    import time as _t
    t0 = _t.monotonic()
    while _t.monotonic() - t0 < 0.5:                                   # the dim fades in over 300 ms
        qapp.processEvents()
    assert dim.property("opacity") > 0 and warnings == []
    dash.set_night(False)
    # The picture is the car's panel: at the panel's size it is drawn as it
    # is, in a bigger window (a laptop's screen) scaled evenly and centred.
    stage = window.findChild(QObject, "stage")
    assert (stage.property("width"), stage.property("height"), stage.property("scale")) == (1280, 400, 1)
    window.resize(1920, 1080)
    for _ in range(5):
        qapp.processEvents()
    assert (stage.property("width"), stage.property("height"), stage.property("scale")) == (1280, 400, 1.5)
    assert (stage.property("x"), stage.property("y")) == (320, 340)      # centred: scaled about its middle
    assert dim.parentItem() == stage and warnings == []
    menu_vm.stop()
    timing.stop()


def _gauges_on_screen(app, qapp):
    """The whole window with the real view models, in Jazda: (engine, window,
    the menu's view model, the timing one, pump). The caller stops both."""
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow  # noqa: F401
    from backend.dash.viewmodels.timing import TimingViewModel
    from backend.menu.viewmodel import MenuViewModel
    menu, drives, con, dash, alarms = app
    bus = dash._bus
    menu_vm, timing = MenuViewModel(menu.navigator), TimingViewModel(bus)
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(REPO / "frontend"))
    for name, obj in context_properties(dash=dash, alarms=alarms, gps=GpsViewModel(bus), menu=menu_vm, timing=timing).items():
        engine.rootContext().setContextProperty(name, obj)
    engine.load(str(REPO / "frontend" / "DashWindow.qml"))
    window = engine.rootObjects()[0]

    def pump():
        alarms.refresh()
        for _ in range(5):
            qapp.processEvents()

    menu_vm.input("OK")                                                 # Jazda
    pump()
    assert menu.navigator.snapshot()["base"]["kind"] == "mode"
    return engine, window, menu_vm, timing, pump


def test_the_alarm_bar_is_never_empty_while_an_alarm_is_active(app, qapp, tmp_repo):
    """Two alarms, the bar showing the second; the second clears. The bar must
    go on with the one that is left, not stand empty with only its dot."""
    from PySide6.QtCore import QObject
    from PySide6.QtQml import QQmlExpression
    engine, window, menu_vm, timing, pump = _gauges_on_screen(app, qapp)
    dash, alarms = app[3], app[4]
    bus = dash._bus
    bar = window.findChild(QObject, "notificationBar")

    def shown():
        pump()
        return QQmlExpression(engine.contextForObject(bar), bar, "w ? w.name : \"\"").evaluate()[0]

    bus.publish("sensor/coolant_temp", 120.0)                          # alarm at 113
    bus.publish("sensor/oil_temp", 140.0)                              # alarm at 130
    assert shown() == "Coolant" and len(alarms.activeAlarms) == 2
    bar.setProperty("alarmIndex", 1)                                   # the bar's own 2.5 s step
    assert shown() == "Oil"
    bus.publish("sensor/oil_temp", 100.0)                              # the second alarm clears
    assert shown() == "Coolant" and len(alarms.activeAlarms) == 1
    menu_vm.stop()
    timing.stop()


# The texts of the badges, as drawn: every child of the strip that holds a text.
_BADGES = ('(function () { var out = []; for (var i = 0; i < children.length; i++) { var c = children[i];'
           ' if (c.children.length > 0 && c.children[0].text !== undefined) out.push(c.children[0].text) }'
           ' return out.join(", ") })()')


def test_an_alarm_is_on_the_bar_until_ok_and_on_the_badges_at_the_bottom_after_it(app, qapp, tmp_repo):
    """Each alarm is in one place: the bar names a new one; the driver's OK
    moves it to the badges at the bottom, where it stays while it lasts, also
    when a later alarm comes up on the bar; ↓ brings the badges back to the
    bar. An alarm back within a minute is a badge at once and takes no key."""
    from PySide6.QtCore import QObject
    from PySide6.QtQml import QQmlExpression
    engine, window, menu_vm, timing, pump = _gauges_on_screen(app, qapp)
    menu, dash, alarms = app[0], app[3], app[4]
    bus = dash._bus
    bar, badges = window.findChild(QObject, "notificationBar"), window.findChild(QObject, "alarmBadgeStrip")

    def js(obj, expression):
        return QQmlExpression(engine.contextForObject(obj), obj, expression).evaluate()[0]

    def on_screen():
        """(the alarm on the bar, the badges)."""
        pump()
        return js(bar, 'w ? w.name : ""'), js(badges, _BADGES) if badges.property("visible") else ""

    assert on_screen() == ("", "")                                     # no alarm: nothing
    bus.publish("sensor/coolant_temp", 120.0)                          # alarm at 113
    assert on_screen() == ("Coolant", "")
    menu_vm.input("OK")                                                 # the driver's OK
    assert on_screen() == ("", "⚠ Coolant")                            # at once, before the car's next reading
    bus.publish("sensor/oil_temp", 140.0)                              # a later alarm (at 130)
    assert on_screen() == ("Oil", "⚠ Coolant")                         # the badge of the first one stays
    menu_vm.input("OK")
    assert on_screen() == ("", "⚠ Coolant, ⚠ Oil")                     # the second one joined it
    menu_vm.input("Down")                                               # the driver recalls them
    assert on_screen() == ("Coolant", "") and len(alarms.waitingAlarms) == 2
    menu_vm.input("OK")

    bus.publish("sensor/oil_temp", 100.0)                              # oil comes back...
    assert on_screen() == ("", "⚠ Coolant")
    bus.publish("sensor/oil_temp", 140.0)                              # ...and is over its limit again within the minute
    assert on_screen() == ("", "⚠ Coolant, ⚠ Oil")                     # a badge: the bar does not slide in again
    menu_vm.input("Down")                                               # ↓ shows the badges on the bar, the held one too
    assert on_screen()[1] == "" and len(alarms.waitingAlarms) == 2
    menu_vm.input("OK")
    for value in (100.0, 140.0):                                       # held once more
        bus.publish("sensor/oil_temp", value)
        pump()
    assert on_screen() == ("", "⚠ Coolant, ⚠ Oil")
    menu_vm.input("Cancel")                                             # nothing waits on the bar: ESC is the drive's
    pump()
    assert menu.navigator.snapshot()["overlay"]["kind"] == "confirm"   # "Zakończyć jazdę?", at the first press
    menu_vm.stop()
    timing.stop()


def test_dash_writes_ui_settings_to_the_given_path(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    sensor_alarms = SensorAlarms(bus, registry.thresholds())
    p = tmp_repo / "state" / "ui_settings.json"
    p.parent.mkdir()
    dash = DashViewModel(bus, StateStore(bus), sensor_alarms, DriverManager(path=str(tmp_repo / "state" / "driver_profiles.json")),
                         registry=registry, ui_settings_path=str(p))
    dash.set_night(True)
    assert p.is_file() and not (tmp_repo / "ui_settings.json").exists()
    assert (tmp_repo / "state" / "driver_profiles.json").is_file()


def _settings_line(nav, label):
    for _ in range(5):
        nav.handle("Right")
    nav.handle("OK")                                  # Ustawienia
    [item] = [i for i in nav.snapshot()["base"]["items"] if i["label"] == label]
    return item


def test_the_server_race_given_to_the_menu_is_the_one_ustawienia_opens(qapp, tmp_repo):
    from backend.app.ports import ServerRaceState

    class Race:
        def state(self): return ServerRaceState(known=True, race_id="r1124-1405", phase="applied", ready=True)
        def refresh(self): pass
        def plan(self): return ("r1124-1406", "szymon")
        def start(self, race_id, driver_id): pass

    menu, _, con, _, _ = _build(tmp_repo, server_race=Race())
    try:
        assert _settings_line(menu.navigator, "Serwer wyścigu") == {
            "label": "Serwer wyścigu", "detail": "r1124-1405 · gotowy, auto może wysyłać dane", "enabled": True}
    finally:
        menu.stop()
        con.close()


def test_a_menu_built_without_it_has_the_line_greyed_out(app):
    menu = app[0]
    assert _settings_line(menu.navigator, "Serwer wyścigu")["enabled"] is False
