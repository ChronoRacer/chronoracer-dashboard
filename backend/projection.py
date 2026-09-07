"""
projection — trend/regression helpers for history stats.

Task 5 introduces only slope_per_min(); Task 6 extends this module with
median_slope(), eta_minutes() and drift_significant().
"""
import statistics


def slope_per_min(points):
    """Least-squares linear regression slope over (timestamp, value) points,
    in units/min. Returns 0.0 if fewer than 2 points or time span < 1 s."""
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


def eta_minutes(last, slope_per_min, threshold, direction, span_range):
    """Minutes until `last` reaches `threshold` at the given slope (units/min),
    moving in `direction` ("high" or "low"). Returns None when threshold is
    missing, the slope doesn't lead toward the threshold, the slope magnitude
    is below 0.02*span_range/min, or the ETA exceeds 600 minutes."""
    if threshold is None or slope_per_min is None or span_range <= 0:
        return None
    if abs(slope_per_min) < 0.02 * span_range:
        return None
    dist = (threshold - last) if direction == "high" else (last - threshold)
    if dist <= 0:
        return None
    toward = slope_per_min > 0 if direction == "high" else slope_per_min < 0
    if not toward:
        return None
    eta = dist / abs(slope_per_min)
    return eta if eta <= 600 else None


def drift_significant(first, last, span_range):
    """True when |last - first| >= 0.04*span_range."""
    return span_range > 0 and abs(last - first) >= 0.04 * span_range


def eta_for_channel(value, stats, thr):
    """Dashboard.etaMinutes(key)'s helper: minutes until `value` reaches the
    channel's warning threshold, given precomputed `stats`
    (Dashboard.channelStats(key, 1200)-shaped, needs `slope_per_min`) and
    `thr` (Dashboard.thresholdFor(key)-shaped, needs `warning`, `direction`,
    `min`, `max`). Thin wrapper around eta_minutes() that returns -1.0
    instead of None whenever eta_minutes() would (`Dashboard.etaMinutes` is
    a plain `result=float` Qt slot — QML has no native None for that)."""
    if value is None or not stats or not thr:
        return -1.0
    slope = stats.get("slope_per_min")
    threshold = thr.get("warning")
    direction = thr.get("direction")
    lo, hi = thr.get("min"), thr.get("max")
    if slope is None or threshold is None or direction is None or lo is None or hi is None:
        return -1.0
    eta = eta_minutes(value, slope, threshold, direction, hi - lo)
    return eta if eta is not None else -1.0
