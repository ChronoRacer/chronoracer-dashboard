"""TDD for Dashboard.etaMinutes(key) (task-4-brief.md Step 1). The slot
itself needs a live Dashboard/StateStore/ChartDataService, so it is not
exercised directly here (and FakeDashboard.etaMinutes() is a plain scenario
lookup, not a call into this logic — see archive/console/tools/fake_backend.py). Instead
this tests the pure helper the slot delegates to,
backend.dash.projection.eta_for_channel(value, stats, thr) -> float, which
mirrors backend.dash.projection.eta_minutes() but returns -1.0 (QML has no None
for a `result=float` Qt slot) instead of None whenever eta_minutes() would."""
from backend.dash.projection import eta_for_channel


def test_eta_for_channel_matches_eta_minutes():
    stats = {"slope_per_min": 1.3}
    thr = {"warning": 108, "direction": "high", "min": 60, "max": 120}
    eta = eta_for_channel(104, stats, thr)
    assert abs(eta - 3.08) < 0.05


def test_eta_for_channel_negative_one_for_channel_without_slope():
    # "kanału bez nachylenia" — task-4-brief.md Step 1's own example.
    stats = {"slope_per_min": 0.0}
    thr = {"warning": 108, "direction": "high", "min": 60, "max": 120}
    assert eta_for_channel(92, stats, thr) == -1.0


def test_eta_for_channel_negative_one_when_slope_missing_or_none():
    thr = {"warning": 108, "direction": "high", "min": 60, "max": 120}
    assert eta_for_channel(92, {}, thr) == -1.0
    assert eta_for_channel(92, {"slope_per_min": None}, thr) == -1.0


def test_eta_for_channel_negative_one_when_stats_missing():
    thr = {"warning": 108, "direction": "high", "min": 60, "max": 120}
    assert eta_for_channel(92, None, thr) == -1.0


def test_eta_for_channel_negative_one_when_threshold_missing():
    stats = {"slope_per_min": 1.3}
    assert eta_for_channel(104, stats, None) == -1.0
    assert eta_for_channel(104, stats, {}) == -1.0
    assert eta_for_channel(104, stats, {"warning": None, "direction": "high", "min": 60, "max": 120}) == -1.0


def test_eta_for_channel_negative_one_when_value_none():
    stats = {"slope_per_min": 1.3}
    thr = {"warning": 108, "direction": "high", "min": 60, "max": 120}
    assert eta_for_channel(None, stats, thr) == -1.0


def test_eta_for_channel_negative_one_when_moving_away_from_threshold():
    stats = {"slope_per_min": -1.3}
    thr = {"warning": 108, "direction": "high", "min": 60, "max": 120}
    assert eta_for_channel(104, stats, thr) == -1.0
