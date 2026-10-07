"""
Tests for backend/sessions/manager.py — one place starts and ends a session
on every recorder; a broken recorder doesn't stop the others.
"""
import pytest

from backend.sessions.manager import SessionManager
from backend.sessions.model import SessionInfo

DRIVE = SessionInfo(kind="drive", car="corolla_hev")
RACE = SessionInfo(kind="race", car="corolla_hev", track_id="poznan", track_name="Tor Poznań")


class Recorder:
    def __init__(self, name, log, fail=()):
        self.name, self.log, self.fail = name, log, fail

    def begin(self, info):
        self.log.append((self.name, "begin", info.kind))
        if "begin" in self.fail:
            raise RuntimeError(f"{self.name} cannot begin")

    def end(self):
        self.log.append((self.name, "end"))
        if "end" in self.fail:
            raise RuntimeError(f"{self.name} cannot end")


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_begin_starts_every_recorder_and_remembers_the_session():
    log = []
    manager = SessionManager([Recorder("db", log), Recorder("csv", log)], clock=Clock(1234.5))
    assert manager.active is None and manager.started_at is None
    manager.begin(RACE)
    assert log == [("db", "begin", "race"), ("csv", "begin", "race")]
    assert manager.active == RACE and manager.started_at == 1234.5


def test_end_ends_every_recorder_and_returns_the_session():
    log = []
    manager = SessionManager([Recorder("db", log), Recorder("csv", log)])
    manager.begin(DRIVE)
    log.clear()
    assert manager.end() == DRIVE
    assert log == [("db", "end"), ("csv", "end")]
    assert manager.active is None and manager.started_at is None


def test_end_without_a_session_does_nothing():
    log = []
    manager = SessionManager([Recorder("db", log)])
    assert manager.end() is None
    manager.begin(DRIVE)
    manager.end()
    assert manager.end() is None
    assert log == [("db", "begin", "drive"), ("db", "end")]


def test_begin_while_a_session_runs_ends_it_first():
    log = []
    clock = Clock(100.0)
    manager = SessionManager([Recorder("db", log), Recorder("csv", log)], clock=clock)
    manager.begin(DRIVE)
    clock.t = 200.0
    manager.begin(RACE)
    assert log == [("db", "begin", "drive"), ("csv", "begin", "drive"),
                   ("db", "end"), ("csv", "end"),
                   ("db", "begin", "race"), ("csv", "begin", "race")]
    assert manager.active == RACE and manager.started_at == 200.0


@pytest.mark.parametrize("fail", ["begin", "end"])
def test_a_failing_recorder_does_not_stop_the_others(fail, capsys):
    log = []
    manager = SessionManager([Recorder("db", log, fail=(fail,)), Recorder("csv", log)])
    manager.begin(DRIVE)
    assert manager.end() == DRIVE
    assert ("csv", "begin", "drive") in log and ("csv", "end") in log
    assert manager.active is None
    assert f"db cannot {fail}" in capsys.readouterr().out


def test_no_recorders_still_tracks_the_session():
    manager = SessionManager([], clock=Clock(5.0))
    manager.begin(DRIVE)
    assert manager.active == DRIVE and manager.started_at == 5.0
    assert manager.end() == DRIVE
