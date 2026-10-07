"""
Tests for backend/tracks/recorder.py — recording a lap from GPS samples and
building a track (gates + centre line) from the trace. The trace is a
synthetic oval: two 300 m straights joined by two r = 60 m semicircles,
driven anticlockwise at 25 m/s with a sample every metre (0.04 s).
"""
import math
import threading

import pytest

from backend.timing.sample import GpsSample
from backend.tracks.geo import (LocalProjection, cross, cumulative_lengths, distance_m, point_at, project,
                                simplify)
from backend.tracks.model import Track, TrackError
from backend.tracks.recorder import (MIN_TRACE_M, RecordedTrace, TrackRecorder, build_track,
                                     loop_xy, trace_xy)

ORIGIN = (52.4170, 16.8105)
PROJ = LocalProjection(ORIGIN)
STRAIGHT, RADIUS = 300.0, 60.0
ARC = math.pi * RADIUS
PERIMETER = 2 * STRAIGHT + 2 * ARC                     # ≈ 976.99 m
GATE_M = 30.0


def oval_xy(s):
    """(east, north) at distance s along the oval; starts at (0, 0) heading east."""
    s %= PERIMETER
    if s < STRAIGHT:                                   # bottom straight, eastwards
        return (s, 0.0)
    s -= STRAIGHT
    if s < ARC:                                        # right end, anticlockwise
        a = -math.pi / 2 + s / RADIUS
        return (STRAIGHT + RADIUS * math.cos(a), RADIUS + RADIUS * math.sin(a))
    s -= ARC
    if s < STRAIGHT:                                   # top straight, westwards
        return (STRAIGHT - s, 2 * RADIUS)
    s -= STRAIGHT
    a = math.pi / 2 + s / RADIUS                       # left end
    return (RADIUS * math.cos(a), RADIUS + RADIUS * math.sin(a))


def oval_trace(start_m=0.0, length_m=PERIMETER, step_m=1.0, dt=0.04):
    n = int(length_m / step_m)
    pts = tuple(PROJ.to_latlon(oval_xy(start_m + i * step_m)) for i in range(n + 1))
    return RecordedTrace(points=pts, times=tuple(i * dt for i in range(n + 1)))


def xy_of(latlon):
    return PROJ.to_xy(latlon)


def sample(x, y, t, fix=True):
    lat, lon = PROJ.to_latlon((x, y))
    return GpsSample(t=t, lat=lat, lon=lon, fix=fix, speed_kmh=90.0, sats=12)


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


# ── recording ───────────────────────────────────────────────────────────────

def test_recorder_keeps_only_fixed_samples_and_real_steps():
    rec = TrackRecorder()
    rec.start()
    rec.on_sample(sample(0, 0, 0.00, fix=False))      # no fix yet
    rec.on_sample(sample(0, 0, 0.04))
    rec.on_sample(sample(0.2, 0, 0.08))               # standing still: < 0.5 m
    rec.on_sample(sample(0.3, 0, 0.12))
    rec.on_sample(sample(1.0, 0, 0.16))
    rec.on_sample(sample(50.0, 0, 0.20, fix=False))   # fix lost
    assert rec.point_count == 2
    assert rec.distance_m == pytest.approx(1.0, abs=0.01)
    assert xy_of(rec.last_point) == pytest.approx((1.0, 0.0), abs=0.01)
    trace = rec.stop()
    assert trace.times == (0.04, 0.16)
    assert trace.length_m() == pytest.approx(1.0, abs=0.01)


def test_recorder_listens_only_between_start_and_stop():
    rec = TrackRecorder()
    rec.on_sample(sample(0, 0, 0.0))                  # before start
    assert rec.point_count == 0 and not rec.recording
    rec.start()
    assert rec.recording
    for i in range(10):
        rec.on_sample(sample(i * 2.0, 0, 1.0 + i * 0.04))
    trace = rec.stop()
    assert not rec.recording
    rec.on_sample(sample(100.0, 0, 5.0))              # after stop
    assert len(trace.points) == 10 and rec.point_count == 10


def test_start_begins_a_new_recording():
    rec = TrackRecorder()
    rec.start()
    for i in range(5):
        rec.on_sample(sample(i * 2.0, 0, i * 0.04))
    rec.start()
    assert rec.point_count == 0 and rec.distance_m == 0.0 and rec.last_point is None


def test_recorder_drops_gps_jumps_and_time_going_back():
    rec = TrackRecorder()
    rec.start()
    rec.on_sample(sample(0, 0, 0.00))
    rec.on_sample(sample(1, 0, 0.04))
    rec.on_sample(sample(4000, 0, 0.08))               # 100 km/s — a glitch
    rec.on_sample(sample(2, 0, 0.04))                  # same time again (duplicate)
    rec.on_sample(sample(2, 0, 0.12))
    assert [round(xy_of(p)[0]) for p in rec.stop().points] == [0, 1, 2]


def test_recorder_ignores_impossible_samples():
    rec = TrackRecorder()
    rec.start()
    rec.on_sample(sample(0, 0, 0.0))
    rec.on_sample(GpsSample(t=0.04, lat=float("nan"), lon=16.8, fix=True))
    rec.on_sample(GpsSample(t=0.08, lat=95.0, lon=16.8, fix=True))
    lat, lon = PROJ.to_latlon((1.0, 0.0))
    rec.on_sample(GpsSample(t=float("nan"), lat=lat, lon=lon, fix=True))
    assert rec.point_count == 1


def test_elapsed_time_runs_from_start_to_stop():
    clock = FakeClock()
    rec = TrackRecorder(clock=clock)
    assert rec.elapsed_s == 0.0
    rec.start()
    clock.t += 12.5
    assert rec.elapsed_s == pytest.approx(12.5)
    rec.stop()
    clock.t += 30
    assert rec.elapsed_s == pytest.approx(12.5)


def test_snapshot_is_thinned_for_the_live_map():
    rec = TrackRecorder()
    rec.start()
    for i in range(1000):
        rec.on_sample(sample(i * 1.0, 0, i * 0.04))
    snap = rec.snapshot(max_points=400)
    assert len(snap) == 400
    assert snap[0] == rec.stop().points[0] and snap[-1] == rec.last_point
    assert len(rec.snapshot(max_points=5000)) == 1000


def test_samples_from_another_thread():
    rec = TrackRecorder()
    rec.start()

    def feed():
        for i in range(3000):
            rec.on_sample(sample(i * 1.0, 0, i * 0.04))

    t = threading.Thread(target=feed)
    t.start()
    while t.is_alive():                                # the GUI reads while the GPS thread writes
        rec.snapshot()
        _ = (rec.point_count, rec.distance_m, rec.last_point)
    t.join()
    assert rec.stop().length_m() == pytest.approx(2999.0, abs=0.5)


# ── projection helpers ──────────────────────────────────────────────────────

def test_trace_xy_is_anchored_at_the_first_point():
    trace = oval_trace(start_m=5.0)
    xy, proj = trace_xy(trace)
    assert proj.origin == trace.points[0]
    assert xy[0] == (0.0, 0.0)
    assert len(xy) == len(trace.points)


def test_loop_xy_starts_at_the_start_line_in_the_same_projection():
    trace = oval_trace()
    xy, _ = trace_xy(trace)
    loop = loop_xy(trace, 10.0)
    assert loop[0] == pytest.approx(point_at(xy, cumulative_lengths(xy), 10.0), abs=1e-9)
    assert cumulative_lengths(loop)[-1] == pytest.approx(PERIMETER, rel=0.01)


# ── building a track ────────────────────────────────────────────────────────

def _built(trace=None, start_s=10.0, sectors=(), **kw):
    return build_track(trace or oval_trace(), start_s, list(sectors), GATE_M, kw.pop("name", "Owal"),
                       kw.pop("track_id", "owal"), **kw)


def test_start_gate_is_square_to_the_direction_of_travel():
    track = _built(start_s=10.0)
    a, b = xy_of(track.start_finish.a), xy_of(track.start_finish.b)
    assert track.start_finish.length_m() == pytest.approx(GATE_M, abs=0.05)
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    assert mid == pytest.approx((10.0, 0.0), abs=0.05)                 # on the line, 10 m in
    assert a[1] > b[1] and a[0] == pytest.approx(b[0], abs=0.05)      # driving east: a north (left)
    assert cross((b[0] - a[0], b[1] - a[1]), (1.0, 0.0)) > 0


def test_track_length_and_centre_line():
    track = _built()
    assert isinstance(track, Track)
    assert track.length_m == pytest.approx(PERIMETER, rel=0.02)
    assert 3 <= len(track.centerline) <= 1500
    assert distance_m(track.centerline[0], track.centerline[-1]) <= 2.0
    assert xy_of(track.centerline[0]) == pytest.approx((10.0, 0.0), abs=0.05)
    # every recorded point stays within the simplification tolerance of the line
    line = [xy_of(p) for p in track.centerline]
    cum = cumulative_lengths(line)
    worst = max(project(line, cum, oval_xy(s))[1] for s in range(15, int(PERIMETER), 7))
    assert worst <= 1.05


def test_sector_gates_at_the_given_distances():
    offsets = [200.0, 500.0, 800.0]
    track = _built(start_s=10.0, sectors=offsets)
    assert track.sector_count() == 4
    for gate, off in zip(track.sectors, offsets):
        assert distance_m(gate.midpoint(), PROJ.to_latlon(oval_xy(10.0 + off))) < 1.0
        assert gate.length_m() == pytest.approx(GATE_M, abs=0.05)
    a, b = xy_of(track.sectors[1].a), xy_of(track.sectors[1].b)      # on the top straight, westwards
    assert cross((b[0] - a[0], b[1] - a[1]), (-1.0, 0.0)) > 0


def test_the_other_fields():
    track = _built(name="  Owal Bednary ", track_id="owal-bednary", width_m=11.0, created_at=1_791_370_000.0)
    assert (track.id, track.name, track.width_m, track.created_at, track.source) == \
        ("owal-bednary", "Owal Bednary", 11.0, 1_791_370_000.0, "recorded")
    assert _built().created_at > 1_700_000_000                         # now, when not given


def test_a_lap_and_a_bit_ends_at_the_second_crossing():
    trace = oval_trace(length_m=1.3 * PERIMETER)
    track = _built(trace, start_s=50.0)
    assert track.length_m == pytest.approx(PERIMETER, rel=0.01)
    end = xy_of(track.centerline[-1])
    assert end == pytest.approx((50.0, 0.0), abs=1.5)


def test_start_line_after_the_overlap_wraps_without_counting_it_twice():
    # 1.3 laps recorded, start line placed where the track was driven only
    # once: the loop wraps to the beginning of the recording, and the part
    # driven twice is used once.
    trace = oval_trace(length_m=1.3 * PERIMETER)
    start_s = 0.6 * PERIMETER
    track = _built(trace, start_s=start_s, sectors=[300.0])
    assert track.length_m == pytest.approx(PERIMETER, rel=0.01)
    assert distance_m(track.sectors[0].midpoint(), PROJ.to_latlon(oval_xy(start_s + 300.0))) < 1.0


def test_one_lap_recording_wraps_around():
    trace = oval_trace(start_m=400.0)                    # recording started on the bend
    track = _built(trace, start_s=600.0, sectors=[100.0, 700.0])
    assert track.length_m == pytest.approx(PERIMETER, rel=0.02)
    assert distance_m(track.sectors[1].midpoint(), PROJ.to_latlon(oval_xy(400.0 + 600.0 + 700.0))) < 1.0


def test_long_wiggly_trace_is_simplified_to_at_most_1500_points():
    # a 5 km loop whose line wiggles ±3 m every 6 m — more detail than a 1 m
    # simplification can drop, so the tolerance has to grow
    r = 800.0
    n = int(2 * math.pi * r)
    xy = []
    for i in range(n + 1):
        ang = 2 * math.pi * i / n
        rr = r + 3.0 * math.sin(2 * math.pi * i / 6.0)
        xy.append((rr * math.sin(ang), rr * math.cos(ang) - r))
    assert len(simplify(xy, 1.0)) > 1500
    trace = RecordedTrace(tuple(PROJ.to_latlon(p) for p in xy), tuple(i * 0.04 for i in range(n + 1)))
    track = build_track(trace, 20.0, [], GATE_M, "Duży", "duzy")
    assert 1000 < len(track.centerline) <= 1500


def test_too_short_a_drive():
    trace = oval_trace(length_m=150.0)
    with pytest.raises(TrackError, match="Za krótki przejazd"):
        _built(trace, start_s=10.0)
    with pytest.raises(TrackError, match="Za krótki przejazd"):
        loop_xy(trace, 10.0)
    with pytest.raises(TrackError, match="Za krótki przejazd"):
        _built(RecordedTrace((), ()), start_s=0.0)
    assert MIN_TRACE_M == 200.0


@pytest.mark.parametrize("offsets, words", [
    ([300.0, 200.0], "po kolei"),
    ([300.0, 300.0], "po kolei"),
    ([300.0, 310.0], "20 m"),
    ([10.0], "20 m"),
    ([PERIMETER - 10.0], "20 m"),
    ([100.0, 200.0, 300.0, 400.0, 500.0], "4"),
    ([-50.0], "20 m"),
])
def test_bad_sector_positions(offsets, words):
    with pytest.raises(TrackError, match=words):
        _built(start_s=10.0, sectors=offsets)


def test_start_position_is_clamped_to_the_trace():
    beyond = _built(start_s=5000.0)                     # past the end: at the last point
    last = oval_trace().points[-1]
    assert distance_m(beyond.start_finish.midpoint(), last) < 0.01
    assert xy_of(_built(start_s=-30.0).centerline[0]) == pytest.approx((0.0, 0.0), abs=0.01)
    with pytest.raises(TrackError):
        _built(start_s=float("nan"))


def test_invalid_result_is_refused():
    with pytest.raises(TrackError):
        _built(name="   ")
    with pytest.raises(TrackError):
        build_track(oval_trace(), 10.0, [], 1.0, "Owal", "owal")            # gate too short
