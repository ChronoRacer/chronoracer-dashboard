import time
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.dash.chart_service import ChartDataService


def _svc_with(samples):  # samples: [(t_offset_secs, value)]
    bus = TelemetryBus(); svc = ChartDataService(bus)
    now = time.time()
    with svc._lock:
        from collections import deque
        svc._buffers["k"] = deque([(now - 1200 + t, v) for t, v in samples], maxlen=100)
    return svc


def test_stats_basic():
    s = _svc_with([(0, 90.0), (300, 92.0), (600, 96.0), (900, 100.0), (1200, 104.0)]).stats("k", 1200)
    assert s["first"] == 90.0 and s["last"] == 104.0 and s["min"] == 90.0 and s["max"] == 104.0 and s["n"] == 5
    assert abs(s["slope_per_min"] - 0.7) < 0.05          # 14 °C / 20 min


def test_stats_window_limits_samples():
    s = _svc_with([(0, 50.0), (900, 90.0), (1000, 92.0), (1200, 94.0)]).stats("k", 360)
    assert s["first"] == 90.0 and s["n"] == 3


def test_stats_none_for_unknown_or_single():
    assert _svc_with([(0, 1.0)]).stats("k", 600) is None
    assert _svc_with([]).stats("zz", 600) is None


def test_flat_series_has_zero_slope():
    s = _svc_with([(i * 60, 92.0) for i in range(21)]).stats("k", 1200)
    assert abs(s["slope_per_min"]) < 1e-9


def test_stats_bounded_time_on_full_ring():
    """C1: stats() must walk back from the newest sample and stop at the
    window cutoff instead of scanning the whole 43 200-sample ring."""
    bus = TelemetryBus(); svc = ChartDataService(bus)
    now = time.time()
    with svc._lock:
        from collections import deque
        svc._buffers["k"] = deque(
            ((now - 43200 + i, 90.0 + (i % 100) * 0.01) for i in range(43200)),
            maxlen=43200,
        )
    t0 = time.perf_counter()
    s = svc.stats("k", 1200)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert s["n"] == 1201                       # 1200 s window, 1 sample/s, inclusive of both ends
    assert s["first"] == 90.0 + ((43200 - 1201) % 100) * 0.01
    assert s["last"] == 90.0 + (43199 % 100) * 0.01
    assert s["min"] == min(90.0 + (i % 100) * 0.01 for i in range(43200 - 1201, 43200))
    assert s["max"] == max(90.0 + (i % 100) * 0.01 for i in range(43200 - 1201, 43200))
    assert elapsed_ms < 30.0


def test_median_slope_damps_single_spike():
    from backend.dash.chart_service import median_slope
    now = time.time()
    pts = [(now - 1200 + i * 60, 92.0) for i in range(20)] + [(now, 99.0)]
    # Median of the full/half/quarter-window slopes: 0.0909, 0.3182, 1.0 on
    # this data -> 0.3182, strongly damped vs. the naive last-two-point 7.0/min.
    assert median_slope(pts, 1200) < 0.35
