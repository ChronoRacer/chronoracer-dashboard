"""
Tests for backend/timing/gate_timer.py — GateLapTimer on the synthetic
rectangle of tests/timing/timing_track.py (1200 m, start/finish + two sector gates,
counter-clockwise), samples every 0.04 s at 20 m/s unless a test says
otherwise. All timing is sample time, so every expected value is exact.
"""
import threading

import pytest

from backend.timing.gate_timer import GateLapTimer
from backend.gps.sample import GpsSample
from tests.timing.timing_track import (LAP_M, PROJ, S1_S, S2_S, SF_S, Drive, RecordingSink,
                                gate_at, rect_track, xy_at)

LAP_S = LAP_M / 20.0                          # 60 s at 20 m/s
START = 40.3                                  # off the 0.8 m sample grid: crossings fall between samples


def plain(sector_gates=(S1_S, S2_S)):
    """The test track without its centre line: the lap logic doesn't use it,
    and projecting every sample onto it is most of the cost (the progress
    tests below use the full track)."""
    return rect_track(sector_gates, centerline_step=None)


def run(samples, track=None, timer=None, sink=None):
    timer = timer or GateLapTimer()
    sink = sink or RecordingSink()
    timer.arm(track or plain(), sink)
    for sample in samples:
        timer.on_sample(sample)
    return timer, sink


def started(sink):
    return [(lap, t) for _, lap, t in sink.of("lap_started")]


# ── laps and sectors ─────────────────────────────────────────────────────────

def test_three_crossings_make_two_laps_with_sectors():
    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples())

    assert started(sink) == [(1, pytest.approx(drive.t_at(SF_S), abs=1e-6)),
                             (2, pytest.approx(drive.t_at(SF_S + LAP_M), abs=1e-6)),
                             (3, pytest.approx(drive.t_at(SF_S + 2 * LAP_M), abs=1e-6))]
    laps = sink.laps()
    assert [lap.lap_number for lap in laps] == [1, 2]
    for lap in laps:
        assert lap.lap_time == pytest.approx(LAP_S, abs=0.01)
        assert lap.sectors == pytest.approx((20.0, 15.0, 25.0), abs=1e-6)
        assert sum(lap.sectors) == pytest.approx(lap.lap_time, abs=1e-9)
        assert lap.valid is True
        assert lap.best_lap_time == pytest.approx(LAP_S, abs=0.01)
        assert lap.ended_t - lap.started_t == pytest.approx(lap.lap_time)
    assert laps[1].started_t == laps[0].ended_t


def test_sector_events_come_in_order_and_the_last_one_before_the_lap():
    drive = Drive(START).to(LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples())
    kinds = [(e[0],) + tuple(e[1:3]) if e[0] in ("lap_started", "sector") else (e[0],)
             for e in sink.timing()]
    assert kinds == [("reset",), ("lap_started", 1, pytest.approx(drive.t_at(SF_S))),
                     ("sector", 1, 1), ("sector", 1, 2), ("sector", 1, 3), ("lap",),
                     ("lap_started", 2, pytest.approx(drive.t_at(SF_S + LAP_M)))]
    times = [e[3] for e in sink.of("sector")]
    assert times == pytest.approx([20.0, 15.0, 25.0], abs=1e-6)
    assert sink.of("sector")[0][4] == pytest.approx(drive.t_at(S1_S), abs=1e-6)


def test_best_lap_is_the_minimum_so_far():
    drive = (Drive(START).to(SF_S + LAP_M, 20.0)          # lap 1: 60 s
             .to(SF_S + 2 * LAP_M, 25.0)                  # lap 2: 48 s
             .to(SF_S + 3 * LAP_M + 10, 20.0))            # lap 3: 60 s
    _, sink = run(drive.samples())
    laps = sink.laps()
    # (the speed jumps right on the line, inside one 40 ms step: a few ms off)
    assert [lap.lap_time for lap in laps] == pytest.approx([60.0, 48.0, 60.0], abs=0.01)
    assert [lap.best_lap_time for lap in laps] == pytest.approx([60.0, 48.0, 48.0], abs=0.01)
    assert laps[2].best_lap_time == laps[1].lap_time


def test_crossing_time_is_interpolated_between_sparse_samples():
    drive = Drive(START).to(LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples(dt=0.5))                    # 10 m between samples
    assert started(sink)[0][1] == pytest.approx(drive.t_at(SF_S), abs=0.005)
    lap, = sink.laps()
    assert lap.lap_time == pytest.approx(LAP_S, abs=0.005)
    assert lap.sectors == pytest.approx((20.0, 15.0, 25.0), abs=0.005)


def test_gates_crossed_in_one_step_count_in_the_order_they_were_crossed():
    """Sector gate 2 four metres before the start/finish and 10 m between
    samples: one step crosses both, and gate 2 must close sector 2 of the
    lap that is ending, not open the next one."""
    track = plain(sector_gates=(S1_S, SF_S + LAP_M - 4.0))
    drive = Drive(START).to(LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples(dt=0.5), track=track)
    lap, = sink.laps()
    assert lap.valid is True
    assert lap.sectors == pytest.approx((20.0, 39.8, 0.2), abs=0.005)


def test_lap_starts_on_the_first_start_finish_crossing_only():
    """Driving out of the pits past sector gates before the first crossing
    of the start/finish counts nothing."""
    drive = Drive(S1_S - 50).to(LAP_M + SF_S + 20, 20.0)   # passes S1 and S2 first
    _, sink = run(drive.samples())
    assert sink.of("sector") == []
    assert started(sink) == [(1, pytest.approx(drive.t_at(SF_S + LAP_M), abs=1e-6))]


def test_track_without_sector_gates_has_one_sector():
    drive = Drive(START).to(LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples(), track=plain(sector_gates=()))
    lap, = sink.laps()
    assert lap.sectors == pytest.approx((LAP_S,), abs=0.01) and lap.valid
    assert [e[1:4] for e in sink.of("sector")] == [(1, 1, pytest.approx(LAP_S, abs=0.01))]


def test_sample_exactly_on_a_gate_counts_once():
    """START = 40.0 puts samples exactly on every gate: the step ending on
    the line and the one starting there both touch it."""
    timer = GateLapTimer(gate_cooldown_s=0.0)
    drive = Drive(40.0).to(LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples(), timer=timer)
    assert [lap for lap, _ in started(sink)] == [1, 2]
    lap, = sink.laps()
    assert lap.lap_time == pytest.approx(LAP_S, abs=1e-6)
    assert lap.sectors == pytest.approx((20.0, 15.0, 25.0), abs=1e-6)
    assert [e[2] for e in sink.of("sector")] == [1, 2, 3]


# ── dropouts ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("hole", ["nofix", "missing"])
def test_half_second_dropout_on_the_start_finish_still_counts(hole):
    drive = Drive(START).to(LAP_M + SF_S + 20, 20.0)
    crossing = drive.t_at(SF_S + LAP_M)
    samples = drive.samples(holes=[(crossing - 0.25, crossing + 0.25)], hole=hole)
    _, sink = run(samples)
    lap, = sink.laps()
    assert lap.lap_time == pytest.approx(LAP_S, abs=0.01)
    assert started(sink)[1][1] == pytest.approx(crossing, abs=0.01)


@pytest.mark.parametrize("hole", ["nofix", "missing"])
def test_dropout_longer_than_max_gap_is_not_joined(hole):
    drive = Drive(START).to(LAP_M + SF_S + 100, 20.0)
    crossing = drive.t_at(SF_S + LAP_M)
    samples = drive.samples(holes=[(crossing - 1.0, crossing + 1.0)], hole=hole)
    _, sink = run(samples)
    assert sink.laps() == []
    assert [lap for lap, _ in started(sink)] == [1]


def test_positions_without_a_fix_are_never_used():
    """No-fix samples carry a zero position (the Gulf of Guinea); joining
    one to a real position would cross nothing here, but it must not even be
    tried — and must not count as the 'previous' point."""
    drive = Drive(START).to(LAP_M + SF_S + 20, 20.0)
    samples = drive.samples()
    garbage = [GpsSample(t=s.t + 0.01, lat=0.0, lon=0.0, fix=False) for s in samples[::7]]
    merged = sorted(samples + garbage, key=lambda s: s.t)
    _, sink = run(merged)
    lap, = sink.laps()
    assert lap.lap_time == pytest.approx(LAP_S, abs=1e-6)


# ── wrong way, bounces, missed gates ────────────────────────────────────────

def test_driving_backwards_through_the_gates_counts_nothing():
    drive = Drive(SF_S + 60.3).to(SF_S - 2 * LAP_M, 20.0)   # two laps the wrong way round
    _, sink = run(drive.samples())
    assert sink.timing() == [("reset", sink.events[0][1])]
    assert sink.of("progress") == []


@pytest.mark.parametrize("min_lap_s, cooldown_s", [(10.0, 0.0), (1.0, 15.0), (10.0, 15.0)])
def test_turning_back_and_recrossing_soon_is_ignored(min_lap_s, cooldown_s):
    """Over the line, 30 m on, back over it in reverse, and forward again 6 s
    after the first crossing: the bounce is no lap (min_lap_s or the gate
    cooldown stops it), and lap 1 keeps running from the first crossing."""
    drive = (Drive(START).to(SF_S + 30, 20.0).to(SF_S - 10, 10.0)
             .to(SF_S + LAP_M + 20, 20.0))
    first = drive.t_at(SF_S)
    assert drive.t_at(SF_S, nth=2) - first == pytest.approx(6.0)
    timer = GateLapTimer(min_lap_s=min_lap_s, gate_cooldown_s=cooldown_s)
    _, sink = run(drive.samples(), timer=timer)
    assert [lap for lap, _ in started(sink)] == [1, 2]
    lap, = sink.laps()
    assert lap.started_t == pytest.approx(first, abs=1e-6)
    assert lap.lap_time == pytest.approx(66.0, abs=0.01)


def test_missed_first_sector_gate():
    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    gate1_lap2 = drive.t_at(S1_S + LAP_M)
    samples = drive.samples(holes=[(gate1_lap2 - 1.0, gate1_lap2 + 1.0)])
    _, sink = run(samples)
    lap1, lap2 = sink.laps()
    assert lap1.valid is True
    assert lap2.lap_time == pytest.approx(LAP_S, abs=0.01)
    assert lap2.sectors[:2] == (None, None)
    assert lap2.sectors[2] == pytest.approx(25.0, abs=0.01)
    assert lap2.valid is False
    assert [e[1:3] for e in sink.of("sector") if e[1] == 2] == [(2, 3)]


def test_missed_last_sector_gate():
    drive = Drive(START).to(LAP_M + SF_S + 20, 20.0)
    gate2 = drive.t_at(S2_S)
    _, sink = run(drive.samples(holes=[(gate2 - 1.0, gate2 + 1.0)]))
    lap, = sink.laps()
    assert lap.sectors[0] == pytest.approx(20.0, abs=1e-6)
    assert lap.sectors[1:] == (None, None)
    assert lap.valid is False
    assert [e[2] for e in sink.of("sector")] == [1]


def test_sector_gate_after_a_later_one_is_not_counted():
    """Gates listed in the wrong order: 'gate 2' (s=500) is crossed before
    'gate 1' (s=800). Gate 1 then comes after a later gate — not counted."""
    track = plain(sector_gates=(S2_S, S1_S))
    drive = Drive(START).to(LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples(), track=track)
    lap, = sink.laps()
    assert lap.sectors[:2] == (None, None)
    assert lap.sectors[2] == pytest.approx((SF_S + LAP_M - S1_S) / 20.0, abs=1e-6)
    assert lap.valid is False
    assert [e[2] for e in sink.of("sector")] == [3]


def test_invalid_lap_can_still_be_the_best():
    drive = (Drive(START).to(SF_S + LAP_M, 20.0).to(SF_S + 2 * LAP_M + 20, 25.0))
    gate1_lap2 = drive.t_at(S1_S + LAP_M)
    _, sink = run(drive.samples(holes=[(gate1_lap2 - 1.0, gate1_lap2 + 1.0)]))
    lap1, lap2 = sink.laps()
    assert lap2.valid is False
    assert lap2.best_lap_time == pytest.approx(48.0, abs=0.01)


# ── arm / disarm ─────────────────────────────────────────────────────────────

def test_samples_before_arm_and_after_disarm_do_nothing():
    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    samples = drive.samples()
    third = len(samples) // 3
    timer, sink = GateLapTimer(), RecordingSink()
    assert timer.armed is False
    for s in samples[:third]:
        timer.on_sample(s)                       # not armed yet
    timer.arm(plain(), sink)
    assert timer.armed is True
    for s in samples[third:2 * third]:
        timer.on_sample(s)
    timer.disarm()
    assert timer.armed is False
    before = list(sink.events)
    for s in samples[2 * third:]:
        timer.on_sample(s)
    assert sink.events == before
    assert sink.events[0][0] == "reset" and sink.events[0][1] is not None
    assert sink.events[-1] == ("reset", None)
    timer.disarm()                               # twice is harmless
    assert sink.events == before


def test_arm_again_clears_the_state_and_resets_the_sink():
    drive = Drive(START).to(LAP_M + SF_S + 600, 25.0)          # a 48 s lap, then lap 2
    samples = drive.samples()
    timer, first = run(samples[: len(samples) * 3 // 4])
    assert [round(lap.lap_time) for lap in first.laps()] == [48]
    second = RecordingSink()
    track = plain(sector_gates=(S1_S,))
    timer.arm(track, second)                                  # armed again, without disarm()
    assert first.events[-1] == ("reset", None)                # the old sink is let go
    assert second.events == [("reset", track)]
    for s in Drive(START, t0=5000.0).to(LAP_M + SF_S + 20, 20.0).samples():
        timer.on_sample(s)
    laps = second.laps()
    assert [(lap.lap_number, len(lap.sectors)) for lap in laps] == [(1, 2)]
    assert laps[0].best_lap_time == pytest.approx(LAP_S, abs=0.01)   # not the old 48 s


def test_a_sink_that_disarms_the_timer_mid_lap_stops_it_cleanly():
    class Quitter(RecordingSink):
        def __init__(self, timer):
            super().__init__()
            self.timer = timer

        def lap_completed(self, result):
            super().lap_completed(result)
            self.timer.disarm()

    timer = GateLapTimer()
    sink = Quitter(timer)
    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    run(drive.samples(), timer=timer, sink=sink)
    assert [e[0] for e in sink.timing()][-2:] == ["lap", "reset"]
    assert len(sink.laps()) == 1 and timer.armed is False


def test_a_failing_sink_does_not_break_the_timer(capsys):
    class Broken(RecordingSink):
        def sector_completed(self, *args):
            raise RuntimeError("sink down")

    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples(), sink=Broken())
    assert [lap.lap_number for lap in sink.laps()] == [1, 2]
    assert "sink down" in capsys.readouterr().out


def test_arm_and_disarm_from_another_thread_while_samples_flow():
    """The GPS thread feeds samples while the GUI thread arms and disarms:
    nothing raises, and every lap reported is a whole one."""
    samples = Drive(START).to(6 * LAP_M, 40.0).samples(dt=0.04)
    timer = GateLapTimer(min_lap_s=1.0, gate_cooldown_s=1.0)
    sink = RecordingSink()
    errors = []
    done = threading.Event()

    def feed():
        try:
            for s in samples:
                timer.on_sample(s)
        except Exception as e:
            errors.append(e)
        finally:
            done.set()

    worker = threading.Thread(target=feed)
    worker.start()
    track = plain()
    while not done.is_set():
        timer.arm(track, sink)
        timer.disarm()
    worker.join()
    assert errors == []
    for lap in sink.laps():
        assert lap.lap_time == pytest.approx(LAP_M / 40.0, abs=0.01)


# ── progress ─────────────────────────────────────────────────────────────────

def _run_tagged(samples, track):
    """Run and remember the sample time at which each progress call came."""
    timer, sink = GateLapTimer(), RecordingSink()
    timer.arm(track, sink)
    tagged = []
    for s in samples:
        n = len(sink.events)
        timer.on_sample(s)
        tagged += [(s.t,) + e[1:] for e in sink.events[n:] if e[0] == "progress"]
    return sink, tagged


def test_progress_at_most_ten_times_a_second():
    drive = Drive(START).to(LAP_M + SF_S + 200, 20.0)
    _, tagged = _run_tagged(drive.samples(), rect_track())
    times = [p[0] for p in tagged]
    assert all(b - a >= 0.1 - 1e-6 for a, b in zip(times, times[1:]))
    seconds = int(times[-1] - times[0])
    assert len(times) >= 8 * seconds            # but it does keep coming


def test_progress_follows_the_lap_on_a_track_with_a_centre_line():
    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    sink, tagged = _run_tagged(drive.samples(), rect_track())
    assert tagged[0][0] >= drive.t_at(SF_S)                 # nothing before the lap starts
    lap1 = [p for p in tagged if p[1] == 1]
    lap2 = [p for p in tagged if p[1] == 2]
    for t, _, distance, fraction, delta in lap1:
        expected = (t - drive.t_at(SF_S)) * 20.0
        assert distance == pytest.approx(expected, abs=0.5)
        assert fraction == pytest.approx(distance / LAP_M)
        assert delta is None                                # no best lap yet
    assert lap1[-1][3] > 0.99
    assert all(p[4] == pytest.approx(0.0, abs=0.02) for p in lap2)


def test_progress_without_a_centre_line_has_distance_only():
    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    sink, tagged = _run_tagged(drive.samples(), rect_track(centerline_step=None))
    assert tagged
    assert all(p[3] == 0.0 and p[4] is None for p in tagged)
    lap1 = [p for p in tagged if p[1] == 1]
    t, _, distance, _, _ = lap1[-1]
    assert distance == pytest.approx((t - drive.t_at(SF_S)) * 20.0, abs=1.0)
    lap2 = [p for p in tagged if p[1] == 2]
    assert lap2[0][2] < 10.0                                # starts again from the line


def test_gate_geometry_matches_the_test_track():
    # The helpers' own sanity: the start/finish gate straddles the bottom
    # straight square to it, `a` on the driver's left (north).
    gate = gate_at(SF_S)
    a, b = PROJ.to_xy(gate.a), PROJ.to_xy(gate.b)
    assert a == pytest.approx((SF_S, 15.0), abs=1e-6) and b == pytest.approx((SF_S, -15.0), abs=1e-6)
    assert xy_at(S1_S) == (400.0, 100.0) and xy_at(S2_S) == (200.0, 200.0)


# ── a start/finish crossing that may have been missed (review 2026-10-07) ────

@pytest.mark.parametrize("hole", ["nofix", "missing"])
def test_dropout_over_the_line_makes_an_uncertain_lap_that_is_never_best(hole):
    """A 2 s hole across the lap-2 start/finish: the next crossing ends a
    'lap' of two laps' time. It must not pass as valid nor become the best;
    the following real lap does."""
    drive = Drive(START).to(3 * LAP_M + SF_S + 20, 20.0)
    second = drive.t_at(SF_S + LAP_M)
    _, sink = run(drive.samples(holes=[(second - 1.0, second + 1.0)], hole=hole))
    double, real = sink.laps()
    assert double.lap_time == pytest.approx(2 * LAP_S, abs=0.01)
    assert double.valid is False and double.best_lap_time is None and double.certain is False
    assert real.lap_time == pytest.approx(LAP_S, abs=0.01)
    assert real.valid is True and real.best_lap_time == pytest.approx(LAP_S, abs=0.01) and real.certain


def _hole_that_misses_the_line(drive):
    """From the left side 50 m before the corner to 50 m past the start/finish
    line: the straight step (0,50)→(150,0) passes 16.7 m from the line's
    centre, outside the 30 m gate, so the hole hides the crossing entirely."""
    return [(drive.t_at(LAP_M + SF_S - 150) + 0.001, drive.t_at(LAP_M + SF_S + 50) - 0.001)]


def test_second_pass_through_a_sector_gate_marks_the_lap_uncertain():
    drive = Drive(START).to(3 * LAP_M + SF_S + 20, 20.0)
    _, sink = run(drive.samples(holes=_hole_that_misses_the_line(drive)))
    double = sink.laps()[0]
    assert double.lap_time == pytest.approx(2 * LAP_S, abs=0.01)
    assert double.valid is False and double.best_lap_time is None and double.certain is False


def test_lap_longer_than_one_and_a_half_track_lengths_is_uncertain():
    """No sector gates to notice the second pass: the lap's distance along
    the centre line gives it away."""
    drive = Drive(START).to(3 * LAP_M + SF_S + 20, 20.0)
    track = rect_track(sector_gates=())
    _, sink = run(drive.samples(holes=_hole_that_misses_the_line(drive)), track=track)
    double, real = sink.laps()
    assert double.lap_time == pytest.approx(2 * LAP_S, abs=0.01)
    assert double.valid is False and double.best_lap_time is None and double.certain is False
    assert real.valid is True and real.best_lap_time == pytest.approx(LAP_S, abs=0.01) and real.certain


# ── bad fixes (review 2026-10-07) ────────────────────────────────────────────

def _with_bad_fix(samples, t, s_bad):
    """The samples with the one nearest time t moved to arc length s_bad."""
    i = min(range(len(samples)), key=lambda k: abs(samples[k].t - t))
    lat, lon = PROJ.to_latlon(xy_at(s_bad))
    samples[i] = GpsSample(t=samples[i].t, lat=lat, lon=lon, fix=True, sats=14)
    return samples


def test_one_fix_far_behind_the_car_leaves_the_lap_clean():
    """One fix 160 m behind the car in lap 2 used to add a whole lap to the
    lap's distance, so the lap came out uncertain and never the best."""
    drive = Drive(START).to(3 * LAP_M + SF_S + 20, 20.0)
    t = drive.t_at(SF_S + LAP_M + 600)
    _, sink = run(_with_bad_fix(drive.samples(), t, SF_S + LAP_M + 600 - 160))
    first, second = sink.laps()[:2]
    assert second.certain and second.valid and second.lap_time == pytest.approx(LAP_S, abs=0.01)
    assert first.certain and second.best_lap_time == pytest.approx(LAP_S, abs=0.01)


def test_a_bad_fix_across_the_line_is_not_a_lap():
    """The car 300 m before the line, one fix just past it: its straight
    steps cross the start/finish gate, but no car gets there in 0.04 s."""
    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    t = drive.t_at(LAP_M + SF_S - 300)
    _, sink = run(_with_bad_fix(drive.samples(), t, LAP_M + SF_S + 5))
    assert [lap.lap_time for lap in sink.laps()] == [pytest.approx(LAP_S, abs=0.01)] * 2


def test_when_the_first_fix_was_the_bad_one_timing_carries_on():
    """The very first fix after arming is off by 500 m: the fixes after it
    disagree with it, so after a few of them they are trusted instead."""
    drive = Drive(START).to(2 * LAP_M + SF_S + 20, 20.0)
    samples = _with_bad_fix(drive.samples(), drive.t0, START + 500)
    _, sink = run(samples)
    assert [lap.lap_time for lap in sink.laps()] == [pytest.approx(LAP_S, abs=0.01)] * 2
