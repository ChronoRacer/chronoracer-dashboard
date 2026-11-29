"""
Tests for backend/timing/bus_sink.py — BusTimingSink publishes exactly the
topics and payloads of the spec (§2.5), including s1..s3 for the consumers
of the old lap timer (dash, uplink), and works end to end behind the timer.
"""
import pytest

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.timing.base import LapResult
from backend.timing.bus_sink import BusTimingSink
from backend.timing.gate_timer import GateLapTimer
from tests.timing.timing_track import LAP_M, SF_S, Drive, rect_track


class Spy:
    def __init__(self, bus):
        self.got = []
        bus.subscribe_prefix("event/", self._on)
        bus.subscribe_prefix("sensor/", self._on)

    def _on(self, topic, data):
        self.got.append((topic, data))

    def topics(self):
        return [t for t, _ in self.got]


def _sink():
    bus = TelemetryBus()
    return BusTimingSink(bus), Spy(bus)


def test_reset_names_the_track_and_its_sectors():
    sink, spy = _sink()
    sink.reset(rect_track())
    sink.reset(None)
    assert spy.got == [("event/timing_reset", {"track": "Prostokąt", "sectors": 3}),
                       ("event/timing_reset", {"track": None, "sectors": 0})]


def test_lap_started_and_sector_crossed():
    sink, spy = _sink()
    sink.lap_started(2, 1062.985)
    sink.sector_completed(2, 1, 20.25, 1083.235)
    assert spy.got == [("event/lap_started", {"lap_num": 2, "t": 1062.985}),
                       ("event/sector_crossed", {"lap_num": 2, "sector": 1, "sector_time": 20.25})]


def test_lap_completed_with_five_sectors_keeps_s1_to_s3():
    sink, spy = _sink()
    sink.lap_completed(LapResult(3, 101.5, (20.0, None, 25.5, 30.0, 26.0), False, 99.8, 10.0, 111.5))
    (topic, data), = spy.got
    assert topic == "event/lap_completed"
    assert data == {"lap_num": 3, "lap_time": 101.5, "sectors": [20.0, None, 25.5, 30.0, 26.0],
                    "s1": 20.0, "s2": None, "s3": 25.5, "valid": False, "certain": True,
                    "best_lap_time": 99.8}


def test_lap_completed_with_two_sectors_has_no_s3():
    sink, spy = _sink()
    sink.lap_completed(LapResult(1, 60.0, (20.0, 40.0), True, 60.0, 0.0, 60.0))
    data = spy.got[0][1]
    assert (data["s1"], data["s2"], data["s3"]) == (20.0, 40.0, None)
    assert data["sectors"] == [20.0, 40.0]


def test_progress_publishes_the_sensor_values_delta_only_when_known():
    sink, spy = _sink()
    sink.progress(1, 250.0, 0.25, None)
    sink.progress(2, 300.0, 0.3, -0.42)
    assert spy.got == [("sensor/gps_lap_distance", 250.0), ("sensor/gps_track_progress", 0.25),
                       ("sensor/gps_lap_distance", 300.0), ("sensor/gps_track_progress", 0.3),
                       ("sensor/gps_delta_best", -0.42)]


def test_timer_behind_the_bus_sink_end_to_end():
    bus = TelemetryBus()
    spy = Spy(bus)
    timer = GateLapTimer()
    timer.arm(rect_track(), BusTimingSink(bus))
    for s in Drive(40.3).to(2 * LAP_M + SF_S + 20, 20.0).samples():
        timer.on_sample(s)
    timer.disarm()
    events = [(t, d) for t, d in spy.got if t.startswith("event/")]
    assert [t for t, _ in events] == (
        ["event/timing_reset", "event/lap_started"]
        + ["event/sector_crossed"] * 3 + ["event/lap_completed", "event/lap_started"]
        + ["event/sector_crossed"] * 3 + ["event/lap_completed", "event/lap_started",
                                          "event/timing_reset"])
    laps = [d for t, d in events if t == "event/lap_completed"]
    assert [d["lap_num"] for d in laps] == [1, 2]
    assert laps[1]["lap_time"] == pytest.approx(60.0, abs=0.01)
    assert laps[1]["sectors"] == pytest.approx([20.0, 15.0, 25.0], abs=1e-6)
    assert [d["sector"] for t, d in events if t == "event/sector_crossed"] == [1, 2, 3, 1, 2, 3]
    deltas = [d for t, d in spy.got if t == "sensor/gps_delta_best"]
    assert deltas and all(abs(d) < 0.02 for d in deltas)       # lap 2 as fast as lap 1
    assert {t for t, _ in spy.got if t.startswith("sensor/")} == {
        "sensor/gps_lap_distance", "sensor/gps_track_progress", "sensor/gps_delta_best"}
