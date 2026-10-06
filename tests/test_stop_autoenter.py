from backend.race.stopdetect import StopDetector, fresh_speed


def test_enters_after_5s_below_threshold_with_stint_started():
    d = StopDetector()
    now = 100.0
    # 80 -> 0 km/h, then held below enter_below for 5 s while stint_started.
    assert d.update(80.0, True, now) is None
    now += 1.0
    assert d.update(0.0, True, now) is None      # just went below, timer starts here
    for _ in range(4):
        now += 1.0
        result = d.update(0.0, True, now)
        if now - 101.0 < 5.0:
            assert result is None
    now = 101.0 + 5.0
    assert d.update(0.0, True, now) == "enter"
    assert d.stopped_since == 101.0


def test_never_enters_without_stint_started():
    d = StopDetector()
    now = 100.0
    assert d.update(80.0, False, now) is None
    for _ in range(20):
        now += 1.0
        assert d.update(0.0, False, now) is None
    assert d.stopped_since is None


def test_exits_after_3s_above_threshold_from_stopped_state():
    d = StopDetector()
    now = 100.0
    d.update(0.0, True, now)
    now += 5.0
    assert d.update(0.0, True, now) == "enter"
    # 0 -> 25 km/h, held above exit_above for 3 s.
    now += 1.0
    assert d.update(25.0, True, now) is None     # just crossed, timer starts here
    above_start = now
    now += 2.9
    assert d.update(25.0, True, now) is None     # not quite 3 s yet
    now = above_start + 3.0
    assert d.update(25.0, True, now) == "exit"
    assert d.stopped_since is None


def test_brief_dip_below_enter_threshold_does_not_trigger_early_hysteresis():
    """A speed blip that dips below enter_below and climbs back out resets the
    below-timer — 5 s of continuous standstill is required, not 5 s total."""
    d = StopDetector()
    now = 100.0
    d.update(50.0, True, now)
    now += 1.0
    d.update(0.0, True, now)          # dips below at t=101
    now += 3.0
    d.update(0.0, True, now)          # still below at t=104 (3 s so far)
    now += 0.5
    assert d.update(10.0, True, now) is None   # blips back above enter_below — resets
    now += 1.0
    d.update(0.0, True, now)          # below again at t=105.5 — timer restarts here
    now += 4.9
    assert d.update(0.0, True, now) is None    # only 4.9 s since the restart
    now += 0.2
    assert d.update(0.0, True, now) == "enter"  # now >= 5 s since restart


def test_brief_spike_above_exit_threshold_does_not_trigger_early_exit():
    d = StopDetector()
    now = 100.0
    d.update(0.0, True, now)
    now += 5.0
    assert d.update(0.0, True, now) == "enter"
    now += 1.0
    d.update(25.0, True, now)         # above at t=106
    now += 2.0
    assert d.update(0.0, True, now) is None    # drops back below exit_above — resets
    now += 1.0
    d.update(25.0, True, now)         # above again at t=109 — timer restarts here
    now += 2.9
    assert d.update(25.0, True, now) is None
    now += 0.2
    assert d.update(25.0, True, now) == "exit"


def test_missing_speed_reading_is_a_no_op():
    """No OBD speed reading yet (sensor stale/absent) must not be treated as a
    standstill nor disturb any in-progress timer."""
    d = StopDetector()
    now = 100.0
    d.update(0.0, True, now)
    now += 2.0
    assert d.update(None, True, now) is None
    now += 3.0
    # the earlier below-timer (started at t=100) should still be intact —
    # total elapsed from t=100 to t=105 is 5 s.
    assert d.update(0.0, True, now) == "enter"


def test_stopped_since_none_before_any_stop():
    d = StopDetector()
    assert d.stopped_since is None


def test_fresh_speed_returns_value_when_within_stale_window():
    values = {"obd_vehicle_speed": 0.0}
    stamps = {"obd_vehicle_speed": 100.0}
    assert fresh_speed(values, stamps, now=110.0, stale_after=30.0) == 0.0


def test_fresh_speed_returns_none_when_stale():
    """A frozen reading from before an OBD hiccup must not read as a real
    standstill — the whole point of this fix (a stuck non-zero speed would
    otherwise block auto-enter forever; a stuck zero would fake one)."""
    values = {"obd_vehicle_speed": 0.0}
    stamps = {"obd_vehicle_speed": 100.0}
    assert fresh_speed(values, stamps, now=131.0, stale_after=30.0) is None


def test_fresh_speed_returns_none_when_key_absent():
    assert fresh_speed({}, {}, now=100.0, stale_after=30.0) is None


def test_fresh_speed_boundary_is_still_fresh():
    values = {"obd_vehicle_speed": 5.0}
    stamps = {"obd_vehicle_speed": 100.0}
    assert fresh_speed(values, stamps, now=130.0, stale_after=30.0) == 5.0


def test_stale_speed_does_not_fake_or_block_a_stop():
    """A stuck non-zero speed after the sensor goes stale must not suppress
    a real standstill: the detector should keep seeing `None` (a no-op) and
    still be free to enter once a fresh, genuinely-low reading arrives."""
    d = StopDetector()
    now = 100.0
    stamps = {"obd_vehicle_speed": now}
    # Frozen at 80 km/h — sensor stopped updating right here.
    assert d.update(fresh_speed({"obd_vehicle_speed": 80.0}, stamps, now, 30.0), True, now) is None
    now += 31.0   # now stale — fresh_speed must yield None, not the frozen 80.0
    assert fresh_speed({"obd_vehicle_speed": 80.0}, stamps, now, 30.0) is None
    assert d.update(None, True, now) is None
    # A fresh, low reading arrives and the detector proceeds normally.
    stamps["obd_vehicle_speed"] = now
    now += 0.1
    assert d.update(fresh_speed({"obd_vehicle_speed": 0.0}, stamps, now, 30.0), True, now) is None
    now += 5.0
    stamps["obd_vehicle_speed"] = now
    assert d.update(fresh_speed({"obd_vehicle_speed": 0.0}, stamps, now, 30.0), True, now) == "enter"
