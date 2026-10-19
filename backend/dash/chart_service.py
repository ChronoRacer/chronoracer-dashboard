"""
ChartDataService — per-sensor ring buffers with LTTB downsampling.

Subscribes to sensor/* topics.
Default ring size: 14 400 samples (10 min @ 24 Hz).
get_chart_data(sensor_key, n_points=200) → list of [timestamp, value].
"""
import itertools
import statistics
import threading
import time
from collections import deque
from typing import Any

from backend.data_bus.telemetry_bus import TelemetryBus

_DEFAULT_RING_SIZE = 43_200  # 30 min @ 24 Hz


class ChartDataService:
    def __init__(self, bus: TelemetryBus, ring_size: int = _DEFAULT_RING_SIZE):
        self._lock = threading.RLock()
        self._ring_size = ring_size
        # sensor_key -> deque of (timestamp, value)
        self._buffers: dict[str, deque] = {}
        # chart event markers: {ts, type, label, color_hint}
        self._events: deque = deque(maxlen=1000)

        bus.subscribe_prefix("sensor/", self._on_sensor)
        bus.subscribe_prefix("event/",  self._on_event)

    def _on_event(self, topic: str, data: Any) -> None:
        event_type = topic[len("event/"):]
        ts = time.time()
        if event_type == "lap":
            label, color = "LAP", "#2ECC71"
        elif event_type == "driver_change":
            label, color = "DRV", "#4a90d9"
        elif "flag" in event_type:
            label, color = "FLAG", "#E74C3C"
        else:
            return  # skip session_info and other non-visual events
        with self._lock:
            self._events.append({"ts": ts, "type": event_type,
                                  "label": label, "color_hint": color})

    def _on_sensor(self, topic: str, data: Any) -> None:
        key = topic[len("sensor/"):]
        try:
            value = float(data)
        except (TypeError, ValueError):
            return
        ts = time.time()
        with self._lock:
            if key not in self._buffers:
                self._buffers[key] = deque(maxlen=self._ring_size)
            self._buffers[key].append((ts, value))

    def get_chart_data(self, sensor_key: str, n_points: int = 200) -> list:
        """
        Return list of [timestamp, value] pairs, LTTB-downsampled to n_points.
        Returns raw data if fewer samples than n_points.
        """
        with self._lock:
            buf = self._buffers.get(sensor_key)
            if not buf:
                return []
            data = list(buf)

        if len(data) <= n_points:
            return [[ts, v] for ts, v in data]

        return _lttb(data, n_points)

    def get_chart_data_windowed(
        self, sensor_key: str, window_secs: float, n_points: int = 200
    ) -> list:
        """
        Return [[x_offset, value], ...] for the last window_secs seconds,
        LTTB-downsampled to n_points.  x_offset is seconds from window start
        (0 = oldest in window, window_secs ≈ newest).
        """
        now = time.time()
        cutoff = now - window_secs
        with self._lock:
            buf = self._buffers.get(sensor_key)
            if not buf:
                return []
            data = [(ts, v) for ts, v in buf if ts >= cutoff]
        if not data:
            return []
        data_off = [(ts - cutoff, v) for ts, v in data]
        if len(data_off) <= n_points:
            return [[t, v] for t, v in data_off]
        return _lttb(data_off, n_points)

    def get_events_windowed(self, window_secs: float) -> list:
        """Return event marker dicts for events within the last window_secs."""
        cutoff = time.time() - window_secs
        with self._lock:
            return [dict(e) for e in self._events if e["ts"] >= cutoff]

    def get_available_keys(self) -> list[str]:
        with self._lock:
            return sorted(self._buffers.keys())

    def stats(self, key: str, window_secs: float):
        """Return {first,last,min,max,n,span_secs,slope_per_min} for the last
        window_secs of samples on `key`, measured back from the newest sample
        in the buffer (not the wall clock), or None if unknown key or n < 2.

        Walks the ring backwards from the newest sample and stops at the
        first sample older than the cutoff, instead of scanning the whole
        ring — the ring can hold 30 min @ 24 Hz (43 200 samples) while the
        verdict window is usually 1200 s, so this keeps both the time under
        `self._lock` and the work bounded by the window, not the ring size."""
        with self._lock:
            buf = self._buffers.get(key)
            if not buf:
                return None
            t_end = buf[-1][0]
            cutoff = t_end - float(window_secs)
            pts = list(itertools.takewhile(lambda p: p[0] >= cutoff, reversed(buf)))
            pts.reverse()
        if len(pts) < 2:
            return None
        vals = [v for _, v in pts]
        n = len(pts)
        # first/last/min/max are computed on every in-window point above;
        # only the (expensive) regression input is stride-subsampled, to at
        # most ~600 points, always keeping the first and last point.
        if n > 600:
            step = max(1, n // 600)
            sampled = pts[0::step]
            if sampled[-1] != pts[-1]:
                sampled.append(pts[-1])
        else:
            sampled = pts
        return {"first": pts[0][1], "last": pts[-1][1], "min": min(vals), "max": max(vals),
                "n": n, "span_secs": pts[-1][0] - pts[0][0],
                "slope_per_min": median_slope(sampled, window_secs)}


def slope_per_min(points):
    """Least-squares linear regression slope over (timestamp, value) points,
    in units/min. 0.0 if fewer than 2 points or the time span is under 1 s."""
    if len(points) < 2:
        return 0.0
    t0 = points[0][0]
    xs = [(t - t0) / 60.0 for t, _ in points]
    ys = [v for _, v in points]
    if xs[-1] - xs[0] < 1 / 60:
        return 0.0
    n = len(xs)
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    return 0.0 if sxx == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx


def median_slope(points, window_secs):
    """Median of slope_per_min() over three sub-windows counted back from the
    newest point (full window, /2, /4), damping single-sample spikes. Falls
    back to the plain slope over all points if no sub-window has >= 4 samples."""
    if len(points) < 2:
        return 0.0
    t_end = points[-1][0]
    slopes = []
    for div in (1, 2, 4):
        cut = t_end - window_secs / div
        sub = [p for p in points if p[0] >= cut]
        if len(sub) >= 4:
            slopes.append(slope_per_min(sub))
    return statistics.median(slopes) if slopes else slope_per_min(points)


def _lttb(data: list[tuple[float, float]], n_out: int) -> list:
    """
    Largest-Triangle-Three-Buckets downsampling.
    data: list of (x, y) tuples
    Returns list of [x, y] pairs.
    """
    if n_out >= len(data):
        return [[x, y] for x, y in data]

    # The bucketed algorithm needs at least 3 output points (first, ≥1 bucket,
    # last); n_out==2 would divide by zero at (n_out - 2). Degrade gracefully.
    if n_out < 3:
        if n_out <= 0:
            return []
        if n_out == 1:
            return [[data[0][0], data[0][1]]]
        return [[data[0][0], data[0][1]], [data[-1][0], data[-1][1]]]

    result = []
    # Always include first point
    result.append([data[0][0], data[0][1]])

    bucket_size = (len(data) - 2) / (n_out - 2)
    a = 0  # previously selected point index

    for i in range(n_out - 2):
        # Calculate range of next bucket
        next_bucket_start = int((i + 1) * bucket_size) + 1
        next_bucket_end = min(int((i + 2) * bucket_size) + 1, len(data))

        # Average point in next bucket (for triangle)
        avg_x = 0.0
        avg_y = 0.0
        count = next_bucket_end - next_bucket_start
        for j in range(next_bucket_start, next_bucket_end):
            avg_x += data[j][0]
            avg_y += data[j][1]
        if count > 0:
            avg_x /= count
            avg_y /= count
        else:
            # Empty trailing bucket — fall back to the last real point so the
            # triangle-area step doesn't divide by zero.
            avg_x, avg_y = data[min(next_bucket_start, len(data) - 1)]

        # Current bucket range
        bucket_start = int(i * bucket_size) + 1
        bucket_end = min(int((i + 1) * bucket_size) + 1, len(data))

        # Point a
        ax, ay = data[a]
        max_area = -1.0
        max_idx = bucket_start

        for j in range(bucket_start, bucket_end):
            bx, by = data[j]
            # Triangle area * 2 (sign doesn't matter)
            area = abs((ax - avg_x) * (by - ay) - (ax - bx) * (avg_y - ay))
            if area > max_area:
                max_area = area
                max_idx = j

        result.append([data[max_idx][0], data[max_idx][1]])
        a = max_idx

    # Always include last point
    result.append([data[-1][0], data[-1][1]])
    return result
