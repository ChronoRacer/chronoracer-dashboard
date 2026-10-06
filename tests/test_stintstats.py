import pytest

from backend.race.stintstats import lap_stats


def test_empty_list_returns_all_none():
    stats = lap_stats([])
    assert stats == {"avg": None, "best": None, "spread": None}


def test_single_lap_average_equals_best_and_zero_spread():
    stats = lap_stats([131.5])
    assert stats["avg"] == 131.5
    assert stats["best"] == 131.5
    assert stats["spread"] == 0.0


def test_average_is_mean_of_all_laps():
    stats = lap_stats([130.0, 132.0, 134.0])
    assert stats["avg"] == 132.0


def test_best_is_the_minimum_lap_time():
    stats = lap_stats([131.2, 129.812, 130.9, 131.5])
    assert stats["best"] == 129.812


def test_spread_is_population_stddev():
    # population stddev of [130.0, 132.0, 134.0] is sqrt(((-2)^2+0^2+2^2)/3) = sqrt(8/3)
    stats = lap_stats([130.0, 132.0, 134.0])
    assert stats["spread"] == pytest.approx((8 / 3) ** 0.5)


def test_ignores_none_entries_mixed_into_the_list():
    # gpsLapTimes can carry a None for an in-progress lap not yet closed out;
    # lap_stats must not let that poison the mean/stddev.
    stats = lap_stats([130.0, None, 132.0, 134.0])
    assert stats["avg"] == 132.0
    assert stats["best"] == 130.0


def test_all_none_entries_is_same_as_empty():
    assert lap_stats([None, None]) == {"avg": None, "best": None, "spread": None}
