import math

import pytest

from backend.tracks import geo


def test_distance_one_degree_of_latitude():
    assert geo.distance_m((52.0, 16.0), (53.0, 16.0)) == pytest.approx(111_195, abs=50)


def test_projection_round_trip_and_scale():
    proj = geo.LocalProjection((52.4170, 16.8105))
    far = (52.4350, 16.8400)                       # ~2.7 km away
    x, y = proj.to_xy(far)
    back = proj.to_latlon((x, y))
    assert back[0] == pytest.approx(far[0], abs=1e-9)
    assert back[1] == pytest.approx(far[1], abs=1e-9)
    assert math.hypot(x, y) == pytest.approx(geo.distance_m(proj.origin, far), abs=0.5)
    ex, ny = proj.to_xy((52.4170, 16.8205))        # due east
    assert ex > 0 and abs(ny) < 1e-6


def test_segment_intersection_cross_parallel_and_miss():
    hit = geo.segment_intersection((0, -1), (0, 1), (-1, 0), (1, 0))
    assert hit == pytest.approx((0.5, 0.5))
    assert geo.segment_intersection((0, 0), (1, 0), (0, 1), (1, 1)) is None       # parallel
    assert geo.segment_intersection((0, 0), (1, 0), (2, -1), (2, 1)) is None       # beyond the end
    end = geo.segment_intersection((0, -1), (0, 0), (-1, 0), (1, 0))
    assert end is not None and end[0] == pytest.approx(1.0)                        # touching at the end counts


def test_lengths():
    sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
    assert geo.cumulative_lengths(sq) == [0, 10, 20, 30]
    assert geo.polyline_length(sq) == 30
    assert geo.polyline_length(sq, closed=True) == 40
    assert geo.polyline_length([(1, 1)]) == 0.0


def test_simplify_straight_line_keeps_ends():
    line = [(float(i), 0.0) for i in range(100)]
    assert geo.simplify(line, 0.5) == [0, 99]


def test_simplify_keeps_square_corners():
    pts = []
    for i in range(10):
        pts.append((float(i), 0.0))
    for i in range(10):
        pts.append((10.0, float(i)))
    for i in range(10):
        pts.append((10.0 - i, 10.0))
    for i in range(11):
        pts.append((0.0, 10.0 - i))
    kept = [pts[i] for i in geo.simplify(pts, 0.1)]
    for corner in [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]:
        assert corner in kept
    assert len(kept) <= 6


def test_simplify_long_line_no_recursion_limit():
    pts = [(float(i), math.sin(i / 3.0)) for i in range(20_000)]
    kept = geo.simplify(pts, 0.05)
    assert kept[0] == 0 and kept[-1] == len(pts) - 1


def test_point_and_direction_along_l_shape():
    pts = [(0.0, 0.0), (100.0, 0.0), (100.0, 50.0)]
    cum = geo.cumulative_lengths(pts)
    assert geo.point_at(pts, cum, 40) == pytest.approx((40.0, 0.0))
    assert geo.point_at(pts, cum, 120) == pytest.approx((100.0, 20.0))
    assert geo.point_at(pts, cum, -5) == (0.0, 0.0)
    assert geo.point_at(pts, cum, 999) == (100.0, 50.0)
    assert geo.direction_at(pts, cum, 40) == pytest.approx((1.0, 0.0))
    assert geo.direction_at(pts, cum, 130) == pytest.approx((0.0, 1.0))


def test_gate_across_has_a_on_the_left():
    a, b = geo.gate_across((0.0, 0.0), (0.0, 1.0), 30.0)        # driving north
    assert a == pytest.approx((-15.0, 0.0))                     # west = left
    assert b == pytest.approx((15.0, 0.0))
    travel = (0.0, 1.0)
    assert geo.cross((b[0] - a[0], b[1] - a[1]), travel) > 0


def test_project_onto_polyline():
    pts = [(0.0, 0.0), (100.0, 0.0), (100.0, 50.0)]
    cum = geo.cumulative_lengths(pts)
    s, d = geo.project(pts, cum, (30.0, 4.0))
    assert s == pytest.approx(30.0) and d == pytest.approx(4.0)
    s, d = geo.project(pts, cum, (103.0, 20.0))
    assert s == pytest.approx(120.0) and d == pytest.approx(3.0)
    s, _ = geo.project(pts, cum, (103.0, 20.0), lo=0, hi=1)    # search limited to the first segment
    assert s == pytest.approx(100.0)
