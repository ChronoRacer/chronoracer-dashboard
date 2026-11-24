"""
The operator's flags and messages in the real window (frontend/DashWindow.qml),
offscreen: in a drive the newest message covers the gauges and the others sit
in the strip above them; the driver's OK moves everything to the strip and
the gauges come back under it. In the main menu nothing is shown.
"""
import pathlib

import pytest
from PySide6.QtCore import QObject
from PySide6.QtQml import QQmlApplicationEngine

from backend.app.bootstrap import button_takers, context_properties
from backend.app.timing_bridge import TimingBridge
from backend.app.wiring import build_menu
from backend.cars.catalog import CarCatalog
from backend.cars.profile import load_profile
from backend.cars.selection import JsonCarSelection
from backend.channels.registry import ChannelRegistry
from backend.dash.driver_manager import DriverManager
from backend.dash.operator_messages import COMMAND_TOPIC, UNTIL_CLEARED, Show
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.menu.bridge import MenuBridge
from backend.viewmodels.alerts import AlertsViewModel
from backend.viewmodels.dash import DashViewModel
from backend.viewmodels.gps import GpsViewModel
from backend.viewmodels.operator_messages import OperatorMessagesViewModel

REPO = pathlib.Path(__file__).resolve().parents[2]
STRIP_HEIGHT = 44


class NoMedia:
    def roots(self):
        return []


class NoRestart:
    def restart(self):
        pass


@pytest.fixture
def win(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay, store, dm = OverlayManager(bus, registry.thresholds()), StateStore(bus), DriverManager(bus)
    alerts = AlertsViewModel(bus, store, overlay, registry,
                             dashboard_level=lambda: dash.dashboardLevel,
                             active_profile=lambda: dash.activeProfileName)
    messages = OperatorMessagesViewModel(bus)
    messages.timer.stop()
    dash = DashViewModel(bus, store, overlay, dm, registry=registry,
                         consume_button=button_takers(alerts.consume_button, messages.consume_button),
                         recall_warning_pending=alerts.recall_warning_pending,
                         recall_warning=alerts.recall_warning)
    (tmp_repo / "obd_logs").mkdir()
    (tmp_repo / "tracks").mkdir()
    cfg = {"TRACK_PROFILES_DB": "tracks/track_profiles.db", "DRIVE_DB_PATH": "obd_logs/drives.db",
           "GPS_MIN_LAP_TIME": 10.0, "GPS_CROSSING_COOLDOWN": 15.0, "TRACK_GATE_LENGTH_M": 30.0}
    menu = build_menu(bus=bus, dash=dash, alerts=alerts, driver_manager=dm, registry=registry,
                      state_store=store, car_id="corolla_hev", car_name=car.name,
                      channel_sources={"rpm": "toyota_poll"}, root=str(tmp_repo), cfg=cfg, recorders=[],
                      catalog=CarCatalog(str(REPO)), selection=JsonCarSelection(str(tmp_repo / "car_selection.json")),
                      restarter=NoRestart(), media=NoMedia(), operator_messages=messages)
    bridge = MenuBridge(menu.navigator)
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(REPO / "frontend"))
    warnings = []
    engine.warnings.connect(lambda errs: warnings.extend(e.toString() for e in errs))
    for name, obj in context_properties(dash=dash, alerts=alerts, gps=GpsViewModel(bus), menu=bridge,
                                        timing=TimingBridge(bus), operator_messages=messages).items():
        engine.rootContext().setContextProperty(name, obj)
    engine.load(str(REPO / "frontend" / "DashWindow.qml"))
    assert engine.rootObjects(), "frontend/DashWindow.qml did not load"
    window = engine.rootObjects()[0]

    class Win:
        def settle(self):
            for _ in range(5):
                qapp.processEvents()

        def send(self, *commands):
            for command in commands:
                bus.publish(COMMAND_TOPIC, command)
            messages.tick()
            self.settle()

        def press(self, action):
            bridge.input(action)
            self.settle()

        def item(self, name):
            found = window.findChild(QObject, name)
            assert found is not None, name
            return found

    w = Win()
    w.warnings, w.messages, w.menu = warnings, messages, menu
    w.settle()
    yield w
    menu.stop()
    del engine


YELLOW = Show("yellow", "Wypadek w zakręcie 3", UNTIL_CLEARED)
PACE = Show("pace", "Oszczędzaj paliwo", UNTIL_CLEARED)
BOX = Show("box", "BOX BOX", 60)


def test_in_a_drive_the_newest_message_covers_the_gauges(win):
    win.press("OK")                                        # main menu → Jazda
    assert win.item("operatorMessage").property("visible") is False
    win.send(YELLOW)
    field = win.item("operatorMessage")
    assert field.property("visible") is True
    assert win.item("operatorMessageText").property("text") == "Wypadek w zakręcie 3"
    assert win.item("operatorStrip").property("visible") is False
    assert win.item("dashView").property("y") == 0
    assert win.warnings == []


def test_older_messages_sit_in_the_strip_and_the_gauges_move_down(win):
    win.press("OK")
    win.send(YELLOW, PACE, BOX)
    strip = win.item("operatorStrip")
    assert strip.property("visible") is True and strip.property("count") == 2
    assert win.item("dashView").property("y") == STRIP_HEIGHT
    assert win.item("operatorMessageText").property("text") == "BOX BOX"
    assert win.item("operatorMessageLabel").property("text") == "BOX"
    assert win.warnings == []


def test_ok_moves_everything_to_the_strip_and_the_gauges_return(win):
    win.press("OK")
    win.send(YELLOW, BOX)
    win.press("OK")                                        # the driver hides
    assert win.item("operatorMessage").property("visible") is False
    assert win.item("operatorStrip").property("count") == 2
    assert win.menu.navigator.snapshot()["base"]["kind"] == "mode"     # still driving: no "end?" dialog
    assert win.menu.navigator.snapshot()["overlay"] is None
    assert win.warnings == []


def test_in_the_main_menu_nothing_is_shown(win):
    win.send(YELLOW, PACE)
    assert win.messages.hasFullscreen is True
    assert win.item("operatorMessage").property("visible") is False
    assert win.item("operatorStrip").property("visible") is False
    assert win.warnings == []
