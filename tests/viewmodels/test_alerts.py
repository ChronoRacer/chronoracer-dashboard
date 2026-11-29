import pathlib
import pytest
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.dash.sensor_alarms import SensorAlarms
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.viewmodels.alerts import AlertsViewModel

REPO = pathlib.Path(__file__).resolve().parents[2]

@pytest.fixture
def alerts(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay = SensorAlarms(bus, registry.thresholds())
    vm = AlertsViewModel(overlay)
    return bus, vm, overlay, None, qapp

def test_ack_pending_with_an_alarm(alerts):
    bus, vm, _, _, _ = alerts
    assert not vm.ack_pending()
    bus.publish("sensor/coolant_temp", 118.0)        # Corolla alarm at 113 °C
    vm.tick()
    assert vm.ack_pending()
    assert vm.consume_button("OK") is True
    assert not vm.ack_pending()

def test_a_plain_button_is_not_consumed(alerts):
    _, vm, _, _, _ = alerts
    assert vm.consume_button("OK") is False and vm.consume_button("Left") is False


# ── what the screen is told ──────────────────────────────────────────────────
def test_the_screen_gets_the_alarm_with_its_value_and_limit(alerts):
    bus, vm, _, _, _ = alerts
    assert vm.activeWarnings == [] and not vm.hasAlarms
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    alarm = {"name": "Coolant", "sensor_key": "coolant_temp", "value": 118.0, "acknowledged": False}
    assert vm.activeWarnings == [alarm] and vm.pendingWarnings == [alarm] and vm.acknowledgedWarnings == []
    assert vm.hasAlarms and vm.isWarningActive

def test_a_value_in_the_warning_zone_is_not_an_alarm(alerts):
    bus, vm, _, _, _ = alerts
    bus.publish("sensor/coolant_temp", 108.0)        # over the warning (105), under the alarm (113)
    vm.tick()
    assert vm.activeWarnings == [] and not vm.isWarningActive


# ── the driver's OK ──────────────────────────────────────────────────────────
def test_ok_hides_a_lasting_alarm_and_recall_shows_it_again(alerts):
    bus, vm, _, _, _ = alerts
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    assert not vm.recall_warning_pending()
    vm.consume_button("OK")
    vm.tick()                                        # before the car's next reading: no gap
    assert vm.hasAlarms and not vm.isWarningActive
    assert [w["name"] for w in vm.acknowledgedWarnings] == ["Coolant"] and vm.pendingWarnings == []
    bus.publish("sensor/coolant_temp", 118.0)        # still too hot
    vm.tick()
    assert vm.hasAlarms and not vm.isWarningActive
    assert vm.recall_warning_pending()
    vm.recall_warning()
    assert vm.isWarningActive and not vm.recall_warning_pending()

def test_a_new_alarm_is_on_the_bar_while_the_acknowledged_ones_stay(alerts):
    bus, vm, _, _, _ = alerts
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    vm.consume_button("OK")
    bus.publish("sensor/coolant_temp", 118.0)
    bus.publish("sensor/oil_temp", 131.0)            # Corolla alarm at 130 °C
    vm.tick()
    assert vm.isWarningActive
    assert [w["sensor_key"] for w in vm.pendingWarnings] == ["oil_temp"]
    assert [w["sensor_key"] for w in vm.acknowledgedWarnings] == ["coolant_temp"]
    vm.consume_button("OK")                          # the new one joins them
    assert not vm.isWarningActive
    assert [w["sensor_key"] for w in vm.acknowledgedWarnings] == ["coolant_temp", "oil_temp"]

def test_ok_covers_only_the_alarms_the_screen_had(alerts):
    bus, vm, _, _, _ = alerts
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    bus.publish("sensor/oil_temp", 131.0)            # raised after the last tick: not on the bar yet
    assert vm.consume_button("OK") is True
    assert [w["sensor_key"] for w in vm.acknowledgedWarnings] == ["coolant_temp"]
    assert [w["sensor_key"] for w in vm.pendingWarnings] == ["oil_temp"] and vm.isWarningActive

def test_the_screen_is_told_only_when_something_changed(alerts):
    bus, vm, _, _, _ = alerts
    told = []
    vm.warningStatusChanged.connect(lambda: told.append(1))
    vm.tick()
    assert told == []
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    vm.tick()
    assert told == [1]
    bus.publish("sensor/coolant_temp", 119.0)        # the value on the bar
    vm.tick()
    assert told == [1, 1]

def test_once_the_alarm_is_gone_the_ok_is_forgotten(alerts):
    bus, vm, _, _, _ = alerts
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    vm.consume_button("OK")
    bus.publish("sensor/coolant_temp", 90.0)
    vm.tick()
    assert not vm.hasAlarms
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    assert vm.isWarningActive

def test_ok_does_not_cover_a_channel_that_was_only_in_the_warning_zone(alerts):
    bus, vm, _, _, _ = alerts
    bus.publish("sensor/coolant_temp", 118.0)        # alarm
    bus.publish("sensor/oil_temp", 125.0)            # warning zone (120-130)
    vm.tick()
    vm.consume_button("OK")
    bus.publish("sensor/coolant_temp", 118.0)
    bus.publish("sensor/oil_temp", 131.0)            # now an alarm of its own
    vm.tick()
    assert vm.isWarningActive
