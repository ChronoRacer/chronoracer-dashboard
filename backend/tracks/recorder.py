"""
Recording a track by driving it, and building the Track from the recording.

TrackRecorder listens to GPS samples (from the GpsFeed, on the receiver's
thread) between start() and stop() and keeps the line the car drove. The gate
editor then places the start/finish and the sector gates along that line, and
build_track() turns it into a Track: gates square to the direction of travel,
the centre line = one lap from the start/finish, simplified. The editor sees
the same metric frame build_track() works in, through trace_xy() and loop_xy().
(docs/superpowers/specs/2026-10-07-menu-glowne-design.md §1.6)

"Ustaw linie od nowa" (re-place the gates of a saved track) runs the same
editor on the track's centre line wrapped in a RecordedTrace.
"""
import bisect
import math
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

from backend.timing.sample import GpsSample
from backend.tracks.geo import (XY, LatLon, LocalProjection, cross, cumulative_lengths, direction_at,
                                distance_m, gate_across, point_at, polyline_length, segment_intersection,
                                simplify)
from backend.tracks.model import MAX_SECTOR_GATES, MAX_SECTORS, Gate, Track, TrackError

MIN_TRACE_M = 200.0                    # shorter than this is no track
DEFAULT_GATE_LENGTH_M = 30.0           # config.TRACK_GATE_LENGTH_M
LOOP_SEARCH_FROM_M = 50.0              # the closing crossing is looked for this far past the start line
MIN_SECTOR_SPACING_M = 20.0            # between gates, and from the start/finish at either end
SIMPLIFY_TOLERANCE_M = 1.0
CENTERLINE_MAX_POINTS = 1500            # what build_track keeps (a file may carry more)
# A step longer than this speed allows (plus slack for receive-time jitter) is
# a GPS glitch, not driving: 120 m/s ≈ 430 km/h.
_MAX_SPEED_MS = 120.0
_JUMP_SLACK_M = 20.0


@dataclass(frozen=True)
class RecordedTrace:
    """The driven line: positions and their sample times (increasing)."""
    points: tuple[LatLon, ...]
    times: tuple[float, ...]

    def length_m(self) -> float:
        return sum(distance_m(p, q) for p, q in zip(self.points, self.points[1:]))


class TrackRecorder:
    """GPS sample listener that records the driven line. Thread-safe: samples
    arrive on the GPS thread, the screen starts/stops and reads on the GUI
    thread. Waits for a fix — samples without one are not recorded."""

    MIN_STEP_M = 0.5                   # standing still doesn't pile up points

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._lock = threading.Lock()
        self._recording = False
        self._points: list[LatLon] = []
        self._times: list[float] = []
        self._distance = 0.0
        self._started: Optional[float] = None
        self._stopped: Optional[float] = None

    def start(self) -> None:
        """Begin a new recording (anything recorded before is dropped)."""
        with self._lock:
            self._points, self._times, self._distance = [], [], 0.0
            self._started, self._stopped = self._clock(), None
            self._recording = True

    def stop(self) -> RecordedTrace:
        with self._lock:
            if self._recording:
                self._stopped = self._clock()
            self._recording = False
            return RecordedTrace(tuple(self._points), tuple(self._times))

    def on_sample(self, s: GpsSample) -> None:
        if not s.fix or not (math.isfinite(s.t) and math.isfinite(s.lat) and math.isfinite(s.lon)
                             and abs(s.lat) <= 90.0 and abs(s.lon) <= 180.0):
            return
        p = (s.lat, s.lon)
        with self._lock:
            if not self._recording:
                return
            if self._points:
                dt = s.t - self._times[-1]
                if dt <= 0.0:                          # repeated or out-of-order sample
                    return
                step = distance_m(self._points[-1], p)
                if step < self.MIN_STEP_M or step > _MAX_SPEED_MS * dt + _JUMP_SLACK_M:
                    return
                self._distance += step
            self._points.append(p)
            self._times.append(s.t)

    @property
    def recording(self) -> bool:
        with self._lock:
            return self._recording

    @property
    def point_count(self) -> int:
        with self._lock:
            return len(self._points)

    @property
    def distance_m(self) -> float:
        with self._lock:
            return self._distance

    @property
    def elapsed_s(self) -> float:
        """Time since start(), frozen at stop(); 0 before the first start()."""
        with self._lock:
            if self._started is None:
                return 0.0
            end = self._stopped if self._stopped is not None else self._clock()
            return max(0.0, end - self._started)

    @property
    def last_point(self) -> Optional[LatLon]:
        with self._lock:
            return self._points[-1] if self._points else None

    def snapshot(self, max_points: int = 400) -> list[LatLon]:
        """The line so far for the live map: at most `max_points` points,
        evenly picked, first and last always included."""
        with self._lock:
            pts = list(self._points)
        n = len(pts)
        if n <= max_points:
            return pts
        if max_points < 2:
            return pts[-max_points:] if max_points > 0 else []
        return [pts[round(i * (n - 1) / (max_points - 1))] for i in range(max_points)]


# ── from a recording to a track ─────────────────────────────────────────────

def trace_xy(trace: RecordedTrace) -> tuple[list[XY], LocalProjection]:
    """The recording in metres (east, north) around its first point — the
    frame the gate editor and build_track() share."""
    if not trace.points:
        raise TrackError(_too_short(0.0))
    proj = LocalProjection(trace.points[0])
    return [proj.to_xy(p) for p in trace.points], proj


def loop_xy(trace: RecordedTrace, start_s: float,
            gate_length_m: float = DEFAULT_GATE_LENGTH_M) -> list[XY]:
    """One lap from the start/finish at `start_s` (metres along the trace),
    in the frame of trace_xy() — exactly the loop build_track() lays the
    sector gates on and makes the centre line from (pass it the same gate
    length). It runs from the start line back to the start line."""
    xy, cum, _ = _measured(trace)
    return _loop(xy, cum, _along(start_s, cum), gate_length_m)


def build_track(trace: RecordedTrace, start_s: float, sector_offsets_m: Sequence[float],
                gate_length_m: float, name: str, track_id: str,
                width_m: Optional[float] = None, created_at: Optional[float] = None) -> Track:
    """The Track from a recording.

    `start_s`: where the start/finish gate goes, in metres along the trace
    (clamped to it). `sector_offsets_m`: the sector gates, in metres past the
    start/finish along the lap — increasing, at most 4, each at least 20 m
    from the previous gate and from the finish. TrackError (Polish) for a
    recording shorter than 200 m, badly placed gates or an invalid result.
    """
    xy, cum, proj = _measured(trace)
    start_s = _along(start_s, cum)
    loop = _loop(xy, cum, start_s, gate_length_m)
    loop_cum = cumulative_lengths(loop)
    offsets = [float(o) for o in sector_offsets_m]
    _check_sector_offsets(offsets, loop_cum[-1])
    sectors = [gate_across(point_at(loop, loop_cum, off), direction_at(loop, loop_cum, off), gate_length_m)
               for off in offsets]
    line = [loop[i] for i in _simplified(loop)]
    track = Track(
        id=track_id,
        name=name.strip(),
        start_finish=_gate(proj, _start_gate(xy, cum, start_s, gate_length_m)),
        sectors=tuple(_gate(proj, g) for g in sectors),
        centerline=tuple(proj.to_latlon(p) for p in line),
        length_m=round(polyline_length(line, closed=True), 1),
        width_m=width_m,
        source="recorded",
        created_at=time.time() if created_at is None else created_at,
    )
    track.validate()
    return track


def _too_short(length_m: float) -> str:
    return (f"Za krótki przejazd — nagrano {length_m:.0f} m, "
            f"a tor musi mieć co najmniej {MIN_TRACE_M:.0f} m")


def _measured(trace: RecordedTrace) -> tuple[list[XY], list[float], LocalProjection]:
    xy, proj = trace_xy(trace)
    cum = cumulative_lengths(xy)
    if cum[-1] < MIN_TRACE_M:
        raise TrackError(_too_short(cum[-1]))
    return xy, cum, proj


def _along(start_s: float, cum: list[float]) -> float:
    """The start/finish position, clamped to the trace."""
    if not math.isfinite(start_s):
        raise TrackError("Zła pozycja linii start/meta")
    return min(max(float(start_s), 0.0), cum[-1])


def _start_gate(xy: list[XY], cum: list[float], start_s: float, length_m: float) -> tuple[XY, XY]:
    return gate_across(point_at(xy, cum, start_s), direction_at(xy, cum, start_s), length_m)


def _loop(xy: list[XY], cum: list[float], start_s: float, gate_length_m: float) -> list[XY]:
    """One lap: from the start line to where the trace next crosses it
    forwards (looked for from 50 m on); when the recording is a single lap
    that never comes back to the line, from the start line to the end of the
    recording and on from its beginning back to the start line."""
    a, b = _start_gate(xy, cum, start_s, gate_length_m)
    centre = point_at(xy, cum, start_s)
    loop = [centre]
    closing = _first_forward_crossing(xy, cum, a, b, start_s + LOOP_SEARCH_FROM_M, cum[-1])
    if closing is not None:
        end_s, end_point = closing
        _extend(loop, _vertices(xy, cum, start_s, end_s))
        _append(loop, end_point)
        return loop
    _extend(loop, _vertices(xy, cum, start_s, math.inf))
    # When the recording ran on past the place it started (the driver
    # stopped a little late), the wrap rejoins the beginning where it passes
    # the last recorded point, so the part driven twice is used once.
    end_a, end_b = gate_across(xy[-1], direction_at(xy, cum, cum[-1]), gate_length_m)
    rejoin = _first_forward_crossing(xy, cum, end_a, end_b, 0.0, start_s)
    if rejoin is not None:
        rejoin_s, rejoin_point = rejoin
        _append(loop, rejoin_point)
        _extend(loop, _vertices(xy, cum, rejoin_s, start_s))
    else:
        _extend(loop, _vertices(xy, cum, -math.inf, start_s))
    _append(loop, centre)
    return loop


def _first_forward_crossing(xy: list[XY], cum: list[float], a: XY, b: XY,
                            s_from: float, s_to: float) -> Optional[tuple[float, XY]]:
    """The first place in [s_from, s_to] (metres along the trace) where the
    trace crosses the line a→b forwards (cross(b − a, travel) > 0), as
    (s, point); None when it doesn't."""
    gate = (b[0] - a[0], b[1] - a[1])
    first = max(bisect.bisect_right(cum, s_from) - 1, 0)
    for i in range(first, len(xy) - 1):
        if cum[i] > s_to:
            break
        p, q = xy[i], xy[i + 1]
        move = (q[0] - p[0], q[1] - p[1])
        if cross(gate, move) <= 0.0:
            continue
        hit = segment_intersection(p, q, a, b)
        if hit is None:
            continue
        s = cum[i] + hit[0] * (cum[i + 1] - cum[i])
        if s_from <= s <= s_to:
            return s, (p[0] + hit[0] * move[0], p[1] + hit[0] * move[1])
    return None


def _vertices(xy: list[XY], cum: list[float], s_from: float, s_to: float) -> list[XY]:
    """Trace vertices strictly between two distances along it."""
    lo = bisect.bisect_right(cum, s_from)
    hi = bisect.bisect_left(cum, s_to)
    return xy[lo:hi]


def _append(points: list[XY], p: XY) -> None:
    if not points or points[-1] != p:
        points.append(p)


def _extend(points: list[XY], more: list[XY]) -> None:
    for p in more:
        _append(points, p)


def _check_sector_offsets(offsets: list[float], loop_length: float) -> None:
    if len(offsets) > MAX_SECTOR_GATES:
        raise TrackError(f"Najwyżej {MAX_SECTOR_GATES} bramki sektorów ({MAX_SECTORS} sektorów)")
    gap = MIN_SECTOR_SPACING_M
    prev = 0.0
    for i, off in enumerate(offsets, 1):
        if not math.isfinite(off):
            raise TrackError(f"Zła pozycja bramki sektora {i}")
        if i > 1 and off <= prev:
            raise TrackError("Bramki sektorów muszą iść po kolei wzdłuż toru")
        if off - prev < gap:
            where = "linii start/meta" if i == 1 else f"bramki sektora {i - 1}"
            raise TrackError(f"Bramka sektora {i} jest mniej niż {gap:.0f} m od {where}")
        if off > loop_length - gap:
            raise TrackError(f"Bramka sektora {i} jest mniej niż {gap:.0f} m przed metą")
        prev = off


def _simplified(loop: list[XY]) -> list[int]:
    """Douglas–Peucker at 1 m, coarser until the line has at most 1500
    points (a long, twisty track recorded at 25 Hz can need it)."""
    tolerance = SIMPLIFY_TOLERANCE_M
    keep = simplify(loop, tolerance)
    while len(keep) > CENTERLINE_MAX_POINTS:
        tolerance *= 2.0
        keep = simplify(loop, tolerance)
    return keep


def _gate(proj: LocalProjection, ends: tuple[XY, XY]) -> Gate:
    return Gate(proj.to_latlon(ends[0]), proj.to_latlon(ends[1]))
