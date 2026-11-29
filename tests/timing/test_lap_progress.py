"""
Tests for backend/timing/delta.py — LapProgress: where the car is in the lap
(projection onto the centre line, distance from the start/finish, fraction)
and the delta to the best lap; distance from summed steps on a track without
a centre line. Synthetic tracks from tests/timing/timing_track.py.
"""
import pytest

from backend.timing.delta import LapProgress
from backend.tracks.model import Track
from tests.timing.timing_track import LAP_M, PROJ, SF_S, gate_at, rect_track, xy_at


def at(progress, s):
    """The point at arc length s of the test loop, in the progress' projection."""
    return progress.projection.to_xy(PROJ.to_latlon(xy_at(s)))


def drive_lap(progress, t0, speed=20.0, dt=0.1):
    """Feed one lap from the start/finish at constant speed, 10 samples a
    second; returns [(t, distance, fraction, delta)]."""
    out = []
    k = 1
    while k * dt * speed < LAP_M:
        t = t0 + k * dt
        out.append((t,) + progress.update(t, at(progress, SF_S + k * dt * speed)))
        k += 1
    return out


def test_distance_grows_along_the_lap_and_ends_at_the_length():
    p = LapProgress(rect_track(centerline_step=5.0))
    assert p.length_m == pytest.approx(LAP_M)
    p.start_lap(0.0, at(p, SF_S))
    rows = drive_lap(p, 0.0)
    distances = [r[1] for r in rows]
    assert all(b >= a for a, b in zip(distances, distances[1:]))
    for t, distance, fraction, _ in rows:
        assert distance == pytest.approx(t * 20.0, abs=0.01)
        assert fraction == pytest.approx(distance / LAP_M)
    assert distances[-1] > LAP_M - 3.0


def test_no_delta_before_a_best_lap():
    p = LapProgress(rect_track(centerline_step=5.0))
    p.start_lap(0.0, at(p, SF_S))
    assert all(r[3] is None for r in drive_lap(p, 0.0))


def test_delta_to_a_best_lap_one_second_faster():
    """Lap 2 is 1 s slower, evenly: the delta grows to +1 s at the line."""
    p = LapProgress(rect_track(centerline_step=5.0))
    p.start_lap(0.0, at(p, SF_S))
    drive_lap(p, 0.0, speed=20.0)
    p.end_lap(60.0, best=True)
    p.start_lap(60.0, at(p, SF_S))
    slower = LAP_M / 61.0
    rows = drive_lap(p, 60.0, speed=slower)
    half = min(rows, key=lambda r: abs(r[1] - LAP_M / 2))
    assert half[3] == pytest.approx(0.5, abs=0.02)
    assert rows[-1][3] == pytest.approx(1.0, abs=0.02)
    for t, distance, _, delta in rows:
        assert delta == pytest.approx((t - 60.0) - distance / 20.0, abs=0.01)


def test_a_slower_lap_does_not_replace_the_best_trace():
    p = LapProgress(rect_track(centerline_step=5.0))
    p.start_lap(0.0, at(p, SF_S))
    drive_lap(p, 0.0)
    p.end_lap(60.0, best=True)
    p.start_lap(60.0, at(p, SF_S))
    drive_lap(p, 60.0, speed=LAP_M / 70.0)
    p.end_lap(70.0, best=False)
    p.start_lap(130.0, at(p, SF_S))
    rows = drive_lap(p, 130.0)
    assert rows[-1][3] == pytest.approx(0.0, abs=0.02)        # against the 60 s lap


def test_just_behind_the_line_after_the_start_is_distance_zero():
    """GPS a metre short of the line right after the lap started must not
    read as the end of the lap."""
    p = LapProgress(rect_track(centerline_step=5.0))
    p.start_lap(0.0, at(p, SF_S))
    distance, fraction, _ = p.update(0.04, at(p, SF_S - 1.0))
    assert distance == 0.0 and fraction == 0.0
    distance, _, _ = p.update(0.08, at(p, SF_S + 1.0))
    assert distance == pytest.approx(1.0, abs=0.01)


def test_distance_does_not_jump_to_a_nearby_straight():
    """Two straights 20 m apart (a hairpin) and the car 12 m off its line
    towards the other one: the nearest point of the whole line is on the
    wrong straight, the search near the last position is not."""
    pts = [(0.0, 0.0)]
    pts += [(5.0 * i, 0.0) for i in range(1, 101)]           # east, 500 m
    pts += [(500.0, 20.0)]
    pts += [(500.0 - 5.0 * i, 20.0) for i in range(1, 101)]  # back west, 20 m north
    pts += [(0.0, 0.0)]
    gate = gate_at(SF_S)
    origin_shift = PROJ.to_xy(gate.midpoint())
    line = tuple(PROJ.to_latlon((x + origin_shift[0], y + origin_shift[1])) for x, y in pts)
    track = Track(id="szpilka", name="Szpilka", start_finish=gate, centerline=line)
    p = LapProgress(track)

    def point(x, y):
        return p.projection.to_xy(PROJ.to_latlon((x + origin_shift[0], y + origin_shift[1])))

    p.start_lap(0.0, point(0.0, 0.0))
    for i, x in enumerate(range(2, 150, 2)):
        p.update(0.1 * (i + 1), point(float(x), 0.0))
    for i, x in enumerate(range(150, 340, 2)):
        distance, _, _ = p.update(10.0 + 0.1 * i, point(float(x), 12.0))
        assert distance == pytest.approx(x, abs=0.5)


def test_far_from_the_last_position_searches_the_whole_line():
    p = LapProgress(rect_track(centerline_step=2.0))
    p.start_lap(0.0, at(p, SF_S))
    p.update(0.04, at(p, SF_S + 0.8))
    distance, _, _ = p.update(12.0, at(p, SF_S + 700.0))     # after a 12 s dropout at ~58 m/s
    assert distance == pytest.approx(700.0, abs=0.01)


def test_centre_line_not_starting_at_the_line_or_not_closed():
    full = rect_track(centerline_step=5.0)
    rotated = full.centerline[60:-1] + full.centerline[:60]   # starts 300 m on, not closed
    track = Track(id="x", name="X", start_finish=full.start_finish, centerline=rotated)
    p = LapProgress(track)
    assert p.length_m == pytest.approx(LAP_M)
    p.start_lap(0.0, at(p, SF_S))
    distance, fraction, _ = p.update(10.0, at(p, SF_S + 250.0))
    assert distance == pytest.approx(250.0, abs=0.01)
    assert fraction == pytest.approx(250.0 / LAP_M)


def test_without_a_centre_line_distance_is_the_sum_of_steps():
    p = LapProgress(rect_track(centerline_step=None))
    assert p.length_m is None
    p.start_lap(0.0, at(p, SF_S))
    rows = drive_lap(p, 0.0)
    assert all(r[2] == 0.0 and r[3] is None for r in rows)
    assert rows[-1][1] == pytest.approx(rows[-1][0] * 20.0, abs=1.0)
    p.end_lap(60.0, best=True)
    p.start_lap(60.0, at(p, SF_S))
    distance, fraction, delta = p.update(60.5, at(p, SF_S + 10.0))
    assert distance == pytest.approx(10.0, abs=0.01) and fraction == 0.0 and delta is None


def test_off_the_line_the_whole_line_is_searched_once_a_second(monkeypatch):
    """Parked in the paddock 60 m off the line, a 25 Hz feed must not cost a
    full search per sample (an imported line can have thousands of points)."""
    from backend.timing import delta as delta_mod
    p = LapProgress(rect_track(centerline_step=2.0))
    p.start_lap(0.0, at(p, SF_S))
    calls = []
    real = delta_mod.geo.project

    def counting(pts, cum, xy, lo=0, hi=None):
        if lo == 0 and hi is None:
            calls.append(1)
        return real(pts, cum, xy, lo, hi)

    monkeypatch.setattr(delta_mod.geo, "project", counting)
    x, y = at(p, SF_S)
    for i in range(1, 51):                                    # 2 s at 25 Hz, 60 m north of the line
        p.update(i * 0.04, (x, y + 60.0))
    assert 2 <= len(calls) <= 3


# ── a bad fix or a snap to another stretch (review 2026-10-07) ────────────────

@pytest.mark.parametrize("off", [-160.0, -90.0, 160.0, 600.0])
def test_one_position_a_car_cannot_reach_moves_nothing(off):
    """A point `off` metres along the track from the car, 0.04 s after the
    last one: no car gets there. It used to add a whole lap to the distance
    (160 m back unwrapped as 1040 m ahead), so a clean lap read as more than
    one and a half laps — 'uncertain', never the best."""
    p = LapProgress(rect_track(centerline_step=2.0))
    p.start_lap(0.0, at(p, SF_S))
    t = 0.0
    for i in range(1, 301):                                   # 300 m at 25 m/s
        t = i * 0.04
        p.update(t, at(p, SF_S + i * 1.0))
    before = p.lap_distance_m
    p.update(t + 0.04, at(p, SF_S + 300.0 + off))
    assert p.lap_distance_m == pytest.approx(before, abs=0.01)
    for i in range(2, 50):
        distance, _, _ = p.update(t + i * 0.04, at(p, SF_S + 300.0 + i))
    assert p.lap_distance_m == pytest.approx(349.0, abs=0.5) and distance == pytest.approx(349.0, abs=0.5)
