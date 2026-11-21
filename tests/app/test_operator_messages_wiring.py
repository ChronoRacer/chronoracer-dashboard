"""
The operator's messages wired into the dash as main() does it: the driver's
OK or Cancel in a drive first answers the car's own alarm, then hides the
operator's messages, and only with neither on screen means what it meant
before. Real view models, offscreen, no window.
"""
import pathlib

import pytest

from backend.app.bootstrap import button_takers, context_properties
from backend.app.dashboard_ports import DashboardDashPort
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.dash.driver_manager import DriverManager
from backend.dash.operator_messages import COMMAND_TOPIC, UNTIL_CLEARED, Show
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.viewmodels.alerts import AlertsViewModel
from backend.viewmodels.dash import DashViewModel
from backend.viewmodels.operator_messages import OperatorMessagesViewModel

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture
def app(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay = OverlayManager(bus, registry.thresholds())
    store = StateStore(bus)
    alerts = AlertsViewModel(bus, store, overlay, registry,
                             dashboard_level=lambda: dash.dashboardLevel,
                             active_profile=lambda: dash.activeProfileName)
    messages = OperatorMessagesViewModel(bus)
    messages.timer.stop()
    dash = DashViewModel(bus, store, overlay, DriverManager(bus), registry=registry,
                         consume_button=button_takers(alerts.consume_button, messages.consume_button),
                         recall_warning_pending=alerts.recall_warning_pending,
                         recall_warning=alerts.recall_warning)
    return {"bus": bus, "dash": dash, "alerts": alerts, "messages": messages}


def yellow_flag(app):
    app["bus"].publish(COMMAND_TOPIC, Show("yellow", "Wypadek", UNTIL_CLEARED))
    app["messages"].tick()


def test_a_message_over_the_gauges_waits_for_the_drivers_ok(app):
    port = DashboardDashPort(app["dash"], app["alerts"], app["messages"])
    assert port.ack_pending() is False
    yellow_flag(app)
    assert port.ack_pending() is True
    port.send("OK")
    assert app["messages"].hasFullscreen is False
    assert [m["type"] for m in app["messages"].strip] == ["yellow"]
    assert port.ack_pending() is False


def test_the_cars_own_alarm_takes_the_press_before_the_operators_message(app):
    port = DashboardDashPort(app["dash"], app["alerts"], app["messages"])
    yellow_flag(app)
    app["bus"].publish("sensor/coolant_temp", 118.0)         # Corolla alarm at 113 °C
    app["alerts"].tick()
    port.send("Cancel")
    assert app["alerts"].isWarningActive is False
    assert app["messages"].hasFullscreen is True             # still there: the press went to the alarm
    port.send("Cancel")
    assert app["messages"].hasFullscreen is False


def test_the_port_without_operator_messages_is_as_before(app):
    port = DashboardDashPort(app["dash"], app["alerts"])
    yellow_flag(app)
    assert port.ack_pending() is False


def test_button_takers_stop_at_the_first_that_takes_the_press():
    asked = []

    def taker(name, takes):
        return lambda button: asked.append((name, button)) or takes

    assert button_takers(taker("a", False), taker("b", True), taker("c", True))("OK") is True
    assert asked == [("a", "OK"), ("b", "OK")]
    assert button_takers(taker("a", False))("Left") is False


def test_qml_gets_the_view_model_as_operator_messages(app):
    names = context_properties(dash=app["dash"], alerts=app["alerts"], gps=None, menu=None, timing=None,
                               operator_messages=app["messages"])
    assert names["operatorMessages"] is app["messages"]
    assert "operatorMessages" not in context_properties(dash=app["dash"], alerts=app["alerts"], gps=None,
                                                        menu=None, timing=None)
