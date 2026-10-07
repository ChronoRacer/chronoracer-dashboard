from backend.modes.drive import DriveMode
from backend.modes.race import RaceMode
from backend.timing.base import LapResult
from backend.tracks.model import Gate, Track

TRACK = Track("poznan", "Tor Poznań", Gate((52.4170, 16.8105), (52.4172, 16.8109)))


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FakeSessions:
    def __init__(self):
        self.log = []

    def begin(self, info):
        self.log.append(("begin", info))

    def end(self):
        self.log.append(("end",))


class FakeTimer:
    def __init__(self):
        self.armed_with = None
        self.disarmed = 0

    def arm(self, track, sink):
        self.armed_with = (track, sink)

    def disarm(self):
        self.disarmed += 1

    def on_sample(self, sample):
        pass


class FakeFeed:
    def __init__(self):
        self.listeners = []

    def add_listener(self, fn):
        self.listeners.append(fn)

    def remove_listener(self, fn):
        self.listeners.remove(fn)


class NullSink:
    def reset(self, track): ...
    def lap_started(self, lap, t): ...
    def sector_completed(self, lap, sector, sector_time, t): ...
    def lap_completed(self, result): ...
    def progress(self, lap, distance_m, fraction, delta_s): ...


def test_drive_mode_session_and_idempotent_end():
    sessions, clock = FakeSessions(), Clock()
    mode = DriveMode(sessions, "corolla_hev", clock)
    assert mode.title == "Jazda" and not mode.running
    mode.begin()
    mode.begin()
    clock.now += 1421
    mode.end()
    mode.end()
    assert [e[0] for e in sessions.log] == ["begin", "end"]
    info = sessions.log[0][1]
    assert (info.kind, info.car, info.track_id) == ("drive", "corolla_hev", None)
    result = mode.result()
    assert (result.kind, result.duration_s, result.laps, result.best_lap) == ("drive", 1421, 0, None)


def test_race_mode_arms_timer_and_feeds_it_until_end():
    sessions, timer, feed, clock = FakeSessions(), FakeTimer(), FakeFeed(), Clock()
    mode = RaceMode(sessions, "corolla_hev", TRACK, timer, feed, NullSink(), clock)
    assert mode.title == "Wyścig · Tor Poznań"
    mode.begin()
    info = sessions.log[0][1]
    assert (info.kind, info.track_id, info.track_name) == ("race", "poznan", "Tor Poznań")
    track, sink = timer.armed_with
    assert track is TRACK and len(feed.listeners) == 1
    sink.lap_completed(LapResult(1, 104.2, (50.0, 54.2), True, 104.2, 0.0, 104.2))
    sink.lap_completed(LapResult(2, 102.31, (49.0, 53.31), True, 102.31, 104.2, 206.51))
    clock.now += 600
    mode.end()
    assert feed.listeners == [] and timer.disarmed == 1 and sessions.log[-1] == ("end",)
    result = mode.result()
    assert (result.laps, result.best_lap, result.duration_s) == (2, 102.31, 600)


def test_race_mode_end_closes_session_even_if_timer_fails():
    class BrokenTimer(FakeTimer):
        def disarm(self):
            raise RuntimeError("boom")

    sessions = FakeSessions()
    mode = RaceMode(sessions, "c", TRACK, BrokenTimer(), FakeFeed(), NullSink(), Clock())
    mode.begin()
    try:
        mode.end()
    except RuntimeError:
        pass
    assert sessions.log[-1] == ("end",) and not mode.running


def test_end_without_begin_does_nothing():
    sessions = FakeSessions()
    DriveMode(sessions, "c", Clock()).end()
    assert sessions.log == []
