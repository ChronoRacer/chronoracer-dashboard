"""
projection — trend/regression helpers for history stats.

Task 5 introduces only slope_per_min(); Task 6 extends this module.
"""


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
