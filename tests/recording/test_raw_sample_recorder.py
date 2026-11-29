"""
Tests for backend/recording/raw_sample_recorder.py as a SessionRecorder:
nothing is written outside a session, every session gets its own
sesja_<date_time>_<kind>.csv (sensor,timestamp,value), the writer thread
drains what was queued before it stops.
"""
import csv
import os
import time

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.recording.raw_sample_recorder import RawSampleRecorder
from backend.sessions.model import SessionInfo

DRIVE = SessionInfo(kind="drive", car="corolla_hev")
RACE = SessionInfo(kind="race", car="corolla_hev", track_id="poznan", track_name="Tor Poznań")
T0 = time.mktime((2026, 10, 7, 14, 5, 9, 0, 0, -1))       # 2026-10-07 14:05:09 local time


class Clock:
    def __init__(self, t=T0):
        self.t = t

    def __call__(self):
        return self.t


def rows(path):
    with open(path, newline="") as f:
        return list(csv.reader(f))


def recorder(tmp_path, clock=None):
    bus = TelemetryBus()
    rec = RawSampleRecorder(bus, str(tmp_path), clock=clock or Clock())
    rec.start()
    return bus, rec


def test_nothing_is_written_outside_a_session(tmp_path):
    bus, rec = recorder(tmp_path)
    bus.publish("sensor/rpm", 900.0)
    rec.stop()
    assert os.listdir(tmp_path) == []


def test_a_session_writes_its_own_file_with_every_sample(tmp_path):
    clock = Clock()
    bus, rec = recorder(tmp_path, clock)
    bus.publish("sensor/rpm", 800.0)                  # before the session: not written
    rec.begin(DRIVE)
    assert rec.path == str(tmp_path / "sesja_2026-10-07_140509_drive.csv")
    clock.t = T0 + 0.5
    bus.publish("sensor/rpm", 900.0)
    clock.t = T0 + 0.6
    bus.publish("sensor/rpm", 900.0)                  # unchanged values are kept too
    bus.publish("event/gps_fix", {"fix": True})       # not a sensor
    clock.t = T0 + 0.7
    bus.publish("sensor/coolant_temp", 61.0)
    rec.end()
    assert rec.path is None
    bus.publish("sensor/rpm", 1000.0)                 # after the session: not written
    rec.stop()
    assert os.listdir(tmp_path) == ["sesja_2026-10-07_140509_drive.csv"]
    assert rows(tmp_path / "sesja_2026-10-07_140509_drive.csv") == [
        ["sensor", "timestamp", "value"],
        ["rpm", f"{T0 + 0.5:.3f}", "900.0"], ["rpm", f"{T0 + 0.6:.3f}", "900.0"],
        ["coolant_temp", f"{T0 + 0.7:.3f}", "61.0"]]


def test_each_session_gets_a_new_file(tmp_path):
    clock = Clock()
    bus, rec = recorder(tmp_path, clock)
    rec.begin(DRIVE)
    bus.publish("sensor/rpm", 900.0)
    rec.end()
    clock.t = T0 + 65
    rec.begin(RACE)
    bus.publish("sensor/rpm", 950.0)
    rec.begin(DRIVE)                                  # same second, a session already open
    bus.publish("sensor/rpm", 990.0)
    rec.stop()                                        # closes the open one too
    files = sorted(os.listdir(tmp_path))
    assert files == ["sesja_2026-10-07_140509_drive.csv", "sesja_2026-10-07_140614_drive.csv",
                     "sesja_2026-10-07_140614_race.csv"]
    assert [r[2] for r in rows(tmp_path / files[0])[1:]] == ["900.0"]
    assert [r[2] for r in rows(tmp_path / files[2])[1:]] == ["950.0"]
    assert [r[2] for r in rows(tmp_path / files[1])[1:]] == ["990.0"]


def test_same_second_same_kind_does_not_overwrite(tmp_path):
    bus, rec = recorder(tmp_path)
    rec.begin(DRIVE)
    bus.publish("sensor/rpm", 1.0)
    rec.end()
    rec.begin(DRIVE)
    bus.publish("sensor/rpm", 2.0)
    rec.end()
    rec.stop()
    assert sorted(os.listdir(tmp_path)) == ["sesja_2026-10-07_140509_drive.csv",
                                            "sesja_2026-10-07_140509_drive_2.csv"]
    assert rows(tmp_path / "sesja_2026-10-07_140509_drive_2.csv")[1][2] == "2.0"


def test_directory_is_created_and_an_unwritable_one_is_only_logged(tmp_path, capsys):
    bus, rec = recorder(tmp_path / "obd_logs")
    rec.begin(DRIVE)
    bus.publish("sensor/rpm", 1.0)
    rec.stop()
    assert len(os.listdir(tmp_path / "obd_logs")) == 1

    blocker = tmp_path / "not_a_dir"
    blocker.write_text("x")
    bus, rec = recorder(blocker)
    rec.begin(DRIVE)
    bus.publish("sensor/rpm", 1.0)
    rec.end()
    rec.stop()
    out = capsys.readouterr().out
    assert "cannot write" in out and "not_a_dir" in out


def test_queue_is_bounded(tmp_path):
    rec = RawSampleRecorder(TelemetryBus(), str(tmp_path), queue_max=3)
    rec.begin(DRIVE)                                  # the open request always fits
    for i in range(10):
        rec._on_sample("sensor/a", i)
    assert rec.dropped == 8
