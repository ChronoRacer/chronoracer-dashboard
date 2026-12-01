import pathlib
import pytest
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.dash.sensor_alarms import SensorAlarms
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.dash.viewmodels.alarms import AlarmsViewModel

REPO = pathlib.Path(__file__).resolve().parents[3]

class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


@pytest.fixture
def alarms(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    clock = Clock()
    sensor_alarms = SensorAlarms(bus, registry.thresholds(), clock=clock)
    vm = AlarmsViewModel(sensor_alarms)
    return bus, vm, sensor_alarms, clock, qapp

def test_ack_pending_with_an_alarm(alarms):
    bus, vm, _, _, _ = alarms
    assert not vm.ack_pending()
    bus.publish("sensor/coolant_temp", 118.0)        # Corolla alarm at 113 °C
    vm.tick()
    assert vm.ack_pending()
    assert vm.consume_button("OK") is True
    assert not vm.ack_pending()

def test_a_plain_button_is_not_consumed(alarms):
    _, vm, _, _, _ = alarms
    assert vm.consume_button("OK") is False and vm.consume_button("Left") is False


# ── what the screen is told ──────────────────────────────────────────────────
def test_the_screen_gets_the_alarm_with_its_value_and_limit(alarms):
    bus, vm, _, _, _ = alarms
    assert vm.activeAlarms == [] and not vm.hasAlarms
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    alarm = {"name": "Coolant", "sensor_key": "coolant_temp", "value": 118.0, "waiting": True}
    assert vm.activeAlarms == [alarm] and vm.waitingAlarms == [alarm] and vm.badgeAlarms == []
    assert vm.hasAlarms and vm.hasWaitingAlarms

def test_a_value_in_the_warning_zone_is_not_an_alarm(alarms):
    bus, vm, _, _, _ = alarms
    bus.publish("sensor/coolant_temp", 108.0)        # over the warning (105), under the alarm (113)
    vm.tick()
    assert vm.activeAlarms == [] and not vm.hasWaitingAlarms


# ── the driver's OK ──────────────────────────────────────────────────────────
def test_ok_hides_a_lasting_alarm_and_recall_shows_it_again(alarms):
    bus, vm, _, _, _ = alarms
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    assert not vm.can_recall()
    vm.consume_button("OK")
    vm.tick()                                        # before the car's next reading: no gap
    assert vm.hasAlarms and not vm.hasWaitingAlarms
    assert [w["name"] for w in vm.badgeAlarms] == ["Coolant"] and vm.waitingAlarms == []
    bus.publish("sensor/coolant_temp", 118.0)        # still too hot
    vm.tick()
    assert vm.hasAlarms and not vm.hasWaitingAlarms
    assert vm.can_recall()
    vm.recall()
    assert vm.hasWaitingAlarms and not vm.can_recall()

def test_a_new_alarm_is_on_the_bar_while_the_acknowledged_ones_stay(alarms):
    bus, vm, _, _, _ = alarms
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    vm.consume_button("OK")
    bus.publish("sensor/coolant_temp", 118.0)
    bus.publish("sensor/oil_temp", 131.0)            # Corolla alarm at 130 °C
    vm.tick()
    assert vm.hasWaitingAlarms
    assert [w["sensor_key"] for w in vm.waitingAlarms] == ["oil_temp"]
    assert [w["sensor_key"] for w in vm.badgeAlarms] == ["coolant_temp"]
    vm.consume_button("OK")                          # the new one joins them
    assert not vm.hasWaitingAlarms
    assert [w["sensor_key"] for w in vm.badgeAlarms] == ["coolant_temp", "oil_temp"]

def test_ok_covers_only_the_alarms_the_screen_had(alarms):
    bus, vm, _, _, _ = alarms
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    bus.publish("sensor/oil_temp", 131.0)            # raised after the last tick: not on the bar yet
    assert vm.consume_button("OK") is True
    assert [w["sensor_key"] for w in vm.badgeAlarms] == ["coolant_temp"]
    assert [w["sensor_key"] for w in vm.waitingAlarms] == ["oil_temp"] and vm.hasWaitingAlarms

def test_the_screen_is_told_only_when_something_changed(alarms):
    bus, vm, _, _, _ = alarms
    told = []
    vm.alarmsChanged.connect(lambda: told.append(1))
    vm.tick()
    assert told == []
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    vm.tick()
    assert told == [1]
    bus.publish("sensor/coolant_temp", 119.0)        # the value on the bar
    vm.tick()
    assert told == [1, 1]

def test_once_the_alarm_is_gone_the_ok_is_forgotten(alarms):
    bus, vm, _, clock, _ = alarms
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    vm.consume_button("OK")
    bus.publish("sensor/coolant_temp", 90.0)
    vm.tick()
    assert not vm.hasAlarms
    clock.t += 61.0
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()
    assert vm.hasWaitingAlarms


# ── an alarm back within a minute of its value coming back ───────────────────
def _back_within_a_minute(bus, vm, clock):
    for value in (118.0, 90.0):
        bus.publish("sensor/coolant_temp", value)
        vm.tick()
    clock.t += 10.0
    bus.publish("sensor/coolant_temp", 118.0)
    vm.tick()

def test_an_alarm_back_within_a_minute_is_a_badge_and_takes_no_key(alarms):
    bus, vm, _, clock, _ = alarms
    _back_within_a_minute(bus, vm, clock)
    assert vm.hasAlarms and not vm.hasWaitingAlarms and not vm.ack_pending()
    assert [w["name"] for w in vm.badgeAlarms] == ["Coolant"] and vm.waitingAlarms == []
    assert vm.consume_button("OK") is False and vm.consume_button("Cancel") is False   # the key is the screen's
    assert [w["name"] for w in vm.badgeAlarms] == ["Coolant"]

def test_the_bar_takes_it_once_the_minute_is_over(alarms):
    bus, vm, _, clock, _ = alarms
    _back_within_a_minute(bus, vm, clock)
    clock.t += 49.0                                  # 59 s since the value came back
    vm.tick()
    assert not vm.hasWaitingAlarms
    clock.t += 2.0
    vm.tick()                                        # no reading needed
    assert vm.hasWaitingAlarms and vm.badgeAlarms == []
    assert vm.consume_button("OK") is True

def test_recall_puts_a_held_alarm_on_the_bar(alarms):
    bus, vm, _, clock, _ = alarms
    _back_within_a_minute(bus, vm, clock)
    assert vm.can_recall()
    vm.recall()
    assert vm.hasWaitingAlarms and not vm.can_recall()

def test_ok_for_the_bar_leaves_a_held_alarm_held(alarms):
    bus, vm, _, clock, _ = alarms
    _back_within_a_minute(bus, vm, clock)
    bus.publish("sensor/oil_temp", 131.0)            # a new alarm: on the bar
    vm.tick()
    assert [w["sensor_key"] for w in vm.waitingAlarms] == ["oil_temp"]
    assert [w["sensor_key"] for w in vm.badgeAlarms] == ["coolant_temp"]
    assert vm.consume_button("OK") is True
    assert [w["sensor_key"] for w in vm.badgeAlarms] == ["coolant_temp", "oil_temp"] and not vm.hasWaitingAlarms
    clock.t += 60.0
    bus.publish("sensor/oil_temp", 131.0)            # still reporting
    vm.tick()
    assert [w["sensor_key"] for w in vm.waitingAlarms] == ["coolant_temp"]    # nobody acknowledged it
    assert [w["sensor_key"] for w in vm.badgeAlarms] == ["oil_temp"]

def test_ok_does_not_cover_a_channel_that_was_only_in_the_warning_zone(alarms):
    bus, vm, _, _, _ = alarms
    bus.publish("sensor/coolant_temp", 118.0)        # alarm
    bus.publish("sensor/oil_temp", 125.0)            # warning zone (120-130)
    vm.tick()
    vm.consume_button("OK")
    bus.publish("sensor/coolant_temp", 118.0)
    bus.publish("sensor/oil_temp", 131.0)            # now an alarm of its own
    vm.tick()
    assert vm.hasWaitingAlarms
