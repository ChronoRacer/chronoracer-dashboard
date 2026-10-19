import time

import pytest

from backend.menu import formatting


@pytest.mark.parametrize("secs, text", [
    (102.314, "1:42.31"), (42.3, "42.30"), (59.999, "1:00.00"), (0.0, "0.00"),
    (3725.5, "62:05.50"), (None, "—"), (float("nan"), "—"), (-1.0, "—"),
])
def test_lap_time(secs, text):
    assert formatting.lap_time(secs) == text


@pytest.mark.parametrize("secs, text", [(83.47, "1:23.4"), (59.99, "59.9"), (0.0, "0.0"), (None, "—")])
def test_running_lap_time_tenths(secs, text):
    assert formatting.lap_time(secs, decimals=1) == text


@pytest.mark.parametrize("secs, text", [(-0.42, "−0.42"), (0.311, "+0.31"), (0.001, "0.00"),
                                        (-12.5, "−12.50"), (None, "—")])
def test_delta(secs, text):
    assert formatting.delta(secs) == text


@pytest.mark.parametrize("secs, text", [(1421, "23:41"), (3725, "1:02:05"), (59.6, "1:00"),
                                        (0, "0:00"), (None, "—")])
def test_duration(secs, text):
    assert formatting.duration(secs) == text


@pytest.mark.parametrize("m, text", [(850.4, "850 m"), (999.4, "999 m"), (4083, "4,08 km"),
                                     (12_345, "12,35 km"), (None, "—")])
def test_distance(m, text):
    assert formatting.distance(m) == text


def test_date_time_local():
    ts = time.mktime((2026, 10, 7, 14, 5, 0, 0, 0, -1))
    assert formatting.date_time(ts) == "07.10 14:05"
    assert formatting.date_time(None) == "—"


@pytest.mark.parametrize("n, text", [(1, "1 okrążenie"), (2, "2 okrążenia"), (4, "4 okrążenia"),
                                     (5, "5 okrążeń"), (12, "12 okrążeń"), (22, "22 okrążenia"),
                                     (0, "0 okrążeń"), (114, "114 okrążeń")])
def test_plural(n, text):
    assert formatting.plural(n, ("okrążenie", "okrążenia", "okrążeń")) == text
