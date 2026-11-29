"""SimService — the desk simulator as a data source: every sensor channel
at SIM_SENSOR_HZ, GPS frames at SIM_GPS_HZ through the RaceBox's own
bus_updates(), driven here by an injected clock through tick()."""
import time

import pytest

import config
from backend.channels.definitions import BY_KEY, CHANNELS
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.sim.channels import SENSOR_KEYS, TIMING_KEYS
from backend.data_sources.sim.service import SimService
from backend.gps.feed import WEEK_MS


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def make(sensor_hz=6, gps_hz=25):
    bus, clock = TelemetryBus(), Clock()
    svc = SimService(bus, {"SIM_SENSOR_HZ": sensor_hz, "SIM_GPS_HZ": gps_hz},
                     clock=clock, sleep=lambda s: None)
    got = []
    bus.subscribe_prefix("sensor/", lambda t, d: got.append((t, d)))
    bus.subscribe_prefix("event/", lambda t, d: got.append((t, d)))
    return bus, clock, svc, got


def run(clock, svc, seconds, dt=0.005):
    for _ in range(int(round(seconds / dt))):
        clock.t += dt
        svc.tick()


def test_channels_are_every_sensor_key_but_timing():
    assert len(SENSOR_KEYS) == 51 and not (set(SENSOR_KEYS) & TIMING_KEYS)
    assert set(SENSOR_KEYS) | TIMING_KEYS == {c["key"] for c in CHANNELS}
    _, _, svc, _ = make()
    assert svc.channels() == set(SENSOR_KEYS)


def test_publishes_sensors_and_gps_at_configured_rates():
    _, clock, svc, got = make(sensor_hz=6, gps_hz=25)
    run(clock, svc, 2.0)
    speed = [d for t, d in got if t == "sensor/speed"]
    frames = [d for t, d in got if t == "event/gps_sample"]
    assert 11 <= len(speed) <= 13
    assert 49 <= len(frames) <= 51
    assert {t for t, _ in got if t.startswith("sensor/")} == {f"sensor/{k}" for k in SENSOR_KEYS}
    assert all(isinstance(d, float) for t, d in got if t.startswith("sensor/"))


def test_values_move_and_stay_within_channel_ranges():
    _, clock, svc, got = make(sensor_hz=10, gps_hz=1)
    run(clock, svc, 60.0, dt=0.02)
    by_key: dict[str, list[float]] = {}
    for t, d in got:
        if t.startswith("sensor/"):
            by_key.setdefault(t[7:], []).append(d)
    for key, values in by_key.items():
        if key.startswith("gps_"):
            continue
        lo, hi = BY_KEY[key]["min"], BY_KEY[key]["max"]
        if lo is not None and hi is not None:
            assert all(lo <= v <= hi for v in values), key
        assert len(set(values)) > 1, f"{key} never changes"


def test_gps_frames_follow_the_racebox_contract():
    _, clock, svc, got = make(gps_hz=25)
    run(clock, svc, 1.0)
    frames = [d for t, d in got if t == "event/gps_sample"]
    itow = [f["itow_ms"] for f in frames]
    assert all(b - a == 40 for a, b in zip(itow, itow[1:])) and all(0 <= x < WEEK_MS for x in itow)
    assert all(f["fix"] is True and f["sats"] >= 4 for f in frames)
    lats = [d for t, d in got if t == "sensor/gps_lat"]
    assert lats and all(abs(v - 50.8130) < 0.01 for v in lats)
    assert all(d == 3.0 for t, d in got if t == "sensor/gps_fix_quality")


def test_a_late_gps_frame_is_the_next_point_of_the_drive_not_a_jump():
    """The thread starved for five seconds: the next frame is still 40 ms of
    driving after the last one, in its time and in its place. Placed by the
    wall clock instead, the car would jump 16 m in a 40 ms frame and the lap
    timer would measure laps that never happened that fast."""
    import math
    from backend.data_sources.sim.service import CIRCLE_PERIOD_S, CIRCLE_RADIUS_M
    _, clock, svc, got = make(gps_hz=25)
    run(clock, svc, 1.0)
    clock.t += 5.0
    svc.tick()
    a, b = [d for t, d in got if t == "event/gps_sample"][-2:]
    assert b["itow_ms"] - a["itow_ms"] == 40
    north = (b["lat"] - a["lat"]) * 111_320
    east = (b["lon"] - a["lon"]) * 111_320 * math.cos(math.radians(a["lat"]))
    assert math.hypot(north, east) == pytest.approx(2 * math.pi * CIRCLE_RADIUS_M / CIRCLE_PERIOD_S / 25, rel=0.05)


def test_start_publishes_obd_status_and_runs_a_thread():
    bus = TelemetryBus()
    got = []
    bus.subscribe_prefix("sensor/", lambda t, d: got.append((t, d)))
    bus.subscribe("event/obd_status", lambda t, d: got.append((t, d)))
    svc = SimService(bus, {"SIM_SENSOR_HZ": 50, "SIM_GPS_HZ": 25})
    svc.start()
    time.sleep(0.3)
    svc.stop()
    status = [d for t, d in got if t == "event/obd_status"]
    assert status and status[0]["connected"] is True and status[0]["via"] == "sim"
    assert len([1 for t, _ in got if t == "sensor/speed"]) >= 5
    n = len(got)
    time.sleep(0.1)
    assert len(got) == n                         # nothing after stop()


def test_rate_validation_and_config_defaults():
    for cfg in ({"SIM_SENSOR_HZ": 0}, {"SIM_GPS_HZ": 2001}, {"SIM_SENSOR_HZ": "6"}):
        with pytest.raises(ValueError):
            SimService(TelemetryBus(), cfg)
    assert config.SIM_SENSOR_HZ == 6 and config.SIM_GPS_HZ == 25


def test_factory_registered():
    from backend.cars import sources as S
    svc = S.FACTORIES["sim"](TelemetryBus(), {"type": "sim"}, {"SIM_SENSOR_HZ": 6, "SIM_GPS_HZ": 25})
    assert svc.channels() == set(SENSOR_KEYS)
