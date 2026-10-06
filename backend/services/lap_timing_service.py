"""
LapTimingService — GPS-based lap and sector timing.

Algorithm
─────────
  Each timing "line" (start/finish, sector-1, sector-2) is defined by
  a centre coordinate, a heading (degrees), and a width (metres).

  On every GPS update (prev_pt → curr_pt):
    1. Convert to local flat-Earth Cartesian (east_m, north_m)
    2. Construct line segment from centre ± half-width perpendicular to heading
    3. 2-D parametric segment intersection test
    4. Cooldown check (15 s default)
    5. Approach-side check (car must come from the "forward" side)
    6. GPS quality gate (fix required)
    7. HDOP gate (crossing ignored when HDOP > threshold)

Timing state machine
────────────────────
  start crossed → begin lap / complete previous lap
  sector-1 crossed → record S1 time
  sector-2 crossed → record S2 time
  Invalid lap: any sector missed is marked explicitly

Bus events published
────────────────────
  event/lap_completed   {lap_num, lap_time, s1, s2, s3, valid, driver}
  event/sector_crossed  {sector: 1|2, sector_time}
  event/crossing_debug  {line: "start"|"s1"|"s2", lat, lon, ts}

Bus sensor topics published
───────────────────────────
  sensor/gps_lap_distance      float  metres — cumulative distance this lap
  sensor/gps_session_distance  float  metres — cumulative distance this session
  sensor/gps_delta_best        float  seconds ahead/behind best lap (+ve = behind)
  sensor/gps_predicted_time    float  seconds — predicted final lap time
  sensor/gps_track_progress    float  0.0–1.0 fraction through lap
"""

import math
import threading
import time
from typing import Optional

from backend.services.telemetry_bus import TelemetryBus
from backend.services.track_profile_service import TrackProfileService

# Reject GPS steps that imply a higher speed than this (m/s) as spikes. Gating
# on implied speed rather than absolute distance preserves legitimate distance
# accumulated across a multi-second GPS dropout. 120 m/s ≈ 432 km/h.
_MAX_PLAUSIBLE_SPEED_MS = 120.0


# ── Geometry helpers ─────────────────────────────────────────────────────────

def _gps_to_local(lat: float, lon: float,
                  origin_lat: float, origin_lon: float) -> tuple[float, float]:
    """
    Convert (lat, lon) to local (east_m, north_m) relative to origin.
    Flat-Earth approximation; valid within ~1 km.
    """
    north_m = (lat - origin_lat) * 111_320.0
    east_m  = (lon - origin_lon) * 111_320.0 * math.cos(math.radians(origin_lat))
    return east_m, north_m


def _segments_intersect(
    p0: tuple[float, float], p1: tuple[float, float],
    q0: tuple[float, float], q1: tuple[float, float],
) -> tuple[bool, float, float]:
    """
    Parametric 2-D segment intersection.
    Returns (intersects, t, u) where t∈[0,1] along p0→p1 and u∈[0,1] along q0→q1.
    """
    dx_p = p1[0] - p0[0]
    dy_p = p1[1] - p0[1]
    dx_q = q1[0] - q0[0]
    dy_q = q1[1] - q0[1]
    denom = dx_p * dy_q - dy_p * dx_q
    if abs(denom) < 1e-12:
        return False, 0.0, 0.0  # parallel
    dx_pq = q0[0] - p0[0]
    dy_pq = q0[1] - p0[1]
    t = (dx_pq * dy_q - dy_pq * dx_q) / denom
    u = (dx_pq * dy_p - dy_pq * dx_p) / denom
    return (0.0 <= t <= 1.0 and 0.0 <= u <= 1.0), t, u


def _line_endpoints(
    center_lat: float, center_lon: float,
    heading_deg: float, width_m: float,
    origin_lat: float, origin_lon: float,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
    """
    Return (center_local, endpoint_A, endpoint_B) in local Cartesian coords.
    The line segment runs perpendicular to heading_deg.

    Compass convention: heading 0°=North, 90°=East, increasing clockwise — the
    same convention the GPS course (AT+CGNSSINFO) and the QML map editors use.
    The width spans the direction (heading+90), expressed in (east, north).
    """
    cx, cy = _gps_to_local(center_lat, center_lon, origin_lat, origin_lon)
    line_dir = math.radians(heading_deg + 90.0)
    half_w = width_m / 2.0
    dx_east  = math.sin(line_dir) * half_w   # east component
    dy_north = math.cos(line_dir) * half_w   # north component
    la = (cx - dx_east, cy - dy_north)
    lb = (cx + dx_east, cy + dy_north)
    return (cx, cy), la, lb


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres between two GPS coordinates."""
    R = 6_371_000.0
    φ1, φ2 = math.radians(lat1), math.radians(lat2)
    dφ = math.radians(lat2 - lat1)
    dλ = math.radians(lon2 - lon1)
    a = math.sin(dφ / 2) ** 2 + math.cos(φ1) * math.cos(φ2) * math.sin(dλ / 2) ** 2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _interpolate_trace(
    trace: list[tuple[float, float]], target_dist: float
) -> Optional[float]:
    """
    Given a list of (elapsed_secs, cumulative_dist_m) from the best lap,
    return the elapsed time at target_dist via linear interpolation.
    """
    if not trace:
        return None
    if target_dist <= trace[0][1]:
        return trace[0][0]
    if target_dist >= trace[-1][1]:
        return trace[-1][0]
    lo, hi = 0, len(trace) - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if trace[mid][1] <= target_dist:
            lo = mid
        else:
            hi = mid
    d0, d1 = trace[lo][1], trace[hi][1]
    t0, t1 = trace[lo][0], trace[hi][0]
    if d1 == d0:
        return t0
    frac = (target_dist - d0) / (d1 - d0)
    return t0 + frac * (t1 - t0)


# ── LapTimingService ──────────────────────────────────────────────────────────

class LapTimingService:

    def __init__(
        self,
        bus: TelemetryBus,
        track_profile_service: TrackProfileService,
        min_lap_time:       float = 10.0,
        crossing_cooldown:  float = 15.0,
        quality_threshold:  int   = 1,
        hdop_threshold:     float = 3.0,
    ):
        self._bus                  = bus
        self._track_svc            = track_profile_service
        self._min_lap_time         = min_lap_time
        self._crossing_cooldown    = crossing_cooldown
        self._quality_threshold    = quality_threshold
        self._hdop_threshold       = hdop_threshold

        self._lock                 = threading.RLock()
        self._running              = False

        # ── GPS state ────────────────────────────────────────────────────────
        self._curr_lat: Optional[float] = None
        self._curr_lon: Optional[float] = None
        self._prev_lat: Optional[float] = None
        self._prev_lon: Optional[float] = None
        self._gps_fix              = False
        self._gps_quality          = 0
        self._gps_hdop             = 0.0
        self._lat_updated          = False
        self._lon_updated          = False

        # ── Timing state ─────────────────────────────────────────────────────
        self._lap_start_ts:    Optional[float] = None
        self._s1_ts:           Optional[float] = None
        self._s2_ts:           Optional[float] = None
        self._lap_count        = 0
        self._last_lap_time    = 0.0
        self._best_lap_time    = 0.0

        # ── Distance & metrics state ─────────────────────────────────────────
        self._lap_distance_m:      float = 0.0
        self._session_distance_m:  float = 0.0
        self._last_step_ts:        Optional[float] = None
        # Best-lap distance trace: [(elapsed_secs, cumulative_dist_m), ...]
        self._best_lap_trace:      list[tuple[float, float]] = []
        self._best_lap_total_dist: float = 0.0
        # Current lap trace being built
        self._curr_lap_trace:      list[tuple[float, float]] = []

        # ── Anti-false-trigger state ─────────────────────────────────────────
        self._last_trigger: dict[str, float] = {"start": 0.0, "s1": 0.0, "s2": 0.0}
        self._armed: dict[str, bool] = {"start": False, "s1": False, "s2": False}

    # ── Public API ────────────────────────────────────────────────────────────

    def start(self) -> None:
        self._running = True
        self._bus.subscribe("sensor/gps_latitude",       self._on_lat)
        self._bus.subscribe("sensor/gps_longitude",      self._on_lon)
        self._bus.subscribe("event/gps_fix",             self._on_fix)
        self._bus.subscribe("event/track_profile_loaded", self._on_track_loaded)
        self._bus.subscribe("event/replay_started",        self._on_replay_started)
        print("[LapTimingService] started")

    def stop(self) -> None:
        self._running = False

    @property
    def lap_count(self) -> int:
        return self._lap_count

    @property
    def last_lap_time(self) -> float:
        return self._last_lap_time

    @property
    def best_lap_time(self) -> float:
        return self._best_lap_time

    def current_lap_elapsed(self) -> float:
        with self._lock:
            if self._lap_start_ts is None:
                return 0.0
            return time.monotonic() - self._lap_start_ts

    # ── Manual force triggers (bypass quality gate — for testing) ─────────────

    def force_start_finish(self) -> None:
        with self._lock:
            lat = self._curr_lat
            lon = self._curr_lon
        self._on_start_crossed(time.monotonic(), lat, lon)

    def force_sector1(self) -> None:
        with self._lock:
            lat = self._curr_lat
            lon = self._curr_lon
        self._on_sector1_crossed(time.monotonic(), lat, lon)

    def force_sector2(self) -> None:
        with self._lock:
            lat = self._curr_lat
            lon = self._curr_lon
        self._on_sector2_crossed(time.monotonic(), lat, lon)

    # ── Bus callbacks (any thread) ────────────────────────────────────────────

    def _on_lat(self, topic: str, data) -> None:
        if not self._running:
            return
        try:
            val = float(data)
        except (TypeError, ValueError):
            return
        with self._lock:
            self._curr_lat  = val
            self._lat_updated = True
            self._maybe_process()

    def _on_lon(self, topic: str, data) -> None:
        if not self._running:
            return
        try:
            val = float(data)
        except (TypeError, ValueError):
            return
        with self._lock:
            self._curr_lon  = val
            self._lon_updated = True
            self._maybe_process()

    def _on_fix(self, topic: str, data) -> None:
        if not isinstance(data, dict):
            return
        with self._lock:
            self._gps_fix     = bool(data.get("fix", False))
            self._gps_quality = int(data.get("quality", 0))
            self._gps_hdop    = float(data.get("hdop", 0.0))

    def _on_track_loaded(self, topic: str, data) -> None:
        # Reset crossing state when a new track is loaded
        with self._lock:
            self._armed = {k: False for k in self._armed}
            self._last_trigger = {k: 0.0 for k in self._last_trigger}

    def _on_replay_started(self, topic: str, data) -> None:
        # Isolate each replay run: clear positions, lap/sector state, distances
        # and best-lap references so the previous (live or replayed) session
        # doesn't pollute lap numbering, distance or delta metrics.
        self.reset()

    def reset(self) -> None:
        """Clear all GPS and timing state (used between sessions / replays)."""
        with self._lock:
            self._curr_lat = self._curr_lon = None
            self._prev_lat = self._prev_lon = None
            self._lat_updated = self._lon_updated = False
            self._lap_start_ts = None
            self._s1_ts = None
            self._s2_ts = None
            self._lap_count = 0
            self._last_lap_time = 0.0
            self._best_lap_time = 0.0
            self._lap_distance_m = 0.0
            self._session_distance_m = 0.0
            self._last_step_ts = None
            self._best_lap_trace = []
            self._best_lap_total_dist = 0.0
            self._curr_lap_trace = []
            self._armed = {k: False for k in self._armed}
            self._last_trigger = {k: 0.0 for k in self._last_trigger}

    # ── Core logic ────────────────────────────────────────────────────────────

    def _maybe_process(self) -> None:
        """Called under self._lock. Process one GPS step when both coords updated."""
        if not (self._lat_updated and self._lon_updated):
            return
        self._lat_updated = False
        self._lon_updated = False

        lat = self._curr_lat
        lon = self._curr_lon
        if lat is None or lon is None:
            return

        prev_lat = self._prev_lat
        prev_lon = self._prev_lon
        self._prev_lat = lat
        self._prev_lon = lon

        if prev_lat is None or prev_lon is None:
            return  # need two points for a step

        # ── Distance tracking ─────────────────────────────────────────────────
        # All lap/sector timing uses time.monotonic() (durations only, never a
        # stored wall-clock instant) so an NTP/GPS clock step on the RTC-less Pi
        # can't produce a bogus or negative lap time mid-session.
        now_ts = time.monotonic()
        step_m = _haversine(prev_lat, prev_lon, lat, lon)
        dt     = (now_ts - self._last_step_ts) if self._last_step_ts else 1.0
        self._last_step_ts = now_ts
        # Reject implausible jumps (GPS spikes) by implied speed, not a fixed
        # distance, so distance over a dropout gap isn't silently lost.
        if dt > 0.0 and (step_m / dt) <= _MAX_PLAUSIBLE_SPEED_MS:
            self._lap_distance_m     += step_m
            self._session_distance_m += step_m

        self._bus.publish("sensor/gps_lap_distance",     self._lap_distance_m)
        self._bus.publish("sensor/gps_session_distance", self._session_distance_m)

        # ── Lap metrics (only when a lap is in progress) ──────────────────────
        if self._lap_start_ts is not None:
            elapsed = time.monotonic() - self._lap_start_ts
            self._curr_lap_trace.append((elapsed, self._lap_distance_m))

            delta = self._compute_delta_to_best(elapsed, self._lap_distance_m)
            if delta is not None:
                self._bus.publish("sensor/gps_delta_best", delta)

            predicted = self._compute_predicted_time(elapsed, self._lap_distance_m)
            if predicted is not None:
                self._bus.publish("sensor/gps_predicted_time", predicted)

            progress = self._compute_track_progress(self._lap_distance_m)
            self._bus.publish("sensor/gps_track_progress", progress)

        self._check_crossings(prev_lat, prev_lon, lat, lon)

    def _check_crossings(
        self,
        prev_lat: float, prev_lon: float,
        curr_lat: float, curr_lon: float,
    ) -> None:
        """Check all three lines for crossing. Called under self._lock."""
        profile = self._track_svc.active_profile
        if profile is None:
            return

        now = time.monotonic()
        lines = [
            ("start",
             profile.get("start_lat", 0.0),   profile.get("start_lon", 0.0),
             profile.get("start_heading", 90.0), profile.get("start_width", 50.0)),
            ("s1",
             profile.get("sector1_lat", 0.0),  profile.get("sector1_lon", 0.0),
             profile.get("sector1_heading", 90.0), profile.get("sector1_width", 50.0)),
            ("s2",
             profile.get("sector2_lat", 0.0),  profile.get("sector2_lon", 0.0),
             profile.get("sector2_heading", 90.0), profile.get("sector2_width", 50.0)),
        ]

        for name, c_lat, c_lon, hdg, width in lines:
            if c_lat == 0.0 and c_lon == 0.0:
                continue  # line not configured
            triggered = self._check_line(
                name, c_lat, c_lon, hdg, width,
                prev_lat, prev_lon, curr_lat, curr_lon, now,
            )
            if triggered:
                if name == "start":
                    self._on_start_crossed(now, curr_lat, curr_lon)
                elif name == "s1":
                    self._on_sector1_crossed(now, curr_lat, curr_lon)
                elif name == "s2":
                    self._on_sector2_crossed(now, curr_lat, curr_lon)

    def _check_line(
        self,
        name:       str,
        c_lat:      float, c_lon:   float,
        hdg:        float, width:   float,
        prev_lat:   float, prev_lon: float,
        curr_lat:   float, curr_lon: float,
        now:        float,
    ) -> bool:
        """
        Returns True if the GPS path prev→curr crosses the line and all
        guards pass (cooldown, approach side, GPS quality, HDOP).
        """
        # GPS quality gate
        if not self._gps_fix or self._gps_quality < self._quality_threshold:
            return False

        # HDOP gate — only when we have a real HDOP reading.
        #   0.0  → no data yet (live fix before first HDOP sample)
        #   >=50 → sentinel/garbage (e.g. CGPSINFO fallback firmware has no HDOP
        #          field and reports 99.9). Gating on that would block every
        #          crossing forever, so treat it as "unknown" and don't gate.
        if 0.0 < self._gps_hdop < 50.0 and self._gps_hdop > self._hdop_threshold:
            return False

        # Cooldown
        if now - self._last_trigger[name] < self._crossing_cooldown:
            return False

        # Segment intersection (flat-Earth local coords with prev as origin)
        _, la, lb = _line_endpoints(c_lat, c_lon, hdg, width, prev_lat, prev_lon)
        p0 = (0.0, 0.0)
        p1 = _gps_to_local(curr_lat, curr_lon, prev_lat, prev_lon)
        crossed, _t, _u = _segments_intersect(p0, p1, la, lb)
        if not crossed:
            # Update arming state: check if car is on the correct approach side
            # (> 10 m from line centre so we don't arm while straddling it)
            cx, cy = _gps_to_local(c_lat, c_lon, prev_lat, prev_lon)
            dist = math.hypot(cx, cy)
            if dist > 10.0:
                normal_rad = math.radians(hdg)
                # Heading direction (= line normal) in (east, north), compass
                # convention to match _line_endpoints and the GPS course.
                nx, ny = math.sin(normal_rad), math.cos(normal_rad)
                side = (cx * nx + cy * ny)
                # side > 0 → line centre lies ahead along the heading direction
                # (car approaching from behind) → arm the line.
                self._armed[name] = side > 0.0
            return False

        # Approach-side check: car must have been armed on the correct side
        if not self._armed[name]:
            return False

        # All guards passed
        self._last_trigger[name] = now
        self._armed[name] = False  # re-arm after cooldown
        return True

    # ── Lap metrics computation ───────────────────────────────────────────────

    def _compute_delta_to_best(
        self, curr_elapsed: float, curr_dist: float
    ) -> Optional[float]:
        """Seconds ahead/behind best lap at same distance. +ve = behind, -ve = ahead."""
        if not self._best_lap_trace or curr_dist <= 0:
            return None
        best_elapsed = _interpolate_trace(self._best_lap_trace, curr_dist)
        if best_elapsed is None:
            return None
        return curr_elapsed - best_elapsed

    def _compute_predicted_time(
        self, curr_elapsed: float, curr_dist: float
    ) -> Optional[float]:
        """Extrapolate final lap time from current pace vs best lap total distance."""
        if self._best_lap_total_dist <= 0 or curr_dist <= 0:
            return None
        progress = curr_dist / self._best_lap_total_dist
        if progress <= 0.05:
            return None  # too early to predict
        return curr_elapsed / progress

    def _compute_track_progress(self, curr_dist: float) -> float:
        """Fractional progress 0.0→1.0 through the lap (based on best lap distance)."""
        if self._best_lap_total_dist <= 0:
            return 0.0
        return min(1.0, curr_dist / self._best_lap_total_dist)

    # ── Timing events ─────────────────────────────────────────────────────────

    def _on_start_crossed(self, ts: float, lat, lon) -> None:
        if lat is not None and lon is not None:
            self._bus.publish("event/crossing_debug", {
                "line": "start", "lat": lat, "lon": lon, "ts": ts,
            })

        if self._lap_start_ts is not None:
            lap_time = ts - self._lap_start_ts
            if lap_time < self._min_lap_time:
                # Spurious re-cross (bounce, or a force-trigger faster than the
                # cooldown). Ignore it and keep the current lap running rather
                # than silently discarding the lap in progress.
                return
            if lap_time >= self._min_lap_time:
                s1 = (self._s1_ts - self._lap_start_ts) if self._s1_ts else None
                s2 = (self._s2_ts - self._s1_ts)        if (self._s1_ts and self._s2_ts) else None
                s3 = (ts - self._s2_ts)                  if self._s2_ts else None
                valid = s1 is not None and s2 is not None and s3 is not None
                self._lap_count += 1
                self._last_lap_time = lap_time
                is_best = (self._best_lap_time == 0.0 or lap_time < self._best_lap_time)
                if is_best:
                    self._best_lap_time = lap_time
                    # Reference distance for progress/predicted comes from the
                    # best lap regardless of sector validity, so those metrics
                    # work after the first completed lap.
                    self._best_lap_total_dist = self._lap_distance_m
                    # The delta-to-best trace needs sector-valid laps only.
                    if valid and self._curr_lap_trace:
                        self._best_lap_trace = list(self._curr_lap_trace)
                self._bus.publish("event/lap_completed", {
                    "lap_num":       self._lap_count,
                    "lap_time":      lap_time,
                    "s1":            s1,
                    "s2":            s2,
                    "s3":            s3,
                    "valid":         valid,
                    "best_lap_time": self._best_lap_time,
                })
                print(f"[LapTimingService] lap {self._lap_count}: {lap_time:.2f}s  valid={valid}")

        # Start new lap — reset per-lap state
        self._lap_start_ts   = ts
        self._s1_ts          = None
        self._s2_ts          = None
        self._lap_distance_m = 0.0
        self._curr_lap_trace = []

    def _on_sector1_crossed(self, ts: float, lat: float, lon: float) -> None:
        if self._lap_start_ts is None or self._s1_ts is not None:
            return  # lap not started or already crossed S1
        self._s1_ts = ts
        s1_time = ts - self._lap_start_ts
        self._bus.publish("event/sector_crossed", {"sector": 1, "sector_time": s1_time})
        if lat is not None and lon is not None:
            self._bus.publish("event/crossing_debug", {
                "line": "s1", "lat": lat, "lon": lon, "ts": ts,
            })

    def _on_sector2_crossed(self, ts: float, lat: float, lon: float) -> None:
        if self._s1_ts is None or self._s2_ts is not None:
            return  # S1 not crossed yet, or already crossed S2
        self._s2_ts = ts
        s2_time = ts - self._s1_ts
        self._bus.publish("event/sector_crossed", {"sector": 2, "sector_time": s2_time})
        if lat is not None and lon is not None:
            self._bus.publish("event/crossing_debug", {
                "line": "s2", "lat": lat, "lon": lon, "ts": ts,
            })
