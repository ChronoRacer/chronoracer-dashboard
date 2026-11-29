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


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture
def timed():
    """The two channels of `car`, with the clock in the test's hands."""
    bus, clock = TelemetryBus(), Clock()
    alarms = SensorAlarms(bus, {
        "coolant_temp": {"alarm": 113, "alarmDirection": "high", "displayName": "Coolant"},
        "oil_pressure": {"alarm": 0.8, "alarmDirection": "low", "displayName": "Oil prs"}}, clock=clock)
    return bus, alarms, clock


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
def test_ok_leaves_the_alarms_up_and_marks_them_acknowledged(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    assert [o["acknowledged"] for o in alarms.active()] == [False, False]
    alarms.acknowledge([COOLANT, OIL])
    assert set(_active(alarms)) == {COOLANT, OIL}                # no gap until the next reading
    assert [o["acknowledged"] for o in alarms.active()] == [True, True]
    bus.publish("sensor/coolant_temp", 115.0)                      # still bad: still acknowledged
    assert _active(alarms)[COOLANT]["acknowledged"] is True and _active(alarms)[COOLANT]["value"] == 115.0


def test_ok_covers_only_the_channels_it_names(car):
    """The screen names the alarms it had on its bar: one raised since it
    last looked has not been shown, and stays new."""
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    alarms.acknowledge([COOLANT])
    assert {k: o["acknowledged"] for k, o in _active(alarms).items()} == {COOLANT: True, OIL: False}
    alarms.acknowledge(["intake_temp"])                            # no alarm on it: nothing happens
    assert {k: o["acknowledged"] for k, o in _active(alarms).items()} == {COOLANT: True, OIL: False}


def test_an_alarm_that_comes_after_the_ok_is_a_new_one(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    alarms.acknowledge([COOLANT, OIL])
    bus.publish("sensor/oil_pressure", 0.5)
    assert {k: o["acknowledged"] for k, o in _active(alarms).items()} == {COOLANT: True, OIL: False}


def test_an_acknowledged_alarm_that_went_and_came_back_is_a_new_one(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    alarms.acknowledge([COOLANT, OIL])
    bus.publish("sensor/coolant_temp", 100.0)                      # recovered
    assert _active(alarms) == {}
    bus.publish("sensor/coolant_temp", 114.0)
    assert _active(alarms)[COOLANT]["acknowledged"] is False


def test_recall_makes_every_acknowledged_alarm_new_again(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    alarms.acknowledge([COOLANT, OIL])
    alarms.recall_all()
    assert [o["acknowledged"] for o in alarms.active()] == [False, False]


# ── an alarm back soon after its value came back ─────────────────────────────
def _held(alarms) -> dict:
    return {o["sensor_key"]: o["held"] for o in alarms.active()}


def test_an_alarm_back_within_a_minute_is_held_until_the_minute_is_over(timed):
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    assert _held(alarms) == {COOLANT: False}                       # the first time: it waits on the bar
    bus.publish("sensor/coolant_temp", 100.0)                      # the value comes back
    clock.t += 20.0
    bus.publish("sensor/coolant_temp", 114.0)
    assert _held(alarms) == {COOLANT: True} and _active(alarms)[COOLANT]["acknowledged"] is False
    clock.t += 39.0                                                # 59 s since the value came back
    assert _held(alarms) == {COOLANT: True}
    clock.t += 2.0
    assert _held(alarms) == {COOLANT: False}                       # by the clock alone, without a reading


def test_an_alarm_back_after_a_minute_is_not_held(timed):
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/coolant_temp", 100.0)
    clock.t += 61.0
    bus.publish("sensor/coolant_temp", 114.0)
    assert _held(alarms) == {COOLANT: False}


def test_every_time_the_value_comes_back_the_minute_starts_again(timed):
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/coolant_temp", 100.0)
    clock.t += 50.0
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/coolant_temp", 100.0)                      # back again, 50 s after the first time
    clock.t += 30.0
    bus.publish("sensor/coolant_temp", 114.0)
    assert _held(alarms) == {COOLANT: True}                        # 80 s after the first time, 30 s after the second


def test_recall_takes_the_hold_off_and_ok_ends_it(timed):
    bus, alarms, clock = timed
    for value in (114.0, 100.0, 114.0):
        bus.publish("sensor/coolant_temp", value)
    for value in (0.5, 1.5, 0.5):
        bus.publish("sensor/oil_pressure", value)
    assert _held(alarms) == {COOLANT: True, OIL: True}
    alarms.acknowledge([OIL])
    assert _held(alarms) == {COOLANT: True, OIL: False} and _active(alarms)[OIL]["acknowledged"] is True
    alarms.recall_all()
    assert _held(alarms) == {COOLANT: False, OIL: False}
    assert [o["acknowledged"] for o in alarms.active()] == [False, False]


def test_only_a_value_that_came_back_starts_the_minute(timed):
    """New limits or a channel gone silent end an alarm too, but the alarm
    after either is a new matter: it goes on the bar."""
    bus, alarms, clock = timed
    limits = {"coolant_temp": {"alarm": 113, "alarmDirection": "high"}, "oil_pressure": {"alarm": 0.8, "alarmDirection": "low"}}
    bus.publish("sensor/coolant_temp", 114.0)
    alarms.update_profiles({**limits, "coolant_temp": {"alarm": 120, "alarmDirection": "high"}})
    alarms.update_profiles(limits)
    bus.publish("sensor/coolant_temp", 114.0)
    assert _held(alarms) == {COOLANT: False}

    bus.publish("sensor/oil_pressure", 0.5)
    alarms.acknowledge([OIL])
    clock.t += 31.0                                                # oil pressure silent: its alarm ends
    bus.publish("sensor/coolant_temp", 114.0)
    assert set(_active(alarms)) == {COOLANT}
    bus.publish("sensor/oil_pressure", 0.5)
    assert _held(alarms)[OIL] is False


# ── a channel that stops reporting ───────────────────────────────────────────
def test_an_acknowledged_alarm_ends_when_its_channel_goes_silent(timed):
    """30 s without a reading and the gauge shows "—": nothing would ever
    clear the alarm, so it goes with the reading."""
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    alarms.acknowledge([COOLANT, OIL])
    clock.t += 29.0
    assert set(_active(alarms)) == {COOLANT}
    clock.t += 2.0
    assert _active(alarms) == {}


def test_a_reading_keeps_an_acknowledged_alarm_up(timed):
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    alarms.acknowledge([COOLANT, OIL])
    for _ in range(4):
        clock.t += 20.0
        bus.publish("sensor/coolant_temp", 114.0)
    assert _active(alarms)[COOLANT]["acknowledged"] is True


def test_a_reading_inside_the_hysteresis_band_keeps_it_up_too(timed):
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    alarms.acknowledge([COOLANT, OIL])
    for _ in range(4):
        clock.t += 20.0
        bus.publish("sensor/coolant_temp", 112.9)                  # under 113, not yet under the band
    assert _active(alarms)[COOLANT]["acknowledged"] is True and _active(alarms)[COOLANT]["value"] == 112.9


def test_an_alarm_the_driver_has_not_seen_stays_though_its_channel_is_silent(timed):
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    clock.t += 3600.0
    assert _active(alarms)[COOLANT]["acknowledged"] is False


def test_ok_ends_an_alarm_whose_channel_is_already_silent(timed):
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    clock.t += 40.0
    bus.publish("sensor/oil_pressure", 0.5)                        # this one still reports
    alarms.acknowledge([COOLANT, OIL])
    assert set(_active(alarms)) == {OIL}


def test_a_limit_moved_away_from_the_value_ends_the_alarm_at_once(car):
    """Without waiting for a reading: a tire sensor reports every few minutes."""
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    alarms.acknowledge([COOLANT, OIL])
    alarms.update_profiles({COOLANT: {"alarm": 115, "alarmDirection": "high"},      # 114 is inside 115's band:
                            OIL: {"alarm": 0.8, "alarmDirection": "low"}})            # a new limit gets no band
    assert set(_active(alarms)) == {OIL}
    bus.publish("sensor/coolant_temp", 114.0)
    assert set(_active(alarms)) == {OIL}


def test_a_limit_taken_off_ends_the_alarm_at_once(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    alarms.update_profiles({COOLANT: {"alarm": None, "warning": 105, "alarmDirection": "high"}})   # oil: no limits left
    assert _active(alarms) == {}
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/oil_pressure", 0.5)
    assert _active(alarms) == {}


def test_new_limits_keep_the_alarm_they_still_cover(timed):
    bus, alarms, clock = timed
    bus.publish("sensor/coolant_temp", 114.0)
    alarms.acknowledge([COOLANT])
    clock.t += 25.0
    alarms.update_profiles({COOLANT: {"alarm": 110, "alarmDirection": "high"}})
    alarm = _active(alarms)[COOLANT]
    assert alarm["acknowledged"] is True and alarm["threshold"] == 110.0 and alarm["value"] == 114.0
    clock.t += 10.0                                                # 35 s since the reading: new limits are not one
    assert _active(alarms) == {}


def test_other_channels_limits_leave_an_alarm_held_by_its_band(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 114.0)
    bus.publish("sensor/coolant_temp", 112.9)                      # held by the band of 113
    alarms.update_profiles({COOLANT: {"alarm": 113, "alarmDirection": "high"},
                            OIL: {"alarm": 1.0, "alarmDirection": "low"}})
    assert set(_active(alarms)) == {COOLANT}


def test_new_limits_raise_no_alarm_by_themselves(car):
    bus, alarms = car
    bus.publish("sensor/coolant_temp", 110.0)
    alarms.update_profiles({COOLANT: {"alarm": 105, "alarmDirection": "high"}})
    assert _active(alarms) == {}                                   # no last value is kept for a channel without an alarm
    bus.publish("sensor/coolant_temp", 110.0)
    assert set(_active(alarms)) == {COOLANT}


def test_new_limits_apply_from_the_next_reading(car):
    bus, alarms = car
    alarms.update_profiles({COOLANT: {"alarm": 120, "alarmDirection": "high"}})
    bus.publish("sensor/coolant_temp", 114.0)
    assert _active(alarms) == {}
    bus.publish("sensor/coolant_temp", 120.0)
    assert _active(alarms)[COOLANT]["threshold"] == 120.0
