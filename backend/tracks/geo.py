"""
Geometry for tracks at circuit scale (a few kilometres): distances, a local
flat projection, polyline helpers and the timing-gate construction.

Everything here is pure (no I/O, no state). Callers project lat/lon once with
LocalProjection and then work in metres: x = east, y = north.
"""
import bisect
import math
from typing import Optional, Sequence

LatLon = tuple[float, float]          # (lat, lon), WGS84 degrees
XY = tuple[float, float]              # (east m, north m)

EARTH_RADIUS_M = 6_371_000.0
_M_PER_DEG = math.pi * EARTH_RADIUS_M / 180.0      # ≈ 111 195 m per degree of latitude


def distance_m(p: LatLon, q: LatLon) -> float:
    """Great-circle (haversine) distance between two points, in metres."""
    phi1, phi2 = math.radians(p[0]), math.radians(q[0])
    dphi = phi2 - phi1
    dlam = math.radians(q[1] - p[1])
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(a)))


class LocalProjection:
    """Equirectangular projection around `origin`: (lat, lon) <-> (east m,
    north m). Exactly invertible; its scale error is ~1e-4 across a circuit
    (centimetres), far below GPS noise — and gates and car positions go
    through the same projection, so crossings stay consistent."""

    def __init__(self, origin: LatLon):
        self.origin: LatLon = (float(origin[0]), float(origin[1]))
        self._kx = _M_PER_DEG * math.cos(math.radians(self.origin[0]))
        self._ky = _M_PER_DEG

    def to_xy(self, p: LatLon) -> XY:
        return ((p[1] - self.origin[1]) * self._kx, (p[0] - self.origin[0]) * self._ky)

    def to_latlon(self, xy: XY) -> LatLon:
        return (self.origin[0] + xy[1] / self._ky, self.origin[1] + xy[0] / self._kx)


def cross(u: XY, v: XY) -> float:
    """z of the 2-D cross product: > 0 when v turns left from u."""
    return u[0] * v[1] - u[1] * v[0]


def segment_intersection(p0: XY, p1: XY, q0: XY, q1: XY) -> Optional[tuple[float, float]]:
    """Where segment p0→p1 meets segment q0→q1: (k along p, u along q), both in
    [0, 1]. None when they don't meet or are parallel."""
    r = (p1[0] - p0[0], p1[1] - p0[1])
    s = (q1[0] - q0[0], q1[1] - q0[1])
    denom = cross(r, s)
    if abs(denom) < 1e-12:
        return None
    qp = (q0[0] - p0[0], q0[1] - p0[1])
    k = cross(qp, s) / denom
    u = cross(qp, r) / denom
    if 0.0 <= k <= 1.0 and 0.0 <= u <= 1.0:
        return k, u
    return None


def cumulative_lengths(pts: Sequence[XY]) -> list[float]:
    """Arc length at each vertex (first = 0)."""
    out = [0.0]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        out.append(out[-1] + math.hypot(x1 - x0, y1 - y0))
    return out


def polyline_length(pts: Sequence[XY], closed: bool = False) -> float:
    if len(pts) < 2:
        return 0.0
    total = cumulative_lengths(pts)[-1]
    if closed:
        total += math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
    return total


def _segment_distance(p: XY, a: XY, b: XY) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    seg2 = dx * dx + dy * dy
    if seg2 == 0.0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / seg2))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy))


def simplify(pts: Sequence[XY], tolerance_m: float) -> list[int]:
    """Douglas–Peucker: indices of the points to keep (first and last always),
    so every dropped point lies within `tolerance_m` of the kept polyline.
    Iterative, so a long recorded lap can't hit the recursion limit."""
    n = len(pts)
    if n <= 2:
        return list(range(n))
    keep = [False] * n
    keep[0] = keep[n - 1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        worst, worst_k = -1.0, -1
        for k in range(i + 1, j):
            d = _segment_distance(pts[k], pts[i], pts[j])
            if d > worst:
                worst, worst_k = d, k
        if worst > tolerance_m:
            keep[worst_k] = True
            stack.append((i, worst_k))
            stack.append((worst_k, j))
    return [i for i, k in enumerate(keep) if k]


def simplify_to(pts: Sequence[XY], max_points: int, tolerance_m: float = 1.0) -> list[int]:
    """Douglas–Peucker indices, the tolerance doubled until at most
    `max_points` are kept."""
    keep = simplify(pts, tolerance_m)
    while len(keep) > max_points:
        tolerance_m *= 2.0
        keep = simplify(pts, tolerance_m)
    return keep


def simplify_latlon(points: Sequence[LatLon], max_points: int, tolerance_m: float = 1.0) -> list[LatLon]:
    """A lat/lon line with at most `max_points` points, the shape kept to
    `tolerance_m` (or coarser when it has to)."""
    if len(points) <= max_points:
        return list(points)
    proj = LocalProjection(points[0])
    xy = [proj.to_xy(p) for p in points]
    return [points[i] for i in simplify_to(xy, max_points, tolerance_m)]


def point_at(pts: Sequence[XY], cum: Sequence[float], s: float) -> XY:
    """The point at arc length `s` along the polyline (clamped to its ends)."""
    if not pts:
        raise ValueError("empty polyline")
    if len(pts) == 1 or s <= 0.0:
        return pts[0]
    if s >= cum[-1]:
        return pts[-1]
    i = bisect.bisect_right(cum, s) - 1
    i = min(max(i, 0), len(pts) - 2)
    seg = cum[i + 1] - cum[i]
    f = 0.0 if seg == 0.0 else (s - cum[i]) / seg
    return (pts[i][0] + f * (pts[i + 1][0] - pts[i][0]),
            pts[i][1] + f * (pts[i + 1][1] - pts[i][1]))


def direction_at(pts: Sequence[XY], cum: Sequence[float], s: float, span_m: float = 5.0) -> XY:
    """Unit direction of travel at arc length `s`, taken from the point `span_m`
    behind to the one `span_m` ahead so one noisy GPS point can't twist a gate."""
    a = point_at(pts, cum, max(0.0, s - span_m))
    b = point_at(pts, cum, min(cum[-1], s + span_m))
    dx, dy = b[0] - a[0], b[1] - a[1]
    norm = math.hypot(dx, dy)
    if norm == 0.0:
        raise ValueError("no direction of travel: the polyline has no length around s")
    return (dx / norm, dy / norm)


def gate_across(center: XY, direction: XY, length_m: float) -> tuple[XY, XY]:
    """A timing gate through `center`, square to the direction of travel:
    (a, b) with `a` on the driver's left and `b` on the right, so a forward
    crossing has cross(b - a, travel) > 0."""
    lx, ly = -direction[1], direction[0]          # left of travel
    h = length_m / 2.0
    return ((center[0] + lx * h, center[1] + ly * h),
            (center[0] - lx * h, center[1] - ly * h))


def project(pts: Sequence[XY], cum: Sequence[float], p: XY,
            lo: int = 0, hi: Optional[int] = None) -> tuple[float, float]:
    """Closest point of the polyline to `p`: (arc length, distance). `lo`/`hi`
    limit the search to vertices lo..hi (a local search around the last
    position is enough while a car drives along the line)."""
    if not pts:
        raise ValueError("empty polyline")
    if len(pts) == 1:
        return 0.0, math.hypot(p[0] - pts[0][0], p[1] - pts[0][1])
    hi = len(pts) - 1 if hi is None else min(hi, len(pts) - 1)
    lo = max(0, min(lo, hi - 1))
    best_d2, best_s = math.inf, 0.0
    for i in range(lo, hi):
        ax, ay = pts[i]
        dx, dy = pts[i + 1][0] - ax, pts[i + 1][1] - ay
        seg2 = dx * dx + dy * dy
        t = 0.0 if seg2 == 0.0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / seg2))
        ex, ey = p[0] - (ax + t * dx), p[1] - (ay + t * dy)
        d2 = ex * ex + ey * ey
        if d2 < best_d2:
            best_d2, best_s = d2, cum[i] + t * math.sqrt(seg2)
    return best_s, math.sqrt(best_d2)
