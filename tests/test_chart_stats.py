import time
from backend.services.telemetry_bus import TelemetryBus
from backend.services.chart_service import ChartDataService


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
