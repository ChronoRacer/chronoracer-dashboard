"""The alarms SensorAlarms raises from the readings on the bus: when one
appears, how long it holds and when it goes."""
import pytest

from backend.dash.sensor_alarms import SensorAlarms
from backend.data_bus.telemetry_bus import TelemetryBus

COOLANT = "coolant_temp"      # alarms when the value is too high
OIL = "oil_pressure"          # alarms when the value is too low


def _alarms_for(**profiles):
    bus = TelemetryBus()
    return bus, SensorAlarms(bus, profiles)


@pytest.fixture
def car():
    """Two channels with an alarm threshold and no warning threshold."""
    return _alarms_for(
        coolant_temp={"alarm": 113, "alarmDirection": "high", "displayName": "Coolant"},
        oil_pressure={"alarm": 0.8, "alarmDirection": "low", "displayName": "Oil prs"})


def _active(alarms) -> dict:
    return {o["sensor_key"]: o for o in alarms.active()}


# ── when an alarm appears ────────────────────────────────────────────────────
def test_a_reading_at_the_threshold_raises_the_alarm(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 112.99)
    assert _active(alarms) == {}
    bus.publish("sensor/coolant_temp", 113.0)
    alarm = _active(alarms)[COOLANT]
    assert (alarm["display_name"], alarm["value"], alarm["threshold"]) == ("Coolant", 113.0, 113.0)


def test_a_low_channel_alarms_when_the_value_falls_to_its_threshold(car):
    bus, alarms = car
    bus.publish("sensor/oil_pressure", 5.0)
    bus.publish("sensor/oil_pressure", 0.81)
    assert _active(alarms) == {}
    bus.publish("sensor/oil_pressure", 0.8)
    alarm = _active(alarms)[OIL]
    assert (alarm["value"], alarm["threshold"]) == (0.8, 0.8)


def test_direction_defaults_to_high_and_the_name_to_the_key():
    bus, alarms = _alarms_for(coolant_temp={"alarm": 113})
    bus.publish("sensor/coolant_temp", 20.0)
    assert _active(alarms) == {}
    bus.publish("sensor/coolant_temp", 114.0)
    assert _active(alarms)[COOLANT]["display_name"] == COOLANT


def test_each_channel_has_its_own_alarm(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    assert [o["sensor_key"] for o in alarms.active()] == [COOLANT, OIL]
    bus.publish("sensor/coolant_temp", 90.0)
    assert set(_active(alarms)) == {OIL}


# ── what never raises one ────────────────────────────────────────────────────
@pytest.mark.parametrize("reading", [None, "abc", {"value": 118}])
def test_a_reading_that_is_not_a_number_is_ignored(car, reading):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", reading)
    assert _active(alarms) == {}


def test_a_channel_without_limits_never_active(car):
    bus, alarms = car
    bus.publish("sensor/rpm", 99999)
    assert _active(alarms) == {}


@pytest.mark.parametrize("direction, reading", [("high", 1e9), ("low", -1e9)])
@pytest.mark.parametrize("threshold", [None, "brak"])
def test_a_threshold_that_is_not_a_number_never_trips(direction, reading, threshold):
    bus, alarms = _alarms_for(coolant_temp={"alarm": threshold, "alarmDirection": direction})
    bus.publish("sensor/coolant_temp", reading)
    assert _active(alarms) == {}


# ── while it lasts ───────────────────────────────────────────────────────────
def test_a_climbing_value_updates_the_one_alarm(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    raised = _active(alarms)[COOLANT]["created_ts"]
    bus.publish("sensor/coolant_temp", 118.456)
    now = alarms.active()
    assert len(now) == 1 and now[0]["created_ts"] == raised       # the same alarm, not a new one
    assert (now[0]["value"], now[0]["threshold"]) == (118.46, 113.0)


def test_the_list_handed_out_is_a_copy(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    alarms.active()[0]["value"] = -1
    assert _active(alarms)[COOLANT]["value"] == 114.0


# ── when it goes ─────────────────────────────────────────────────────────────
def test_a_high_alarm_holds_until_the_value_is_two_percent_under_the_threshold(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/coolant_temp", 110.8)        # under 113, inside the band (down to 110.74)
    assert _active(alarms)[COOLANT]["value"] == 110.8
    bus.publish("sensor/coolant_temp", 110.7)
    assert _active(alarms) == {}


def test_a_low_alarm_holds_until_the_value_has_recovered_past_the_threshold(car):
    bus, alarms = car
    bus.publish("sensor/oil_pressure", 0.7)
    bus.publish("sensor/oil_pressure", 0.89)         # the band is at least 0.1, not 2 % of 0.8
    assert _active(alarms)[OIL]["value"] == 0.89
    bus.publish("sensor/oil_pressure", 0.91)
    assert _active(alarms) == {}


def test_the_band_follows_the_size_of_a_negative_threshold():
    bus, alarms = _alarms_for(ambient_temp={"alarm": -20, "alarmDirection": "low"})
    bus.publish("sensor/ambient_temp", -21.0)
    bus.publish("sensor/ambient_temp", -19.7)        # 2 % of 20 is 0.4: holds up to -19.6
    assert set(_active(alarms)) == {"ambient_temp"}
    bus.publish("sensor/ambient_temp", -19.5)
    assert _active(alarms) == {}


def test_a_warning_threshold_changes_nothing_about_the_alarm():
    """The warning zone raises no alarms, and the alarm holds inside its band
    whether or not the channel has a warning threshold."""
    bus, alarms = _alarms_for(coolant_temp={"warning": 105, "alarm": 113, "alarmDirection": "high"})
    bus.publish("sensor/coolant_temp", 108.0)
    assert _active(alarms) == {}
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/coolant_temp", 112.9)
    assert _active(alarms)[COOLANT]["threshold"] == 113.0
    bus.publish("sensor/coolant_temp", 110.7)        # out of the band, still over the warning
    assert _active(alarms) == {}


# ── the driver's OK, new limits ──────────────────────────────────────────────
def test_ok_takes_the_alarms_down_and_a_still_bad_reading_raises_them_again(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    alarms.acknowledge_all()
    assert _active(alarms) == {}
    bus.publish("sensor/coolant_temp", 114.0)
    assert set(_active(alarms)) == {COOLANT}


def test_new_limits_apply_from_the_next_reading(car):
    bus, alarms = car
    alarms.update_profiles({COOLANT: {"alarm": 120, "alarmDirection": "high"}})
    bus.publish("sensor/coolant_temp", 114.0)
    assert _active(alarms) == {}
    bus.publish("sensor/coolant_temp", 120.0)
    assert _active(alarms)[COOLANT]["threshold"] == 120.0
