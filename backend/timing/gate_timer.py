"""
GateLapTimer — laps and sectors from GPS samples crossing the track's gates
(docs/superpowers/specs/2026-10-07-menu-glowne-design.md §2.3).

Each step between two fixes is a segment in the track's flat metres; a gate
is crossed when that segment meets it going forward (cross(b − a, motion) > 0
— reversing out of the pits over the line is not a lap). The crossing time is
interpolated along the step, so a 25 Hz receiver times a lap to a few
milliseconds, and a sparse or briefly interrupted one still does.

Rules, in sample time (GpsSample.t) only — never the wall clock, so a lap is
timed by the receiver's clock and the tests are exact:
  • no step across a hole longer than max_gap_s (positions without a fix are
    skipped; a shorter dropout is bridged by one straight step);
  • a gate crossed again within gate_cooldown_s of its last counted crossing
    is GPS jitter, not a crossing;
  • the first start/finish crossing starts lap 1; the next one at least
    min_lap_s later ends it and starts the next; a sooner one is a bounce;
  • a sector gate counts once per lap, after the lap started, and only while
    no later gate of that lap has been crossed; a missed gate leaves its
    sectors None and the lap invalid (still timed, and still able to be the
    best — a missed sector gate doesn't make the lap time wrong);
  • a lap whose start/finish crossing may have been missed is UNCERTAIN: the
    straight step over a hole crosses the start/finish line, a sector gate is
    crossed a second time in the same lap, or the lap ran more than 1.5 track
    lengths. It is reported invalid and is never the best lap nor the delta
    reference (otherwise a dropout on the line would post a double lap as
    "best" until a real one was driven);
  • several gates in one step are taken in the order they were crossed.

Thread-safety: on_sample runs on the GPS thread, arm/disarm on the GUI
thread; one lock covers the state and the sink calls, so a lap is never
reported to a sink that has been reset since. Sinks run on the GPS thread
with that lock held: they must be quick and must not wait for the GUI thread.
"""
import math
import threading
from typing import Optional

from backend.gps.motion import plausible_step
from backend.gps.sample import GpsSample
from backend.timing.base import LapResult, TimingSink, TimingSinks
from backend.timing.delta import LapProgress
from backend.tracks import geo
from backend.tracks.geo import XY, LocalProjection
from backend.tracks.model import Track

PROGRESS_EVERY_S = 0.1                 # sink.progress() at most 10 times per second
TRUST_AFTER_REJECTS = 3                # bad fixes in a row after which the last good one is the odd one out


class GateLapTimer:
    def __init__(self, min_lap_s: float = 10.0, gate_cooldown_s: float = 15.0,
                 max_gap_s: float = 1.0):
        self._min_lap = min_lap_s
        self._cooldown = gate_cooldown_s
        self._max_gap = max_gap_s
        self._lock = threading.RLock()
        self._track: Optional[Track] = None
        self._sink: Optional[TimingSinks] = None
        self._proj: Optional[LocalProjection] = None
        self._gates: list[tuple[XY, XY]] = []    # start/finish first, then the sector gates
        self._progress: Optional[LapProgress] = None
        self._generation = 0                     # bumped by arm/disarm: stale work stops
        self._clear()

    # ── LapTimer ─────────────────────────────────────────────────────────────

    @property
    def armed(self) -> bool:
        with self._lock:
            return self._track is not None

    def arm(self, track: Track, sink: TimingSink) -> None:
        """Start timing `track` from a clean slate (lap 1 starts at the next
        start/finish crossing). Armed already → the old sink is let go first."""
        with self._lock:
            self.disarm()
            self._generation += 1
            proj = LocalProjection(track.start_finish.midpoint())
            self._track = track
            self._sink = TimingSinks([sink])     # a sink that raises can't break the timer
            self._proj = proj
            self._gates = [(proj.to_xy(g.a), proj.to_xy(g.b)) for g in (track.start_finish, *track.sectors)]
            self._progress = LapProgress(track, proj)
            self._clear()
            self._sink.reset(track)

    def disarm(self) -> None:
        with self._lock:
            if self._track is None:
                return
            sink = self._sink
            self._generation += 1
            self._track = self._sink = self._proj = self._progress = None
            self._gates = []
            self._clear()
            sink.reset(None)

    def on_sample(self, sample: GpsSample) -> None:
        with self._lock:
            if self._track is None or not sample.fix:
                return
            xy = self._proj.to_xy((sample.lat, sample.lon))
            prev = self._prev
            if prev is None:
                self._prev = (sample.t, xy)
                return
            events: list[tuple] = []
            t0, p0 = prev
            dt = sample.t - t0
            if dt > 0.0 and not plausible_step(math.dist(p0, xy), dt):
                # Farther than a car gets in dt: a bad fix, dropped — its
                # straight steps could cross a gate the car never reached.
                # When fixes keep disagreeing with the last one, that one was
                # the bad fix: carry on from here (as after a short hole).
                self._rejected += 1
                if self._rejected < TRUST_AFTER_REJECTS:
                    return
                self._rejected = 0
                self._prev = (sample.t, xy)
                self._on_position(sample.t, xy, events)
                self._emit(events)
                return
            self._rejected = 0
            self._prev = (sample.t, xy)
            if 0.0 < dt <= self._max_gap:
                for k, gate in self._crossings(p0, xy):
                    point = (p0[0] + k * (xy[0] - p0[0]), p0[1] + k * (xy[1] - p0[1]))
                    self._on_gate(gate, t0 + k * dt, point, events)
            elif dt > self._max_gap and self._lap > 0:
                if any(gate == 0 for _, gate in self._crossings(p0, xy)):
                    self._uncertain = True           # the line was probably crossed inside the hole
            self._on_position(sample.t, xy, events)
            self._emit(events)

    # ── state machine (no sink calls: they're collected in `events`) ────────

    def _clear(self) -> None:
        self._prev: Optional[tuple[float, XY]] = None   # last fix: (t, xy)
        self._rejected = 0                               # bad fixes in a row since it
        self._last_crossing: dict[int, float] = {}       # gate -> time of its last counted crossing
        self._lap = 0                                    # lap running; 0 = waiting for the first crossing
        self._lap_start: Optional[float] = None
        self._marks: list[Optional[float]] = []          # crossing time of each sector gate, this lap
        self._uncertain = False                          # this lap may hide a missed start/finish
        self._best: Optional[float] = None
        self._next_progress: Optional[float] = None

    def _crossings(self, p0: XY, p1: XY) -> list[tuple[float, int]]:
        """(k along the step, gate index) of every forward crossing, in order."""
        motion = (p1[0] - p0[0], p1[1] - p0[1])
        hits = []
        for i, (a, b) in enumerate(self._gates):
            hit = geo.segment_intersection(p0, p1, a, b)
            if hit is not None and geo.cross((b[0] - a[0], b[1] - a[1]), motion) > 0:
                hits.append((hit[0], i))
        hits.sort()
        return hits

    def _on_gate(self, gate: int, t: float, point: XY, events: list) -> None:
        last = self._last_crossing.get(gate)
        if last is not None and t - last < self._cooldown:
            return
        counted = (self._start_finish(t, point, events) if gate == 0
                   else self._sector_gate(gate, t, events))
        if counted:
            self._last_crossing[gate] = t

    def _start_finish(self, t: float, point: XY, events: list) -> bool:
        if self._lap == 0:
            self._begin_lap(1, t, point, events)
            return True
        lap_time = t - self._lap_start
        if lap_time < self._min_lap:
            return False                                 # a bounce on the line
        last_start = self._marks[-1] if self._marks else self._lap_start
        if last_start is not None:
            events.append(("sector_completed", self._lap, len(self._marks) + 1, t - last_start, t))
        length = self._progress.length_m
        if length and self._progress.lap_distance_m > 1.5 * length:
            self._uncertain = True                       # more than one lap's worth of track
        is_best = not self._uncertain and (self._best is None or lap_time < self._best)
        if is_best:
            self._best = lap_time
        bounds = [self._lap_start, *self._marks, t]
        sectors = tuple(None if a is None or b is None else b - a for a, b in zip(bounds, bounds[1:]))
        valid = all(m is not None for m in self._marks) and not self._uncertain
        self._progress.end_lap(lap_time, is_best)
        events.append(("lap_completed", LapResult(self._lap, lap_time, sectors, valid,
                                                  self._best, self._lap_start, t, certain=not self._uncertain)))
        self._begin_lap(self._lap + 1, t, point, events)
        return True

    def _sector_gate(self, gate: int, t: float, events: list) -> bool:
        if self._lap == 0:
            return False
        if self._marks[gate - 1] is not None:
            self._uncertain = True                       # round again without a start/finish crossing
            return False
        if any(m is not None for m in self._marks[gate:]):
            return False                                 # a later gate was crossed already
        self._marks[gate - 1] = t
        start = self._lap_start if gate == 1 else self._marks[gate - 2]
        if start is not None:
            events.append(("sector_completed", self._lap, gate, t - start, t))
        return True

    def _begin_lap(self, lap: int, t: float, point: XY, events: list) -> None:
        self._lap = lap
        self._lap_start = t
        self._uncertain = False
        self._marks = [None] * len(self._track.sectors)
        self._progress.start_lap(t, point)
        events.append(("lap_started", lap, t))

    def _on_position(self, t: float, xy: XY, events: list) -> None:
        if self._lap == 0:
            return
        distance, fraction, delta = self._progress.update(t, xy)
        if self._next_progress is None or t >= self._next_progress - 1e-9:
            self._next_progress = t + PROGRESS_EVERY_S
            events.append(("progress", self._lap, distance, fraction, delta))

    def _emit(self, events: list) -> None:
        # A sink may re-arm or disarm the timer (same thread, the lock is
        # re-entrant); whatever was measured for the old arming stops there.
        sink, generation = self._sink, self._generation
        for method, *args in events:
            if self._generation != generation:
                return
            getattr(sink, method)(*args)
