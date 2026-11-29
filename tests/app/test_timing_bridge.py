from PySide6.QtCore import QCoreApplication

from backend.app.timing_bridge import TimingBridge
from backend.data_bus.telemetry_bus import TelemetryBus


class Clock:
    def __init__(self):
        self.now = 50.0

    def __call__(self):
        return self.now


def _pump():
    QCoreApplication.processEvents()


def test_race_strip_state_through_a_lap(qapp):
    bus, clock = TelemetryBus(), Clock()
    t = TimingBridge(bus, clock=clock)
    bus.publish("event/timing_reset", {"track": "Tor Poznań", "sectors": 3})
    _pump()
    assert t.armed and t.trackName == "Tor Poznań" and t.sectorCount == 3 and t.lap == 0
    assert t.lapTimeText == "—" and [s["state"] for s in t.sectors] == ["pending"] * 3
    bus.publish("event/lap_started", {"lap_num": 1, "t": 0.0})
    _pump()
    clock.now += 31.27
    t._tick()
    assert t.lap == 1 and t.lapTimeText == "31.2"
    bus.publish("event/sector_crossed", {"lap_num": 1, "sector": 1, "sector_time": 31.24})
    bus.publish("sensor/gps_delta_best", -0.42)
    _pump()
    assert [(s["label"], s["time"], s["state"]) for s in t.sectors] == [
        ("S1", "31.24", "done"), ("S2", "—", "current"), ("S3", "—", "pending")]
    assert t.deltaText == "−0.42"
    bus.publish("event/lap_completed", {"lap_num": 1, "lap_time": 102.31, "sectors": [31.24, 40.0, 31.07],
                                        "valid": True, "best_lap_time": 102.31})
    bus.publish("event/lap_started", {"lap_num": 2, "t": 102.31})
    _pump()
    assert t.lap == 2 and t.lastLapText == "1:42.31" and t.bestLapText == "1:42.31" and t.newBest
    assert [(s["time"], s["state"]) for s in t.sectors] == [("31.24", "current"), ("40.00", "previous"),
                                                             ("31.07", "previous")]
    clock.now += 3.0
    t._tick()
    assert not t.newBest
    bus.publish("event/timing_reset", {"track": None, "sectors": 1})
    _pump()
    assert not t.armed and t.lastLapText == "—"
    t.stop()


def test_events_from_another_thread_arrive_on_the_gui_thread(qapp):
    import threading
    bus = TelemetryBus()
    t = TimingBridge(bus)
    th = threading.Thread(target=lambda: bus.publish("event/timing_reset", {"track": "X", "sectors": 2}))
    th.start()
    th.join()
    assert not t.armed                               # not applied on the GPS thread…
    _pump()
    assert t.armed and t.sectorCount == 2            # …but once the GUI loop runs
    t.stop()


def test_no_certain_lap_yet_keeps_best_empty(qapp):
    """best_lap_time None (the timer's only lap so far was uncertain): the
    strip shows the last lap but no best, and no 'new best' flash."""
    bus, clock = TelemetryBus(), Clock()
    t = TimingBridge(bus, clock=clock)
    bus.publish("event/timing_reset", {"track": "Tor", "sectors": 1})
    bus.publish("event/lap_completed", {"lap_num": 1, "lap_time": 240.0, "sectors": [240.0],
                                        "valid": False, "best_lap_time": None})
    _pump()
    assert t.lastLapText == "4:00.00" and t.bestLapText == "—" and not t.newBest
    t.stop()
