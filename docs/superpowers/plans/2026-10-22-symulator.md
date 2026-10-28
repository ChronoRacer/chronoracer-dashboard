# Symulator (desk simulator + laptop panel) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A car profile "Symulator (biurko)" whose single data source is a virtual driver lapping a track, plus a browser panel (served from the Pi, opened on a laptop) that adjusts rate, lap pace, per-channel overrides and faults through a JSON API.

**Architecture:** `backend/data_sources/sim/` is a normal data source (`channels()/start()/stop()`, publishes `sensor/*` and the RaceBox GPS topics on the `TelemetryBus`) built from pure, clock-injected parts: `loop.py` (closed track geometry), `driver.py` (speed profile and position), `channels.py` (state → channel values), `overrides.py`, `faults.py`, `service.py` (the thread and the bus). `api.py` is a stdlib `ThreadingHTTPServer` wired in bootstrap because it also reads the channel registry, StateStore, Kafka stats, overlays and the session. The page `panel/index.html` only renders `/api/state` and sends changes.

**Tech Stack:** Python 3 (project venv `venv/bin/python`), stdlib `http.server`, existing `backend/tracks/geo.py` helpers, pytest. No new dependencies. Single-file vanilla-JS HTML page.

**Spec:** `docs/specs/2026-10-22-symulator-design.md` (Polish). Read it first; the plan argues from it.

## Global Constraints

- No new dependencies (`requirements.txt` unchanged).
- Nothing outside `backend/cars/sources.py`, `backend/cars/catalog.py`, `backend/app/status.py`, `backend/screens/cars.py`, `backend/app/bootstrap.py`, `backend/app/sim_wiring.py`, `config.py` may know the simulator exists. No `if car == "symulator"` anywhere else.
- The source publishes exactly the 60 sensor keys of `backend/channels/definitions.py` minus the five timing outputs `gps_lap_distance`, `gps_session_distance`, `gps_delta_best`, `gps_predicted_time`, `gps_track_progress`.
- GPS topics and payloads come from `backend.data_sources.racebox_service.bus_updates(msg)`; never hand-built.
- Rate (Hz) never changes the drive, only how often the same state is sampled. Ranges: sensor 1–2000 Hz, GPS 1–2000 Hz, lap time 20–600 s, spread 0–60 s.
- `wysłane = (manual if source == "manual" else generated) + offset + uniform(−noise, +noise)`; offset is constant, never accumulates. Manual `speed` does not move the car.
- User-facing strings (panel, API errors, menu labels) in Polish; code, identifiers and tests in English.
- Tests run with `venv/bin/python -m pytest`; none may need Qt, a display, the network or BLE.
- Commits per task on a feature branch (the worktree skill creates it); commit messages end with `Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>`.

## Review Focus

1. A track whose centre line has fewer than 3 distinct points or zero-length segments must not divide by zero or produce NaN positions; it falls back to the gate loop (test in Task 2).
2. A lap time shorter than the loop allows at `v_max` keeps speeds capped at `v_max`; the lap simply takes longer than set while the state keeps reporting the set target, never NaN or a negative scale (test in Task 3).
3. The GPS time of week (`itow_ms`) stays strictly increasing by one step per frame across a `gps_hz` change mid-run; otherwise the lap timer sees time running backwards (test in Task 7).
4. Bad API input (rate 0, rate "abc", lap time 5, unknown channel key, malformed JSON) returns 400 with a Polish message and leaves the state unchanged (test in Task 9).
5. "Zanik GPS na przejeździe przez metę" when the car is paused or standing (time to finish is infinite) starts immediately instead of never (test in Task 6).

---

## File Structure

Create:
- `cars/symulator.json` — the profile.
- `backend/data_sources/sim/__init__.py` — empty.
- `backend/data_sources/sim/loop.py` — `Loop` (closed polyline in metres with wrap-around), `loop_from_track`, `builtin_loop`.
- `backend/data_sources/sim/driver.py` — `speed_profile`, `DriverState`, `Driver`.
- `backend/data_sources/sim/channels.py` — key sets, `fast_values`, `SlowState`, `gps_message`.
- `backend/data_sources/sim/overrides.py` — `ChannelOverride`, `Overrides`.
- `backend/data_sources/sim/faults.py` — `Faults`.
- `backend/data_sources/sim/service.py` — `SimService`.
- `backend/data_sources/sim/scenarios.py` — `ScenarioStore`.
- `backend/data_sources/sim/api.py` — `SimPanelServer` (state assembly, router, HTTP).
- `backend/data_sources/sim/HELP.md` — "Jak to działa" (Polish).
- `backend/data_sources/sim/panel/index.html` — the page.
- `backend/app/sim_wiring.py` — `recording_paths`, `build_sim_panel`.
- `tests/sim/__init__.py`, `tests/sim/test_*.py` per task.

Modify:
- `backend/cars/sources.py` — `FACTORIES["sim"]`.
- `backend/cars/catalog.py` — `SOURCE_LABELS["sim"]`, `SOURCE_ROLES["sim"] = "both"`.
- `backend/app/status.py`, `backend/screens/cars.py` — role "both".
- `backend/app/bootstrap.py` — `cfg["ROOT"]`, recording paths, panel start/stop.
- `config.py` — `SIM_*` settings.
- `docs/architektura-pokladowa.md` — one paragraph + link to HELP.md.
- `.gitignore` — `obd_logs/sim/`, `.superpowers/`.

---

### Task 1: Profile, catalog labels and the "both" source role

**Files:**
- Create: `cars/symulator.json`, `tests/sim/__init__.py`, `tests/sim/test_catalog_sim.py`
- Modify: `backend/cars/catalog.py:16-30`, `backend/app/status.py:36-56`, `backend/screens/cars.py:18-25`

**Interfaces:**
- Produces: `source_role("sim") == "both"`; `AppStatus.status()` counts a fresh "both" source as OBD and as GPS; `source_state("sim", status)` returns `"dane są, fix N sat."`, `"dane są, bez fixa"` or `"brak danych"`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_catalog_sim.py
import os
from backend.cars.catalog import CarCatalog, source_role, SOURCE_LABELS
from backend.app.status import AppStatus
from backend.screens.cars import source_state
from backend.gps.sample import GpsSample

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def test_symulator_profile_is_listed_and_not_hidden():
    car = CarCatalog(ROOT).get("symulator")
    assert car is not None and not car.hidden
    assert car.name == "Symulator (biurko)" and car.sources == ("sim",)
    assert car in CarCatalog(ROOT).list()
    assert SOURCE_LABELS["sim"] == "symulacja (biurko)"
    assert source_role("sim") == "both"

def _status(fresh: bool, fix=True):
    now = 1000.0
    stamps = {"speed": now - (1.0 if fresh else 60.0), "gps_latitude": now - (1.0 if fresh else 60.0)}
    sample = GpsSample(t=1.0, lat=50.0, lon=20.0, fix=fix, sats=14)
    st = AppStatus("Symulator (biurko)", lambda: sample, lambda: stamps,
                   {"speed": "sim", "gps_latitude": "sim"}, lambda: [], clock=lambda: now)
    return st.status()

def test_both_role_counts_as_obd_and_gps():
    s = _status(fresh=True)
    assert s["obd"] is True and s["gpsFix"] is True and s["gpsSats"] == 14
    s = _status(fresh=False)
    assert s["obd"] is False and s["gpsFix"] is False

def test_source_state_for_both():
    assert source_state("sim", _status(True)) == "dane są, fix 14 sat."
    assert source_state("sim", _status(True, fix=False)) == "dane są, bez fixa"
    assert source_state("sim", _status(False)) == "brak danych"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `venv/bin/python -m pytest tests/sim/test_catalog_sim.py -v`
Expected: FAIL (no `cars/symulator.json`, `source_role("sim") == "car"`).

- [ ] **Step 3: Create `cars/symulator.json`**

`name` "Symulator (biurko)", `sources` `[{"type": "sim"}]`, `limits` = every entry of `cars/corolla_hev.json` plus `oil_pressure`, `brake_temp_*`, `tire_pressure_*` from `cars/mx5_nc.json`. No `hidden` key.

- [ ] **Step 4: Catalog: add `"sim": "symulacja (biurko)"` to `SOURCE_LABELS` and `"sim": "both"` to `SOURCE_ROLES`**

- [ ] **Step 5: `AppStatus.status()`: a source whose role is "both" counts in both `gps_on` and `obd`**

Replace the two `source_role(source) == "gps"` / `== "car"` tests with `in ("gps", "both")` / `in ("car", "both")`.

- [ ] **Step 6: `source_state`: for role "both" return `"dane są, fix N sat."` / `"dane są, bez fixa"`; keep the other branches**

- [ ] **Step 7: Run the tests and the existing status/cars tests**

Run: `venv/bin/python -m pytest tests/sim/test_catalog_sim.py tests/test_screens_cars_sessions_settings.py tests/test_car_catalog.py -v`
Expected: all PASS.

- [ ] **Step 8: Commit**

```bash
git add cars/symulator.json backend/cars/catalog.py backend/app/status.py backend/screens/cars.py tests/sim/
git commit -m "sim: car profile symulator, source role both"
```

---

### Task 2: Loop geometry

**Files:**
- Create: `backend/data_sources/sim/__init__.py`, `backend/data_sources/sim/loop.py`, `tests/sim/test_loop.py`

**Interfaces:**
- Produces:
  - `class Loop(points: Sequence[LatLon])` — closed polyline; raises `ValueError("pętla ma mniej niż 3 różne punkty")` when fewer than 3 distinct points remain after dropping consecutive duplicates. Attributes: `origin: LatLon`, `proj: LocalProjection`, `xy: list[XY]` (closed: `xy[-1] == xy[0]`), `cum: list[float]`, `latlon: tuple[LatLon, ...]` (the open ring, for the panel).
  - `Loop.length_m: float` (property), `point_at(s) -> XY`, `latlon_at(s) -> LatLon`, `direction_at(s, span_m=5.0) -> XY` (unit vector), `heading_deg_at(s) -> float` (compass, 0 = north, 90 = east), `curvature_at(s, span_m=5.0) -> float` (1/m, signed, positive = left turn), `project_s(p: LatLon) -> float` (arc length of the closest point, via `geo.project`). All wrap `s` modulo `length_m`.
  - `loop_from_track(track: Track) -> Loop` — centre line when it has ≥ 3 distinct points, else a loop through gate midpoints: start/finish midpoint, then each sector gate midpoint in order, each pair joined by a circular arc of 12 points bulging 15 % of the chord to the left of travel, closed back to the start.
  - `builtin_loop() -> Loop` — `BUILTIN_ORIGIN = (50.8130, 20.7310)`; a closed shape 2.3–2.7 km long with at least two straights ≥ 300 m and six corners, 60–120 points.

- [ ] **Step 1: Write the failing tests** (use `tests/timing_track.py` for the rectangle)

```python
# tests/sim/test_loop.py
import math, pytest
from backend.data_sources.sim.loop import Loop, loop_from_track, builtin_loop
from backend.tracks.model import Track
from tests.timing_track import rect_track, LAP_M, PROJ, xy_at, SF_S

def rect_loop():
    return Loop(rect_track().centerline)

def test_length_and_wrap():
    lp = rect_loop()
    assert lp.length_m == pytest.approx(LAP_M, abs=0.5)
    assert lp.point_at(LAP_M + 50.0) == pytest.approx(lp.point_at(50.0), abs=1e-6)
    assert lp.point_at(-10.0) == pytest.approx(lp.point_at(LAP_M - 10.0), abs=1e-6)

def test_point_matches_rectangle():
    lp = rect_loop()
    x, y = lp.point_at(150.0)
    ex, ey = PROJ.to_xy(PROJ.to_latlon(xy_at(SF_S + 150.0)))
    assert (x, y) == pytest.approx((ex, ey), abs=0.05)

def test_direction_heading_and_curvature():
    lp = rect_loop()
    assert lp.direction_at(150.0) == pytest.approx((1.0, 0.0), abs=1e-6)   # east on the bottom straight
    assert lp.heading_deg_at(150.0) == pytest.approx(90.0, abs=0.1)
    assert lp.curvature_at(150.0) == pytest.approx(0.0, abs=1e-6)
    corner_s = 300.0                                                       # 400 m corner at s=300 from the line
    assert lp.curvature_at(corner_s, span_m=5.0) > 0.05                    # left turn (counter-clockwise)

def test_too_few_points_rejected():
    with pytest.raises(ValueError):
        Loop([(50.0, 20.0), (50.0, 20.0), (50.0001, 20.0)])

def test_track_without_centerline_uses_gates_in_order():
    t = rect_track(centerline_step=None)
    lp = loop_from_track(t)
    mids = [t.start_finish.midpoint()] + [g.midpoint() for g in t.sectors]
    s_of = [lp.project_s(m) for m in mids]
    assert s_of[0] == pytest.approx(0.0, abs=1.0)
    assert s_of == sorted(s_of)
    assert lp.length_m > 0

def test_degenerate_centerline_falls_back_to_gates():
    t = rect_track(centerline_step=None)
    bad = Track(id=t.id, name=t.name, start_finish=t.start_finish, sectors=t.sectors,
                centerline=(t.start_finish.midpoint(),) * 5)
    assert loop_from_track(bad).length_m > 0

def test_builtin_loop_shape():
    lp = builtin_loop()
    assert 2300.0 <= lp.length_m <= 2700.0
    assert 60 <= len(lp.latlon) <= 120
    assert all(math.isfinite(v) for p in lp.xy for v in p)
```

`project_s(latlon) -> float` is a small extra: arc length of the closest point (uses `geo.project`); add it to the Interfaces.

- [ ] **Step 2: Run to verify failure**

Run: `venv/bin/python -m pytest tests/sim/test_loop.py -v` — Expected: FAIL, module not found.

- [ ] **Step 3: Implement `loop.py`**

Use `geo.LocalProjection(points[0])`, `geo.cumulative_lengths`, `geo.point_at`, `geo.direction_at`, `geo.project`. Curvature: `d1 = direction_at(s - span)`, `d2 = direction_at(s + span)`, `angle = atan2(cross(d1, d2), dot(d1, d2))`, return `angle / (2 * span)`. Heading: `degrees(atan2(dx, dy)) % 360`.

- [ ] **Step 4: Run tests** — Expected: PASS.

- [ ] **Step 5: Commit** — `git commit -m "sim: closed loop geometry"`

---

### Task 3: Speed profile and the virtual driver

**Files:**
- Create: `backend/data_sources/sim/driver.py`, `tests/sim/test_driver.py`

**Interfaces:**
- Consumes: `Loop` (Task 2).
- Produces:
  - `V_MAX_MS = 190/3.6`, `A_LAT_MAX = 8.0`, `A_ACC = 3.0`, `A_DEC = 8.0`, `STEP_M = 5.0`, `FINISH_JUMP_M = 20.0`, `PIT_STOP_S = 20.0`.
  - `speed_profile(loop, step_m=STEP_M, *, v_max=V_MAX_MS, a_lat=A_LAT_MAX, a_acc=A_ACC, a_dec=A_DEC) -> list[float]` — m/s at `s = i*step_m`, `len == ceil(length/step_m)`; corner limit `sqrt(a_lat / max(|κ|, 1e-4))`, then a forward pass (`v[j] = min(v[j], sqrt(v[prev]² + 2·a_acc·step))`) and a backward pass (`sqrt(v[next]² + 2·a_dec·step)`), each run twice around the loop.
  - `profile_lap_time(profile, step_m) -> float` = `sum(step_m / v)`.
  - `@dataclass(frozen=True) DriverState`: `s_m, v_ms, a_long, kappa, direction: XY, lat, lon, heading_deg, lap: int, distance_m, paused: bool, pit: bool, lap_time_target_s, lap_time_set_s`.
  - `class Driver(loop, *, lap_time_s=102.0, spread_s=1.5, rng: random.Random | None = None)`: attributes `loop, lap_time_s, spread_s, paused, s, v, lap, distance_m, pit_requested, pit_until`; methods `set_loop(loop)` (s=0, v=0, lap=0), `set_lap_time(seconds)` (rescales now and at every lap start), `set_spread(seconds)`, `set_paused(on: bool)`, `jump_to_finish()` (`s = length − 20`), `request_pit()`, `step(dt: float, now: float) -> DriverState`, `state() -> DriverState`, `time_to_finish_s() -> float` (`inf` when `v == 0`).
  - Per-lap target: `T = max(20, lap_time_s + rng.gauss(0, spread_s))`; `scale = T0 / T`; target speed at `s` = `min(v_max, profile[i]·scale)`. In `step`: paused → `v = 0`, `a_long = 0`, `s` unchanged; pit standing (`now < pit_until`) likewise with `pit=True`; else `v` moves toward target by at most `a_acc·dt` up / `a_dec·dt` down, `a_long = (v_new − v_old)/dt`, `s += v·dt`, `distance_m += v·dt`; on wrap `lap += 1`, redraw `T`, and if `pit_requested`: `v = 0`, `pit_until = now + PIT_STOP_S`, `pit_requested = False`. `lap_time_target_s` is the current `T`, `lap_time_set_s` the setting.

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_driver.py
import math, random, pytest
from backend.data_sources.sim.loop import Loop
from backend.data_sources.sim.driver import (Driver, speed_profile, profile_lap_time, STEP_M, V_MAX_MS)
from tests.timing_track import rect_track, LAP_M

def lp(): return Loop(rect_track().centerline)

def test_profile_slower_in_corners_and_bounded():
    p = speed_profile(lp())
    assert len(p) == math.ceil(LAP_M / STEP_M)
    straight = p[int(150 / STEP_M)]; corner = p[int(300 / STEP_M)]
    assert corner < straight <= V_MAX_MS and all(0 < v <= V_MAX_MS for v in p)

def run(d, seconds, dt=0.01, t0=0.0):
    t = t0
    for _ in range(int(seconds / dt)):
        t += dt
        st = d.step(dt, t)
    return st

def test_lap_time_matches_setting_within_one_percent():
    d = Driver(lp(), lap_time_s=90.0, spread_s=0.0)
    run(d, 90.0 * 3)                                  # warm up: first lap starts from v=0
    t_start = None; laps = []
    t = 270.0
    for _ in range(int(200 / 0.01)):
        t += 0.01; before = d.lap; d.step(0.01, t)
        if d.lap != before:
            if t_start is not None: laps.append(t - t_start)
            t_start = t
    assert laps and all(abs(x - 90.0) / 90.0 < 0.01 for x in laps)

def test_impossible_lap_time_caps_at_v_max():
    d = Driver(lp(), lap_time_s=20.0, spread_s=0.0)   # 1200 m in 20 s needs 216 km/h average
    st = run(d, 120.0)
    assert st.v_ms <= V_MAX_MS + 1e-9 and st.lap >= 1
    assert st.lap_time_target_s == 20.0               # the setting is reported, the car just can't do it

def test_pause_jump_and_pit():
    d = Driver(lp(), lap_time_s=60.0, spread_s=0.0)
    run(d, 10.0)
    d.set_paused(True); s0 = d.s; st = run(d, 5.0, t0=10.0)
    assert st.v_ms == 0.0 and d.s == s0 and st.paused
    d.set_paused(False)
    d.jump_to_finish(); assert d.s == pytest.approx(LAP_M - 20.0, abs=0.5)
    d.request_pit(); st = run(d, 5.0, t0=15.0)        # crosses the line within 5 s
    assert st.lap == 1 and st.pit and st.v_ms == 0.0
    st = run(d, 25.0, t0=20.0)                        # 20 s stop is over, moving again
    assert not st.pit and st.v_ms > 0.0

def test_spread_draws_different_targets_with_seed():
    d = Driver(lp(), lap_time_s=60.0, spread_s=2.0, rng=random.Random(1))
    targets = set()
    t = 0.0
    for _ in range(int(400 / 0.01)):
        t += 0.01; d.step(0.01, t); targets.add(round(d.state().lap_time_target_s, 3))
    assert len(targets) >= 3 and all(55.0 <= x <= 65.0 for x in targets)

def test_time_to_finish():
    d = Driver(lp(), lap_time_s=60.0, spread_s=0.0)
    assert d.time_to_finish_s() == math.inf
    run(d, 10.0)
    assert 0.0 < d.time_to_finish_s() < 60.0
```

- [ ] **Step 2: Run to verify failure** — Expected: FAIL, import error.
- [ ] **Step 3: Implement `driver.py` per the Interfaces block**
- [ ] **Step 4: Run tests** — Expected: PASS. If the 1 % test fails, the cause is the `scale` cap: `T0` must be computed from the uncapped profile and `scale` applied before the `v_max` cap.
- [ ] **Step 5: Commit** — `git commit -m "sim: speed profile and virtual driver"`

---

### Task 4: Channel values from the driver state

**Files:**
- Create: `backend/data_sources/sim/channels.py`, `tests/sim/test_channels.py`

**Interfaces:**
- Consumes: `DriverState` (Task 3), `backend.channels.definitions.CHANNELS/BY_KEY`, `backend.data_sources.racebox_service.bus_updates`.
- Produces:
  - `TIMING_KEYS: frozenset` (the five), `SENSOR_KEYS: tuple[str, ...]` (CHANNELS order minus TIMING_KEYS; 60), `GPS_KEYS: frozenset` (the 8 `gps_*` in SENSOR_KEYS), `FAST_KEYS: frozenset`, `SLOW_KEYS: frozenset` (`SENSOR_KEYS − FAST − GPS`).
  - Constants: `WHEELBASE_M = 2.7`, `STEER_RATIO = 14.0`, `TRACK_WIDTH_M = 1.5`, `AMBIENT_C = 22.0`, `FUEL_START_L = 40.0`, `FUEL_L_PER_100KM = 12.0`, `TANK_L = 45.0`.
  - `fast_values(st: DriverState) -> dict[str, float]` with exactly `FAST_KEYS` = `speed, wheel_speed_fl/fr/rl/rr, accel_long, accel_lat, steering_angle, accel_pedal, throttle, engine_load, brake_pressure, brake_pressure_raw, brake_pressure_raw_b, brake_switch, rpm, clutch_switch`. Rules: `speed = v·3.6`; outer wheels `speed·(1 + κ·TRACK_WIDTH/2)`, inner `(1 − …)` (left turn: right wheels outer), fronts `×1.005`; `accel_lat = v²·κ`; `steering_angle = degrees(κ·WHEELBASE)·STEER_RATIO`; accelerating (`a_long ≥ −0.3`): `pedal = clamp(100·(0.15·v/V_MAX + a_long/A_ACC), 0, 100)`, `throttle = 0.9·pedal`, `engine_load = pedal`, brakes 0; braking: pedal/throttle/load 0, `b = clamp(−a_long/A_DEC, 0, 1)`, `brake_pressure = 150·b`, `brake_pressure_raw = brake_pressure_raw_b = 100·b`, `brake_switch = 1`; `rpm`: accelerating `1100 + 25·speed`, else `max(0, 900 + 10·speed)`, `0` when `speed < 20` and not accelerating, clamp 0–6500; `clutch_switch = 0`. Paused/pit: all zeros except `rpm = 0`.
  - `class SlowState(ambient_c=AMBIENT_C, rng=None)` with `step(dt, st, fast) -> dict[str, float]` returning exactly `SLOW_KEYS`, first-order approach `x += (target − x)·dt/τ` with the spec's targets and τ (load = pedal/100, braking = brake_pressure/150), fuel from `st.distance_m`, SOC from pedal/brake, random-walk channels bounded to `BY_KEY[key]["min"/"max"]` (±2 % of range per second), `fuel_level = fuel_litres / TANK_L · 100`.
  - `gps_message(st, itow_ms: int, fix: bool) -> dict` — the decoded-RaceBox shape `bus_updates` reads: `fix` 3/0, `sats` 14/3, `pdop` 0.9/9.9, `lat, lon, speed_kmh, heading_deg, alt_m=300.0, itow_ms, hacc_m=1.0`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_channels.py
import pytest
from backend.channels.definitions import CHANNELS
from backend.data_sources.sim import channels as C
from backend.data_sources.sim.driver import DriverState
from backend.data_sources.racebox_service import bus_updates

def st(v=30.0, a=0.0, k=0.0, paused=False, dist=0.0):
    return DriverState(s_m=100.0, v_ms=v, a_long=a, kappa=k, direction=(1.0, 0.0), lat=50.0, lon=20.0,
                       heading_deg=90.0, lap=1, distance_m=dist, paused=paused, pit=False,
                       lap_time_target_s=100.0, lap_time_set_s=100.0)

def test_key_sets_cover_definitions_without_timing():
    assert len(C.SENSOR_KEYS) == 60 and not (set(C.SENSOR_KEYS) & C.TIMING_KEYS)
    assert set(C.SENSOR_KEYS) | C.TIMING_KEYS == {c["key"] for c in CHANNELS}
    assert C.FAST_KEYS | C.SLOW_KEYS | C.GPS_KEYS == set(C.SENSOR_KEYS)
    assert set(C.fast_values(st())) == C.FAST_KEYS
    assert set(C.SlowState().step(0.1, st(), C.fast_values(st()))) == C.SLOW_KEYS

def test_fast_values_are_consistent():
    f = C.fast_values(st(v=30.0, a=2.0, k=0.01))
    assert f["speed"] == pytest.approx(108.0)
    assert f["wheel_speed_fr"] > f["wheel_speed_fl"] and f["wheel_speed_rr"] > f["wheel_speed_rl"]
    assert f["accel_lat"] == pytest.approx(9.0) and f["steering_angle"] > 0
    assert 0 < f["accel_pedal"] <= 100 and f["brake_pressure"] == 0 and f["brake_switch"] == 0
    b = C.fast_values(st(v=30.0, a=-4.0))
    assert b["accel_pedal"] == 0 and b["brake_pressure"] == pytest.approx(75.0) and b["brake_switch"] == 1
    assert C.fast_values(st(v=0.0, paused=True))["rpm"] == 0

def test_slow_state_warms_up_and_burns_fuel():
    s = C.SlowState(); f = C.fast_values(st(v=30.0, a=1.0))
    first = s.step(0.1, st(), f)
    assert first["coolant_temp"] == pytest.approx(C.AMBIENT_C, abs=0.5)
    for i in range(6000):                     # 10 minutes at 0.1 s
        last = s.step(0.1, st(dist=i * 3.0), f)
    assert 85.0 <= last["coolant_temp"] <= 101.0 and last["oil_temp"] > 80.0
    assert last["fuel_litres"] < C.FUEL_START_L and last["fuel_level"] == pytest.approx(last["fuel_litres"] / C.TANK_L * 100)
    assert 40.0 <= last["hv_battery_soc"] <= 80.0 and 0.7 <= last["lambda"] <= 1.3

def test_gps_message_feeds_bus_updates():
    ups = dict(bus_updates(C.gps_message(st(), itow_ms=40_000, fix=True)))
    assert ups["sensor/gps_latitude"] == 50.0 and ups["sensor/gps_fix_quality"] == 3.0
    assert ups["event/gps_sample"]["itow_ms"] == 40_000 and ups["event/gps_sample"]["fix"] is True
    down = dict(bus_updates(C.gps_message(st(), itow_ms=40_040, fix=False)))
    assert "sensor/gps_latitude" not in down and down["sensor/gps_fix_quality"] == 0.0
    assert down["event/gps_sample"]["fix"] is False
```

- [ ] **Step 2: Run to verify failure** — Expected: FAIL, import error.
- [ ] **Step 3: Implement `channels.py`**
- [ ] **Step 4: Run tests** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "sim: channel values from the driver state"`

---

### Task 5: Overrides (generator / ręcznie / offset / szum / nad próg)

**Files:**
- Create: `backend/data_sources/sim/overrides.py`, `tests/sim/test_overrides.py`

**Interfaces:**
- Produces:
  - `@dataclass ChannelOverride(source: str = "generator", manual: float | None = None, offset: float = 0.0, noise: float = 0.0, enabled: bool = True)`.
  - `class Overrides(keys: Iterable[str], rng: random.Random | None = None)`: `get(key) -> ChannelOverride`; `set(key, **fields) -> ChannelOverride` (unknown key → `KeyError`, `source` not in `("generator", "manual")`, non-finite number, `noise < 0` or non-bool `enabled` → `ValueError` with a Polish message); `apply(key, generated: float) -> float | None` (None when disabled; base = manual when source manual and manual is not None, else generated; `+ offset + rng.uniform(−noise, noise)`); `cross(key, level: str, threshold: dict) -> float` (level `warning`/`alarm`/`max`; reads `threshold[level]` and `threshold["direction"]` (`"max"` always high); range = `BY_KEY[key]["max"] − BY_KEY[key]["min"]` from `backend.channels.definitions` when both are numbers, else `max(abs(thr), 1.0)`; value = thr + 1 % of range for direction high, thr − 1 % for low; sets source manual with that value; missing threshold → `ValueError("kanał nie ma progu <level>")`); `normal(key)` (generator, offset 0, noise 0, manual kept); `reset()`; `snapshot() -> dict[str, dict]`; `load(data: dict)` (unknown keys ignored, bad fields → `ValueError`).

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_overrides.py
import random, pytest
from backend.data_sources.sim.overrides import Overrides

def ov(): return Overrides(["speed", "coolant_temp", "oil_pressure"], rng=random.Random(0))

def test_formula_offset_is_constant_and_noise_bounded():
    o = ov(); o.set("coolant_temp", offset=5.0, noise=0.5)
    vals = [o.apply("coolant_temp", 96.2) for _ in range(200)]
    assert all(100.7 <= v <= 101.7 for v in vals) and min(vals) < 101.0 < max(vals)   # noise is per sample
    o.set("coolant_temp", noise=0.0)
    assert o.apply("coolant_temp", 96.2) == pytest.approx(101.2) and o.apply("coolant_temp", 96.4) == pytest.approx(101.4)

def test_manual_replaces_generator_and_disabled_is_none():
    o = ov(); o.set("speed", source="manual", manual=50.0)
    assert o.apply("speed", 118.0) == 50.0
    o.set("speed", source="manual", manual=None); assert o.apply("speed", 118.0) == 118.0
    o.set("speed", enabled=False); assert o.apply("speed", 118.0) is None

def test_cross_sets_manual_just_over_threshold():
    o = ov()
    thr = {"warning": 105, "alarm": 113, "max": None, "direction": "high"}
    assert o.cross("coolant_temp", "alarm", thr) == pytest.approx(113.8)       # definitions: 40..120 → 1 % = 0.8
    assert o.get("coolant_temp").source == "manual" and o.get("coolant_temp").manual == pytest.approx(113.8)
    low = {"warning": 1.5, "alarm": 0.8, "max": None, "direction": "low"}
    assert o.cross("oil_pressure", "warning", low) == pytest.approx(1.43)      # definitions: 0..7 → 0.07, downwards
    with pytest.raises(ValueError): o.cross("speed", "alarm", {"alarm": None, "max": 200, "direction": "high"})
    assert o.cross("speed", "max", {"alarm": None, "max": 200, "direction": "high"}) == pytest.approx(202.2)   # 0..220

def test_normal_reset_snapshot_load_and_validation():
    o = ov(); o.set("speed", source="manual", manual=50.0, offset=1.0, noise=2.0)
    o.normal("speed"); g = o.get("speed")
    assert g.source == "generator" and g.offset == 0.0 and g.noise == 0.0
    o.set("coolant_temp", offset=5.0); o.reset(); assert o.get("coolant_temp").offset == 0.0
    o.set("coolant_temp", offset=5.0); snap = o.snapshot()
    p = ov(); p.load({**snap, "nonexistent": {"offset": 9}}); assert p.get("coolant_temp").offset == 5.0
    with pytest.raises(KeyError): o.set("nonexistent", offset=1.0)
    for bad in (dict(source="auto"), dict(noise=-1.0), dict(offset=float("nan")), dict(enabled="yes")):
        with pytest.raises(ValueError): o.set("speed", **bad)
    with pytest.raises(ValueError): p.load({"speed": {"noise": -3}})
```

- [ ] **Step 2: Run to verify failure** — Expected: FAIL.
- [ ] **Step 3: Implement `overrides.py`**
- [ ] **Step 4: Run tests** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "sim: per-channel overrides"`

---

### Task 6: Faults

**Files:**
- Create: `backend/data_sources/sim/faults.py`, `tests/sim/test_faults.py`

**Interfaces:**
- Produces `class Faults`: `start_gps_loss(seconds: float, now: float, *, time_to_finish: float | None = None) -> None` (start = `now` when `time_to_finish` is None or not finite, else `now + max(0, time_to_finish − seconds/2)`; end = start + seconds; `gps_loss_at_finish` remembers the mode), `start_obd_silence(seconds, now)`, `request_burst(samples: int)`, `take_burst() -> int` (returns and clears), `gps_down(now) -> bool`, `obd_down(now) -> bool`, `snapshot(now) -> dict` = `{"gps_loss_until": float, "gps_loss_from": float, "gps_loss_at_finish": bool, "obd_silence_until": float, "burst_pending": int}` (0.0 when inactive). `seconds ≤ 0` or `> 600`, `samples < 1` or `> 100000` → `ValueError` (Polish).

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_faults.py
import math, pytest
from backend.data_sources.sim.faults import Faults

def test_gps_loss_window_and_at_finish_scheduling():
    f = Faults(); f.start_gps_loss(10.0, now=100.0)
    assert not f.gps_down(99.9) and f.gps_down(100.0) and f.gps_down(109.9) and not f.gps_down(110.0)
    f = Faults(); f.start_gps_loss(10.0, now=100.0, time_to_finish=30.0)
    assert not f.gps_down(120.0) and f.gps_down(125.0) and f.gps_down(134.9) and not f.gps_down(135.0)
    assert f.snapshot(100.0)["gps_loss_at_finish"] is True

def test_at_finish_with_standing_car_starts_now():
    f = Faults(); f.start_gps_loss(10.0, now=100.0, time_to_finish=math.inf)
    assert f.gps_down(100.0)

def test_obd_silence_burst_and_validation():
    f = Faults(); f.start_obd_silence(30.0, now=50.0)
    assert f.obd_down(60.0) and not f.obd_down(80.0)
    f.request_burst(2000); assert f.take_burst() == 2000 and f.take_burst() == 0
    for call in (lambda: f.start_gps_loss(0, 0.0), lambda: f.start_obd_silence(601, 0.0), lambda: f.request_burst(0)):
        with pytest.raises(ValueError): call()
    assert f.snapshot(200.0) == {"gps_loss_until": 0.0, "gps_loss_from": 0.0, "gps_loss_at_finish": False,
                                 "obd_silence_until": 0.0, "burst_pending": 0}
```

- [ ] **Step 2: Run to verify failure** — Expected: FAIL.
- [ ] **Step 3: Implement `faults.py`**
- [ ] **Step 4: Run tests** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "sim: faults (gps loss, obd silence, burst)"`

---

### Task 7: SimService — the source on the bus

**Files:**
- Create: `backend/data_sources/sim/service.py`, `tests/sim/test_service.py`
- Modify: `backend/cars/sources.py:24-27` (`FACTORIES["sim"]`), `tests/test_car_sources.py` (one case)

**Interfaces:**
- Consumes: Tasks 2–6; `TelemetryBus.publish/subscribe/unsubscribe`; `bus_updates`; `SqliteTrackRepository.list()/get()`; `backend.gps.feed.WEEK_MS`.
- Produces `class SimService(bus, cfg: dict, *, clock=time.monotonic, sleep=time.sleep, rng=None, tracks=None)`:
  - `channels() -> set[str]` = `set(SENSOR_KEYS)`; `start()` (subscribes `event/timing_reset`, `event/lap_started`, `event/lap_completed`; publishes `event/obd_status {connected: True, state: "connected", via: "sim", port: "", ts}`; starts daemon thread `SimThread`); `stop()` (joins ≤ 2 s, unsubscribes).
  - `tick() -> None`: advances the driver by `dt = clock() − last_tick` (capped at 0.1 s), steps `SlowState`, then publishes what is due: every `1/sensor_hz` all enabled non-GPS keys through `overrides.apply` (skipped entirely while `faults.obd_down`); every `1/gps_hz` the GPS set via `bus_updates(gps_message(st, itow, fix=not faults.gps_down))` with each `sensor/gps_*` value also passed through `overrides.apply` (the `event/*` entries untouched); then `take_burst()` copies of the full sensor set. `itow_ms` advances by `round(1000/gps_hz)` per published frame, modulo `WEEK_MS`. OBD-silence edges publish `event/obd_status` connected False/True.
  - `settings() -> dict` `{"sensor_hz", "gps_hz", "lap_time_s", "spread_s", "paused"}`; `set_rate(sensor_hz=None, gps_hz=None)` (ints/floats 1–2000 else `ValueError("tempo: 1–2000 Hz")`); `set_drive(lap_time_s=None, spread_s=None, paused=None)` (20–600 / 0–60 / bool); `jump_to_finish()`, `pit()`, `start_gps_loss(seconds, at_finish=False)`, `start_obd_silence(seconds)`, `burst(samples)`, `reset()` (overrides.reset + faults cleared; Hz, pace, track untouched), `apply_scenario(data: dict)` (`{"settings": {...}, "overrides": {...}}`), `scenario() -> dict`.
  - `overrides: Overrides`, `faults: Faults`, `driver: Driver`, `bus_rate: int` (publishes in the last full second).
  - `snapshot() -> dict` with `sim` (`sensor_hz, gps_hz, bus_rate, channels_enabled, channels_total=60`), `drive` (`track: {name, id, builtin, length_m, centerline: [[lat, lon]…], finish: [[lat, lon],[lat, lon]] | None}, s_m, lap, lap_time_s, lap_time_target_s, spread_s, paused, pit`), `timing` (`armed, track, sectors, lap_num, last_lap_s, certain`), `faults`.
  - On `event/timing_reset` with a track name: find it in `tracks.list()` by name (case-insensitive), `tracks.get(id)`, `driver.set_loop(loop_from_track(track))`; unknown name → log `[sim] nie znam toru …` and keep driving. `tracks` default: `SqliteTrackRepository(os.path.join(cfg.get("ROOT", "."), cfg.get("TRACK_PROFILES_DB", "tracks/track_profiles.db")))` built lazily on first lookup.
  - Thread loop: `tick(); sleep(max(0.0, next_due − clock()))` where `next_due` is the earliest of the next sensor/GPS instants and `last_tick + 1/max(100, sensor_hz, gps_hz)`.
- `backend/cars/sources.py`: `_sim(bus, spec, cfg)` → `SimService(bus, cfg)`; `FACTORIES["sim"] = _sim`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_service.py
import pytest
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.sim.service import SimService
from backend.data_sources.sim.channels import SENSOR_KEYS
from backend.gps.feed import WEEK_MS
from tests.timing_track import rect_track

class Clock:
    def __init__(self): self.t = 1000.0
    def __call__(self): return self.t

class Repo:
    def __init__(self, *tracks): self._t = {t.id: t for t in tracks}
    def list(self): return [t.info() for t in self._t.values()]
    def get(self, tid): return self._t.get(tid)

def make(sensor_hz=6, gps_hz=25, tracks=None):
    bus, clock = TelemetryBus(), Clock()
    svc = SimService(bus, {"ROOT": "/nonexistent"}, clock=clock, sleep=lambda s: None, tracks=tracks)
    svc.set_rate(sensor_hz=sensor_hz, gps_hz=gps_hz)
    got = []
    bus.subscribe_prefix("sensor/", lambda t, d: got.append((t, d)))
    bus.subscribe_prefix("event/", lambda t, d: got.append((t, d)))
    return bus, clock, svc, got

def run(clock, svc, seconds, dt=0.005):
    for _ in range(int(seconds / dt)):
        clock.t += dt; svc.tick()

def test_source_contract_and_rates():
    bus, clock, svc, got = make()
    assert svc.channels() == set(SENSOR_KEYS)
    svc.start()
    assert any(t == "event/obd_status" and d["connected"] is True and d["via"] == "sim" for t, d in got)
    got.clear()
    run(clock, svc, 2.0); svc.stop()
    speed = [d for t, d in got if t == "sensor/speed"]
    frames = [d for t, d in got if t == "event/gps_sample"]
    assert 11 <= len(speed) <= 13 and 49 <= len(frames) <= 51
    assert {t for t, _ in got if t.startswith("sensor/")} == {f"sensor/{k}" for k in SENSOR_KEYS}
    assert all(isinstance(d, float) for t, d in got if t.startswith("sensor/"))

def test_itow_monotonic_across_gps_hz_change():
    bus, clock, svc, got = make(gps_hz=25); svc.start(); got.clear()
    run(clock, svc, 1.0); svc.set_rate(gps_hz=10); run(clock, svc, 1.0); svc.stop()
    itow = [d["itow_ms"] for t, d in got if t == "event/gps_sample"]
    steps = [b - a for a, b in zip(itow, itow[1:])]
    assert all(s > 0 for s in steps) and 40 in steps and 100 in steps and all(x < WEEK_MS for x in itow)

def test_hz_change_does_not_move_the_car():
    bus, clock, svc, got = make(); svc.start(); run(clock, svc, 5.0)
    s_before, lap_before = svc.driver.s, svc.driver.lap
    svc.set_rate(sensor_hz=600); svc.tick(); svc.stop()
    assert svc.driver.s == pytest.approx(s_before, abs=1.0) and svc.driver.lap == lap_before

def test_overrides_and_faults_reach_the_bus():
    bus, clock, svc, got = make(); svc.start()
    svc.overrides.set("coolant_temp", source="manual", manual=114.0)
    svc.overrides.set("speed", enabled=False)
    run(clock, svc, 1.0)
    assert all(d == 114.0 for t, d in got if t == "sensor/coolant_temp") and not any(t == "sensor/speed" for t, _ in got)
    got.clear(); svc.start_gps_loss(2.0); run(clock, svc, 1.0)
    assert not any(t == "sensor/gps_latitude" for t, _ in got)
    assert all(d["fix"] is False for t, d in got if t == "event/gps_sample")
    got.clear(); svc.start_obd_silence(2.0); run(clock, svc, 1.0)
    assert not any(t == "sensor/coolant_temp" for t, _ in got)
    assert any(t == "event/obd_status" and d["connected"] is False for t, d in got)
    got.clear(); run(clock, svc, 2.0)
    assert any(t == "event/obd_status" and d["connected"] is True for t, d in got)
    got.clear(); svc.burst(10); svc.tick(); svc.stop()
    assert len([1 for t, _ in got if t == "sensor/rpm"]) >= 10

def test_timing_reset_switches_to_the_named_track():
    t = rect_track()
    bus, clock, svc, got = make(tracks=Repo(t)); svc.start()
    assert svc.snapshot()["drive"]["track"]["builtin"] is True
    bus.publish("event/timing_reset", {"track": "prostokąt", "sectors": 3})
    snap = svc.snapshot()["drive"]["track"]
    assert snap["builtin"] is False and snap["name"] == "Prostokąt" and snap["length_m"] == pytest.approx(1200.0, abs=1.0)
    assert len(snap["finish"]) == 2 and len(snap["centerline"]) >= 10
    bus.publish("event/timing_reset", {"track": None, "sectors": 0})
    assert svc.snapshot()["drive"]["track"]["name"] == "Prostokąt" and svc.snapshot()["timing"]["armed"] is False
    bus.publish("event/lap_completed", {"lap_num": 2, "lap_time": 61.5, "certain": True})
    assert svc.snapshot()["timing"]["last_lap_s"] == 61.5 and svc.snapshot()["timing"]["lap_num"] == 2
    svc.stop()

def test_bus_rate_and_validation():
    bus, clock, svc, got = make(sensor_hz=10, gps_hz=10); svc.start(); run(clock, svc, 2.5); svc.stop()
    assert 500 <= svc.bus_rate <= 700         # (52 non-gps + 8 gps) × 10 Hz ≈ 600 sensor publishes/s
    for call in (lambda: svc.set_rate(sensor_hz=0), lambda: svc.set_rate(gps_hz=2001),
                 lambda: svc.set_drive(lap_time_s=5), lambda: svc.set_drive(spread_s=-1)):
        with pytest.raises(ValueError): call()

def test_factory_registered():
    from backend.cars import sources as S
    svc = S.FACTORIES["sim"](TelemetryBus(), {"type": "sim"}, {"ROOT": "/nonexistent"})
    assert svc.channels() == set(SENSOR_KEYS)
```

Add to `tests/test_car_sources.py`: `test_sim_source_starts_from_profile` — `start_sources(_profile([{"type": "sim"}]), TelemetryBus(), {"ROOT": "/nonexistent"})` has `st.owner["speed"] == "sim"` and 60 channels; call `st.stop()`.

- [ ] **Step 2: Run to verify failure** — Expected: FAIL.
- [ ] **Step 3: Implement `service.py` and register the factory**

`bus_rate` counts `sensor/*` publishes per wall second using the injected clock. `snapshot()["drive"]["track"]["centerline"]` = `loop.latlon` as lists; `finish` from the `Track` gate (`[[a.lat, a.lon], [b.lat, b.lon]]`), `None` for the builtin loop.

- [ ] **Step 4: Run tests** — `venv/bin/python -m pytest tests/sim/test_service.py tests/test_car_sources.py -v` — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "sim: SimService data source"`

---

### Task 8: Lap timing end-to-end on the rectangle

**Files:**
- Create: `tests/sim/test_lap_timing_e2e.py`

**Interfaces:** consumes `SimService` (Task 7), `GpsFeed`, `GateLapTimer`, `BusTimingSink`, `TimingSinks`, `RecordingSink` (tests/timing_track.py).

- [ ] **Step 1: Write the test**

```python
# tests/sim/test_lap_timing_e2e.py
import pytest
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.gps.feed import GpsFeed
from backend.timing.gate_timer import GateLapTimer
from backend.timing.base import TimingSinks
from backend.timing.bus_sink import BusTimingSink
from backend.data_sources.sim.service import SimService
from tests.timing_track import rect_track, RecordingSink
from tests.sim.test_service import Clock, Repo, run

def test_simulated_laps_are_timed_and_certain():
    bus, clock, track = TelemetryBus(), Clock(), rect_track()
    feed = GpsFeed(bus); feed.start()
    timer = GateLapTimer(); rec = RecordingSink()
    svc = SimService(bus, {"ROOT": "/nonexistent"}, clock=clock, sleep=lambda s: None, tracks=Repo(track))
    svc.set_rate(sensor_hz=6, gps_hz=25); svc.set_drive(lap_time_s=60.0, spread_s=0.0)
    svc.start()
    timer.arm(track, TimingSinks([BusTimingSink(bus), rec]))   # publishes event/timing_reset → sim drives the rectangle
    feed.add_listener(timer.on_sample)
    run(clock, svc, 200.0, dt=0.01)
    svc.stop(); feed.stop()
    laps = rec.laps()
    assert len(laps) >= 2
    assert all(l.certain for l in laps[1:]) and all(l.valid for l in laps[1:])
    assert laps[-1].lap_time == pytest.approx(60.0, abs=1.5)
    assert all(len(l.sectors) == 3 and None not in l.sectors for l in laps[1:])
```

- [ ] **Step 2: Run it** — `venv/bin/python -m pytest tests/sim/test_lap_timing_e2e.py -v` — Expected: PASS without new code. If `certain` fails, the sample `t` is not stepping 40 ms: check `itow_ms` increments; if `lap_time` is off by more than 1.5 s, the driver's `scale` ignores the first-lap warm-up (expected) — the assertion uses the last lap on purpose.
- [ ] **Step 3: Commit** — `git commit -m "sim: lap timing end-to-end test"`

---

### Task 9: Scenario store

**Files:**
- Create: `backend/data_sources/sim/scenarios.py`, `tests/sim/test_scenarios.py`

**Interfaces:**
- Produces `class ScenarioStore(directory: str)`: `list() -> list[str]` (sorted names), `save(name, data: dict)` (name must match `^[a-z0-9][a-z0-9_-]{0,39}$` else `ValueError("nazwa scenariusza: małe litery, cyfry, - i _")`; creates the directory; atomic write via `.tmp` + `os.replace`), `load(name) -> dict` (`KeyError` when missing, `ValueError` on bad JSON).

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_scenarios.py
import pytest
from backend.data_sources.sim.scenarios import ScenarioStore

def test_save_list_load_roundtrip(tmp_path):
    s = ScenarioStore(str(tmp_path / "sim_scenarios"))
    assert s.list() == []
    s.save("alarm-chlodnicy", {"settings": {"sensor_hz": 6}, "overrides": {"coolant_temp": {"offset": 5.0}}})
    s.save("b", {"settings": {}})
    assert s.list() == ["alarm-chlodnicy", "b"]
    assert s.load("alarm-chlodnicy")["overrides"]["coolant_temp"]["offset"] == 5.0
    with pytest.raises(KeyError): s.load("nie-ma")
    for bad in ("", "Zly", "a b", "../x", "x" * 41):
        with pytest.raises(ValueError): s.save(bad, {})
    (tmp_path / "sim_scenarios" / "zepsuty.json").write_text("{", encoding="utf-8")
    with pytest.raises(ValueError): s.load("zepsuty")
```

- [ ] **Step 2: Run to verify failure** — Expected: FAIL.
- [ ] **Step 3: Implement `scenarios.py`**
- [ ] **Step 4: Run tests** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "sim: scenario store"`

---

### Task 10: Panel API — state assembly and router (no sockets)

**Files:**
- Create: `backend/data_sources/sim/api.py`, `tests/sim/test_api.py`

**Interfaces:**
- Consumes: `SimService` (Task 7), `ScenarioStore` (Task 9), `ChannelRegistry.entry(key)` / `threshold(key)`, `StateStore.get_sensor_values()/get_sensor_timestamps()`, `KafkaTelemetryService.link_state()`, `OverlayManager.get_active_overlays()`, `SessionInfo`, `sensor_stale_after`.
- Produces `class SimPanelServer(sim, *, registry, limits: Callable[[], dict], state_store, kafka, overlays: Callable[[], list[dict]], session: Callable[[], SessionInfo | None], recorders: dict[str, object | None], scenarios: ScenarioStore, recording_dir: str, kafka_enabled: bool, host="0.0.0.0", port=8765, clock=time.time)` — `limits` is `CarProfile.limits` (the car's own limit table, so `max` means the profile's limit, e.g. speed 200, not the gauge scale from definitions):
  - `state() -> dict` — the `/api/state` document of the spec: `sim`, `drive`, `timing`, `faults` from `sim.snapshot()`; `mode = {"kind": info.kind | None, "track": info.track_name | None}`; `kafka = {"enabled": kafka_enabled, **kafka.link_state()}` or `{"enabled": False}` when `kafka is None`; `recording = {"dir": recording_dir, "drive_store": {"enabled": obj is not None, "dropped": getattr(obj, "dropped", 0)}, "raw_log": {…}}`; `alarms` = overlays of type `CRITICAL_ALARM` → `"alarm"`, `WARNING` → `"warning"` as `{key: sensor_key, level, value, name: display_name}`; `channels` = one entry per `SENSOR_KEYS` in order: `key, label, unit, group` from `registry.entry(key)` (fallback to `BY_KEY`), `now` (StateStore value or `None`), `stale` (`clock() − ts > sensor_stale_after(key)` or never seen), `thresholds = {warning, alarm, max, direction}` with `warning`, `alarm`, `direction` from `registry.threshold(key)` and `max` from `limits().get(key, {}).get("max")` (`None` fields when absent), `source, manual, offset, noise, enabled` from `sim.overrides.get(key)`; `server_time = clock()`. The `cross` route passes that same `thresholds` dict to `overrides.cross`.
  - `handle(method: str, path: str, body: bytes | None) -> tuple[int, bytes, str]` — `(status, body, content_type)`, the router of the spec's table: `GET /` → `panel/index.html` (`text/html; charset=utf-8`), `GET /api/help` → `HELP.md` (`text/markdown; charset=utf-8`), `GET /api/state`, `PUT /api/rate`, `PUT /api/drive`, `POST /api/drive/jump_to_finish`, `POST /api/drive/pit`, `PUT /api/channels/<key>`, `POST /api/channels/<key>/cross` (`{"level"}`, threshold from `registry.threshold(key)`), `POST /api/channels/<key>/normal`, `POST /api/reset`, `POST /api/faults/gps_loss` (`{"seconds", "at_finish"?}`), `POST /api/faults/obd_silence`, `POST /api/faults/burst`, `GET /api/scenarios`, `PUT /api/scenarios/<name>` (saves `sim.scenario()`), `POST /api/scenarios/<name>/load`. Every mutating call returns `200` with `state()`. Errors: malformed JSON → `400 {"error": "niepoprawny JSON"}`; `ValueError` from the sim/overrides/store → `400 {"error": str(e)}`; `KeyError` → `404 {"error": "nie ma takiego kanału"}` / `"nie ma takiego scenariusza"`; unknown path → `404 {"error": "nie ma takiej ścieżki"}`; wrong method → `405`.
  - `start()`, `stop()`, `port` (Task 11).

- [ ] **Step 1: Write the failing tests** (fakes only; no sockets)

```python
# tests/sim/test_api.py
import json, time, pytest
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_bus.state_store import StateStore
from backend.data_sources.sim.service import SimService
from backend.data_sources.sim.api import SimPanelServer
from backend.data_sources.sim.scenarios import ScenarioStore
from backend.cars.profile import CarProfile
from backend.channels.registry import ChannelRegistry
from backend.data_sources.sim.channels import SENSOR_KEYS
from backend.sessions.model import SessionInfo
from tests.sim.test_service import Clock, run

class Kafka:
    def link_state(self): return {"batches": 4, "readings": 40, "skipped": 0, "dropped": 0,
                                  "delivery_errors": 0, "running": True, "healthy": True}

LIMITS = {"coolant_temp": {"warning": 105, "alarm": 113}, "speed": {"max": 200}}

def profile_and_registry(tmp_path):
    profile = CarProfile("symulator", {"limits": LIMITS}, str(tmp_path / "lim.json"))
    return profile, ChannelRegistry(profile, set(SENSOR_KEYS), {k: "sim" for k in SENSOR_KEYS})

def make(tmp_path, kafka=Kafka(), session=None):
    bus, clock = TelemetryBus(), Clock()
    store = StateStore(bus)
    sim = SimService(bus, {"ROOT": "/nonexistent"}, clock=clock, sleep=lambda s: None)
    profile, reg = profile_and_registry(tmp_path)
    overlays = [{"type": "CRITICAL_ALARM", "sensor_key": "coolant_temp", "value": 114.0, "display_name": "Coolant"},
                {"type": "FLAG", "sensor_key": None, "value": None, "display_name": ""}]
    class DS: dropped = 7
    srv = SimPanelServer(sim, registry=reg, limits=profile.limits, state_store=store, kafka=kafka,
                         overlays=lambda: overlays, session=lambda: session,
                         recorders={"drive_store": DS(), "raw_log": None},
                         scenarios=ScenarioStore(str(tmp_path / "sc")), recording_dir="obd_logs/sim",
                         kafka_enabled=kafka is not None, port=0, clock=time.time)
    return bus, clock, sim, srv

def call(srv, method, path, body=None):
    status, raw, ctype = srv.handle(method, path, None if body is None else json.dumps(body).encode())
    return status, (json.loads(raw) if ctype.startswith("application/json") else raw)

def test_state_has_every_section(tmp_path):
    bus, clock, sim, srv = make(tmp_path, session=SessionInfo("race", "symulator", "t1", "Tor Kielce"))
    sim.start(); run(clock, sim, 1.0)
    st = srv.state()
    assert set(st) == {"sim", "drive", "timing", "faults", "mode", "kafka", "recording", "alarms", "channels", "server_time"}
    assert st["mode"] == {"kind": "race", "track": "Tor Kielce"}
    assert st["kafka"]["enabled"] and st["kafka"]["readings"] == 40
    assert st["recording"] == {"dir": "obd_logs/sim", "drive_store": {"enabled": True, "dropped": 7},
                               "raw_log": {"enabled": False, "dropped": 0}}
    assert st["alarms"] == [{"key": "coolant_temp", "level": "alarm", "value": 114.0, "name": "Coolant"}]
    assert [c["key"] for c in st["channels"]] == list(SENSOR_KEYS)
    cool = next(c for c in st["channels"] if c["key"] == "coolant_temp")
    assert cool["thresholds"] == {"warning": 105, "alarm": 113, "max": None, "direction": "high"}
    assert next(c for c in st["channels"] if c["key"] == "speed")["thresholds"]["max"] == 200
    assert cool["now"] is not None and cool["stale"] is False and cool["source"] == "generator"
    assert cool["unit"] == "°C" and cool["group"] == "Temperatury"
    sim.stop()

def test_router_mutations_and_errors(tmp_path):
    bus, clock, sim, srv = make(tmp_path, kafka=None)
    assert call(srv, "GET", "/api/state")[1]["kafka"] == {"enabled": False}
    assert call(srv, "PUT", "/api/rate", {"sensor_hz": 60})[1]["sim"]["sensor_hz"] == 60
    assert call(srv, "PUT", "/api/drive", {"lap_time_s": 95.5, "paused": True})[1]["drive"]["paused"] is True
    st = call(srv, "PUT", "/api/channels/coolant_temp", {"source": "manual", "manual": 110.0, "offset": 1.0})[1]
    assert next(c for c in st["channels"] if c["key"] == "coolant_temp")["manual"] == 110.0
    st = call(srv, "POST", "/api/channels/coolant_temp/cross", {"level": "alarm"})[1]
    assert next(c for c in st["channels"] if c["key"] == "coolant_temp")["manual"] == pytest.approx(113.8)   # range 40..120
    assert call(srv, "POST", "/api/channels/coolant_temp/normal")[0] == 200
    assert call(srv, "POST", "/api/faults/gps_loss", {"seconds": 10, "at_finish": True})[1]["faults"]["gps_loss_at_finish"] is True
    assert call(srv, "POST", "/api/faults/burst", {"samples": 5})[0] == 200
    assert call(srv, "PUT", "/api/scenarios/test-1")[0] == 200 and call(srv, "GET", "/api/scenarios")[1] == ["test-1"]
    assert call(srv, "POST", "/api/reset")[0] == 200 and call(srv, "POST", "/api/scenarios/test-1/load")[0] == 200
    for method, path, body, status in [
        ("PUT", "/api/rate", {"sensor_hz": 0}, 400), ("PUT", "/api/rate", {"sensor_hz": "abc"}, 400),
        ("PUT", "/api/drive", {"lap_time_s": 5}, 400), ("PUT", "/api/channels/nonexistent", {"offset": 1}, 404),
        ("POST", "/api/channels/speed/cross", {"level": "alarm"}, 400), ("GET", "/api/nothing", None, 404),
        ("DELETE", "/api/state", None, 405), ("POST", "/api/scenarios/nie-ma/load", None, 404)]:
        s, body_out = call(srv, method, path, body)
        assert s == status and "error" in body_out
    s, body_out, _ = srv.handle("PUT", "/api/rate", b"{not json")
    assert s == 400 and json.loads(body_out)["error"] == "niepoprawny JSON"
    assert call(srv, "GET", "/api/state")[1]["sim"]["sensor_hz"] == 60        # the bad calls changed nothing

def test_static_files(tmp_path):
    _, _, _, srv = make(tmp_path)
    s, html, ctype = srv.handle("GET", "/", None)
    assert s == 200 and ctype.startswith("text/html") and b"/api/state" in html
    s, md, ctype = srv.handle("GET", "/api/help", None)
    assert s == 200 and ctype.startswith("text/markdown") and "Jak to działa".encode() in md
```

- [ ] **Step 2: Run to verify failure** — Expected: FAIL.
- [ ] **Step 3: Implement `api.py` (`state()` and `handle()`), plus placeholder `HELP.md` (`# Jak to działa`) and `panel/index.html` containing the string `/api/state` (Task 12 fills them)**

Router: a list of `(method, regex, handler)`; `<key>` and `<name>` captured as `[A-Za-z0-9_-]+`. JSON responses `ensure_ascii=False`, UTF-8.

- [ ] **Step 4: Run tests** — Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "sim: panel API state and router"`

---

### Task 11: HTTP server (ThreadingHTTPServer, CORS)

**Files:**
- Modify: `backend/data_sources/sim/api.py`
- Create: `tests/sim/test_http.py`

**Interfaces:**
- Produces: `SimPanelServer.start()` binds `(host, port)` with `http.server.ThreadingHTTPServer` (`daemon_threads = True`, `allow_reuse_address = True`) and serves on a daemon thread `SimPanelThread`; `stop()` shuts down and joins; `port` property returns the bound port (so `port=0` works in tests). Handler methods `do_GET/do_PUT/do_POST/do_OPTIONS` delegate to `handle`; every response carries `Access-Control-Allow-Origin: *`, `Access-Control-Allow-Methods: GET, PUT, POST, OPTIONS`, `Access-Control-Allow-Headers: Content-Type`; `OPTIONS` → `204`; `log_message` is a no-op (no request lines in `app.log`); `Content-Length` read for bodies.

- [ ] **Step 1: Write the failing test**

```python
# tests/sim/test_http.py
import http.client, json
from tests.sim.test_api import make

def test_http_roundtrip_and_cors(tmp_path):
    _, _, sim, srv = make(tmp_path)
    srv.start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", srv.port, timeout=5)
        c.request("GET", "/api/state"); r = c.getresponse()
        assert r.status == 200 and r.getheader("Access-Control-Allow-Origin") == "*"
        assert "sim" in json.loads(r.read())
        c.request("PUT", "/api/rate", body=json.dumps({"gps_hz": 50}), headers={"Content-Type": "application/json"})
        assert json.loads(c.getresponse().read())["sim"]["gps_hz"] == 50
        c.request("OPTIONS", "/api/rate"); r = c.getresponse(); r.read()
        assert r.status == 204 and "PUT" in r.getheader("Access-Control-Allow-Methods")
        c.request("GET", "/"); r = c.getresponse()
        assert r.status == 200 and r.getheader("Content-Type").startswith("text/html")
        r.read()
    finally:
        srv.stop()
```

- [ ] **Step 2: Run to verify failure** — Expected: FAIL (`start` missing).
- [ ] **Step 3: Implement the HTTP part of `api.py`**
- [ ] **Step 4: Run** — `venv/bin/python -m pytest tests/sim/ -v` — Expected: all PASS.
- [ ] **Step 5: Commit** — `git commit -m "sim: panel HTTP server"`

---

### Task 12: HELP.md and the panel page

**Files:**
- Modify: `backend/data_sources/sim/HELP.md`, `backend/data_sources/sim/panel/index.html`
- Modify: `tests/sim/test_api.py` (extend `test_static_files`)

**Interfaces:** consumes the API of Task 10 only.

- [ ] **Step 1: Extend `test_static_files`**

```python
    for path in ("/api/state", "/api/rate", "/api/drive", "/api/channels/", "/cross", "/normal",
                 "/api/faults/gps_loss", "/api/faults/obd_silence", "/api/faults/burst",
                 "/api/scenarios", "/api/reset", "/api/help"):
        assert path.encode() in html
    for heading in ("Wirtualny kierowca", "generator", "ręcznie", "offset", "szum", "Tempo", "Awarie", "Scenariusze"):
        assert heading.encode() in md
```

- [ ] **Step 2: Run** — Expected: FAIL on the placeholders.

- [ ] **Step 3: Write `HELP.md`** (Polish, operator-facing; the only place this description lives). Sections, in order: `# Jak to działa`; `## Wirtualny kierowca` (one source of truth: position on the track's centre line; what follows from the track shape, from speed and its changes, from curvature, from position; slow channels with physics; random-walk channels); `## generator, ręcznie, offset, szum` with the formula `wysłane = (ręcznie albo generator) + offset + losowe ±szum`, the oil_temp example table (96,2 → 101,2; 96,4 → 101,4), "offset nie rośnie z próbkami", "ręczne speed nie zmienia jazdy"; `## Tempo generowania` (Hz samples the same state; ×1 = 6 Hz OBD / 25 Hz RaceBox; what bus_rate means; recording queues and `dropped`); `## Jazda po torze` (lap time, spread, pauza, skok do mety, pit, built-in loop in Jazda); `## Awarie` (zanik GPS incl. the "na przejeździe przez metę" rule and why; cisza z OBD visible through staleness after 5 s / 30 s; burst); `## Scenariusze`; `## Co idzie do Kafki` (the contract summary from the spec's non-goals).

- [ ] **Step 4: Write `panel/index.html`** — one file, no external resources, vanilla JS, light theme, readable at 1280 px wide.

Structure (ids are the implementer's; the layout and copy are fixed):
- Header bar: "Electra · Symulator"; two tabs `Sterowanie` / `Jak to działa`; status pills: connection (`połączono · <host>` green / `brak połączenia` red when two polls in a row fail; content greys out), mode (`WYŚCIG · <tor> · okr. N · ost. m:ss.ss` / `JAZDA` / `menu`), `szyna N wart./s`, Kafka (`Kafka: wyłączona` or `Kafka: paczki N · odczyty N · odrzucone N · błędy N` red when `healthy` false), `zapis: drive store wł./wył. (odrzucone N) · raw log wł./wył. (odrzucone N)`, active alarm pill (`ALARM: <key> <value>` red / `OSTRZ.` amber) when `alarms` non-empty.
- Left column, box "Tempo generowania": numeric inputs `Czujniki (każdy kanał)` Hz and `GPS` Hz; preset buttons `×1`, `×10`, `×50`, `×100`, `×500` (6 Hz base) and `×1`, `×2`, `×4`, `×10` (25 Hz base) that fill the input and send; line `Kanały włączone N / 60`; computed line `= sensor_hz × 52 + gps_hz × 8 ≈ N wartości/s`.
- Box "Jazda po torze": inline SVG of `drive.track.centerline` (fit to box, car dot at `s_m` along the ring, finish gate as a red segment when present, "pętla wbudowana" caption when `builtin`); inputs `Czas okrążenia` (m:ss.s text, parsed to seconds) and `Rozrzut` (s); buttons `Pauza`/`Wznów` (toggle by `drive.paused`), `Skok do mety`, `Wjazd do pitu`; line `cel bieżącego okr.: <lap_time_target_s>`.
- Box "Awarie": three rows with a numeric input and a button: `Zanik GPS przez [10] s` + checkbox `na przejeździe przez metę` + `Start`; `Cisza z OBD przez [30] s` + `Start`; `Burst: [2000] próbek naraz` + `Wyślij`; a running fault shows `jeszcze N s` computed from `*_until − server_time`.
- Buttons `Wszystko na generator` (POST reset) and `Zapisz scenariusz` (prompt-free: a text input + button) / `Wczytaj` (select from `/api/scenarios` + button).
- Right column, table "Kanały" grouped by `group` with group header rows; per row: read-only `Kanał` (key, unit, `ALARM`/`OSTRZ.` badge from `alarms`), `Teraz` (value or `—` when `null`/stale), `Progi` (`warning / alarm`, `max N` when present, `—` otherwise); controls: segmented `generator | ręcznie`, numeric `Wartość ręczna` (disabled/greyed when generator), `Offset`, `Szum ±`, buttons `ostrz.`/`alarm`/`max` only when that threshold exists, `norma`.
- Behaviour: poll `GET /api/state` every 250 ms; render diff-free (rebuild table rows once, then update cells, so inputs keep focus); inputs send on `change`, not on every keystroke; a 400 shows the `error` text in a toast under the header for 4 s; tab "Jak to działa" fetches `/api/help` once and renders Markdown with a ~40-line renderer (headings `#`–`###`, paragraphs, `-` lists, `|` tables, `**bold**`, inline code).

- [ ] **Step 5: Run the tests** — `venv/bin/python -m pytest tests/sim/ -v` — Expected: PASS.

- [ ] **Step 6: Look at the page without the app (the project owner does this; see the memory rule)**

Ask them to open `backend/data_sources/sim/panel/index.html` straight from disk in a browser and confirm: the layout matches the section list above, the connection pill is red "brak połączenia" (no API yet), both tabs switch. The live check with the app running is Task 13 Step 7. Record what they report; fix layout issues before committing.

- [ ] **Step 7: Commit** — `git commit -m "sim: panel page and HELP.md"`

---

### Task 13: Config, bootstrap wiring, recording paths, docs, gitignore

**Files:**
- Create: `backend/app/sim_wiring.py`, `tests/sim/test_wiring.py`
- Modify: `config.py` (after `KAFKA_FLUSH_INTERVAL`), `backend/app/bootstrap.py:118-162,238-260`, `docs/architektura-pokladowa.md`, `.gitignore`

**Interfaces:**
- Produces in `backend/app/sim_wiring.py`:
  - `@dataclass(frozen=True) RecordingPaths(db_path: str, raw_dir: str, raw_enabled: bool)` — paths relative to the repo root.
  - `recording_paths(cfg: dict, sim: bool) -> RecordingPaths` — `sim=False`: `(cfg["DRIVE_DB_PATH"], "obd_logs", cfg["RAW_SAMPLE_LOG"])`; `sim=True`: `(f"{cfg['SIM_DATA_DIR']}/drives.db", cfg["SIM_DATA_DIR"], cfg["SIM_RAW_SAMPLE_LOG"])` with `.get` defaults `obd_logs/drives.db`, `False`, `obd_logs/sim`, `False`.
  - `build_sim_panel(sim, *, profile, registry, state_store, kafka, overlay_manager, sessions, drive_store, raw_recorder, state_dir, cfg) -> SimPanelServer` — `limits=profile.limits`, `ScenarioStore(os.path.join(state_dir, cfg.get("SIM_SCENARIOS_DIR", "sim_scenarios")))`, `recording_dir = recording_paths(cfg, True).raw_dir`, `host/port` from `SIM_PANEL_HOST/SIM_PANEL_PORT`, `kafka_enabled = kafka is not None`, `overlays = overlay_manager.get_active_overlays`, `session = lambda: sessions.active`, `recorders = {"drive_store": drive_store, "raw_log": raw_recorder}`.
- `config.py` gains, verbatim from the spec: `SIM_PANEL_HOST`, `SIM_PANEL_PORT`, `SIM_SCENARIOS_DIR`, `SIM_DATA_DIR`, `SIM_RAW_SAMPLE_LOG` with the spec's comments.
- `bootstrap.py`: `cfg["ROOT"] = root` right after `cfg` is built; `paths = recording_paths(cfg, "sim" in sources.services)` after `start_sources`; `os.makedirs(os.path.join(root, paths.raw_dir), exist_ok=True)`; raw recorder created when `paths.raw_enabled` with `os.path.join(root, paths.raw_dir)`; `DriveStore` path `os.path.join(root, paths.db_path)`; `cfg["DRIVE_DB_PATH"] = paths.db_path` before `build_menu` (so the session repository shares the DB); after `build_menu`: `sim_panel = build_sim_panel(sources.services["sim"], profile=car, registry=registry, state_store=state_store, kafka=kafka_service, overlay_manager=overlay_manager, sessions=menu.sessions, drive_store=drive_store, raw_recorder=raw_recorder, state_dir=state_dir, cfg=cfg)` and `sim_panel.start()` (log `[sim] panel na http://<host>:<port>/`) when `"sim" in sources.services`, else `None`; `("sim_panel", sim_panel)` added to the cleanup list before `("sources", sources)`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/sim/test_wiring.py
import config
from backend.app.sim_wiring import recording_paths, build_sim_panel
from tests.sim.test_api import make

def test_recording_paths():
    cfg = {"DRIVE_DB_PATH": "obd_logs/drives.db", "RAW_SAMPLE_LOG": True,
           "SIM_DATA_DIR": "obd_logs/sim", "SIM_RAW_SAMPLE_LOG": False}
    car = recording_paths(cfg, sim=False)
    assert (car.db_path, car.raw_dir, car.raw_enabled) == ("obd_logs/drives.db", "obd_logs", True)
    sim = recording_paths(cfg, sim=True)
    assert (sim.db_path, sim.raw_dir, sim.raw_enabled) == ("obd_logs/sim/drives.db", "obd_logs/sim", False)
    assert recording_paths({}, sim=True).db_path == "obd_logs/sim/drives.db"

def test_config_has_sim_settings():
    assert config.SIM_PANEL_PORT == 8765 and config.SIM_PANEL_HOST == "0.0.0.0"
    assert config.SIM_DATA_DIR == "obd_logs/sim" and config.SIM_SCENARIOS_DIR == "sim_scenarios"
    assert config.SIM_RAW_SAMPLE_LOG is False

def test_build_sim_panel_does_not_bind_until_start(tmp_path):
    from backend.data_bus.telemetry_bus import TelemetryBus
    from backend.data_bus.state_store import StateStore
    from backend.data_sources.sim.service import SimService
    from tests.sim.test_api import profile_and_registry
    bus = TelemetryBus(); store = StateStore(bus)
    sim = SimService(bus, {"ROOT": "/nonexistent"})
    profile, reg = profile_and_registry(tmp_path)
    class Overlays:
        def get_active_overlays(self): return []
    class Sessions: active = None
    srv = build_sim_panel(sim, profile=profile, registry=reg, state_store=store, kafka=None,
                          overlay_manager=Overlays(), sessions=Sessions(), drive_store=None, raw_recorder=None,
                          state_dir=str(tmp_path), cfg={"SIM_PANEL_PORT": 0, "SIM_DATA_DIR": "obd_logs/sim"})
    assert srv.state()["recording"]["dir"] == "obd_logs/sim" and srv.state()["kafka"] == {"enabled": False}
    assert srv.state()["mode"] == {"kind": None, "track": None}
    srv.start(); assert srv.port > 0; srv.stop()
```

- [ ] **Step 2: Run to verify failure** — Expected: FAIL.
- [ ] **Step 3: Add the `SIM_*` block to `config.py`, write `sim_wiring.py`, edit `bootstrap.py` as in the Interfaces block**
- [ ] **Step 4: Append to `.gitignore`** under the OBD data logs section: `obd_logs/sim/`; and a new line `.superpowers/`.
- [ ] **Step 5: `docs/architektura-pokladowa.md`**: after the "Menu główne, tryby i sesje" section add `## Symulator (2026-10-22)` — five sentences: profile `cars/symulator.json`, source `sim` publishes the same topics; panel on `http://<pi>:8765/` from the laptop; API portable; recordings in `obd_logs/sim/`; how it works lives in `backend/data_sources/sim/HELP.md` (served as "Jak to działa"); spec link.
- [ ] **Step 6: Run the whole suite** — `venv/bin/python -m pytest -q` — Expected: all PASS (existing tests included).
- [ ] **Step 7: Manual check (project owner runs; one step at a time, per the memory rule)**

1. `CAR_PROFILE=symulator KAFKA_ENABLED=0 QT_QPA_PLATFORM=offscreen venv/bin/python main.py` from the repo root, on this Mac. Expected in the log: `[car] Symulator (biurko) (cars/symulator.json)`, `[car] Symulator (biurko): 60 channels from sim`, `[sim] panel na http://0.0.0.0:8765/`.
2. Open `http://localhost:8765/`: green pill, table alive, "pętla wbudowana", bus rate ≈ 560.
3. `×100` preset: bus rate ≈ 56 000, `Teraz` values keep moving at the same pace.
4. `coolant_temp` → `alarm`: red pill with `ALARM: coolant_temp`; `norma` clears it.
5. Stop the app (Ctrl-C): no traceback from `SimPanelThread`/`SimThread`; `obd_logs/sim/drives.db` exists.

Record what the owner reports in the task notes; fix before committing.

- [ ] **Step 8: Commit** — `git commit -m "sim: config, bootstrap wiring, recordings in obd_logs/sim, docs"`

---

## Self-review notes

- Spec coverage: profile/catalog (T1), generator and track (T2–T4, T7–T8), overrides and thresholds (T5, T10), faults incl. "na przejeździe przez metę" (T6, T7), Hz semantics and bus_rate (T7), panel sections and "Jak to działa" (T12), API table incl. scenarios (T9–T11), bootstrap/config/recording paths/docs (T13), role "both" (T1), 60-channel rule (T4, T7). Manual checklist steps 4 (race on a real track) and 7–8 (Kafka to the laptop) are not automated; the owner runs them after T13 with `KAFKA_ENABLED=1 KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=<laptop>:9092`.
- Not in the plan on purpose: drift, auth, replay, dash-side controls (spec non-goals).
