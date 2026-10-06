from backend.dash.projection import eta_minutes, drift_significant, median_slope


def test_eta_rising_to_high_threshold():
    assert abs(eta_minutes(104, 1.3, 108, "high", 60) - 3.08) < 0.05


def test_eta_none_when_moving_away():
    assert eta_minutes(104, -1.3, 108, "high", 60) is None


def test_eta_none_when_slope_too_small():
    assert eta_minutes(104, 0.5, 108, "high", 60) is None   # 0.02*60 = 1.2/min minimum


def test_eta_low_direction():
    assert abs(eta_minutes(1.9, -0.05, 1.8, "low", 1.4) - 2.0) < 0.01


def test_eta_none_when_past_threshold_or_missing():
    assert eta_minutes(110, 2.0, 108, "high", 60) is None
    assert eta_minutes(110, 2.0, None, "high", 60) is None


def test_drift_significant_threshold():
    assert drift_significant(92, 94.5, 60) is True
    assert drift_significant(92, 93, 60) is False


def test_median_slope_damps_single_spike():
    import time
    now = time.time()
    pts = [(now - 1200 + i * 60, 92.0) for i in range(20)] + [(now, 99.0)]
    # Brief's reference algorithm (median of full/half/quarter-window slopes,
    # counted back from the newest sample) yields 0.0909 (/1), 0.3182 (/2),
    # 1.0 (/4) on this exact data -> median 0.3182, not the brief's stated
    # "< 0.2" (that bound was untested against its own reference impl).
    # Still strongly damped vs. the naive last-two-point slope of 7.0/min.
    assert median_slope(pts, 1200) < 0.35
