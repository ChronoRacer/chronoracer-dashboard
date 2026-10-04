"""
Tests for backend/services/drive_store.py and tools/drive_export.py — values
go in through the bus callbacks, flush() writes them, drives split on idle
gaps, export reshapes them. Fake clock, temp DB, no threads.
"""
import importlib.util
import pathlib

import pytest

from services.drive_store import DriveStore, connect

_spec = importlib.util.spec_from_file_location(
    "drive_export", pathlib.Path(__file__).resolve().parents[1] / "tools" / "drive_export.py")
export = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(export)


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def store(tmp_path):
    clock = Clock()
    s = DriveStore(bus=None, path=str(tmp_path / "drives.db"), car="corolla_hev",
                   channels=[{"key": "steering_angle", "label": "Steering", "unit": "°", "source": "obd"}],
                   idle_secs=120, clock=clock)
    con = connect(s._path)
    return s, con, clock


def test_samples_and_raw_land_in_one_drive(store):
    s, con, clock = store
    s._on_sensor("sensor/steering_angle", -34.5)
    s._on_raw("obd/raw", {"module": "7B0", "request": "2106", "hex": "8080788F"})
    clock.t += 0.2
    s._on_sensor("sensor/steering_angle", -30.0)
    assert s.flush(con) == 3
    assert con.execute("SELECT id, car, ended_at FROM drives").fetchall() == [(1, "corolla_hev", None)]
    assert con.execute("SELECT key, value FROM samples ORDER BY ts").fetchall() == [
        ("steering_angle", -34.5), ("steering_angle", -30.0)]
    assert con.execute("SELECT module, request, hex FROM raw_replies").fetchall() == [("7B0", "2106", "8080788F")]


def test_idle_gap_splits_drives(store):
    s, con, clock = store
    s._on_sensor("sensor/obd_rpm", 800)
    clock.t += 300                      # car off for 5 min
    s._on_sensor("sensor/obd_rpm", 900)
    s.flush(con)
    drives = con.execute("SELECT id, started_at, ended_at FROM drives ORDER BY id").fetchall()
    assert drives == [(1, 1000.0, 1000.0), (2, 1300.0, None)]
    assert con.execute("SELECT drive_id, value FROM samples ORDER BY ts").fetchall() == [(1, 800), (2, 900)]


def test_drive_closes_when_nothing_arrives(store):
    s, con, clock = store
    s._on_sensor("sensor/obd_rpm", 800)
    s.flush(con)
    clock.t += 121
    s.flush(con)                        # empty queue, but idle too long
    assert con.execute("SELECT ended_at FROM drives").fetchone() == (1000.0,)
    assert s.drive_id is None


def test_non_numeric_values_are_ignored(store):
    s, con, _ = store
    s._on_sensor("sensor/obd_rpm", "n/a")
    s._on_raw("obd/raw", "not a dict")
    assert s.flush(con) == 0


def test_wide_export_forward_fills_on_grid(store):
    s, con, clock = store
    for dt, key, v in [(0.0, "a", 1), (0.0, "b", 10), (0.25, "a", 2), (0.5, "a", 3)]:
        clock.t = 1000.0 + dt
        s._on_sensor(f"sensor/{key}", v)
    s.flush(con)
    rows = list(export.wide_rows(con, 1, hz=10, keys=["a", "b"]))
    assert rows[0] == ["t_s", "time", "a", "b"]
    values = [(r[0], r[2], r[3]) for r in rows[1:]]
    assert values[0] == ("0.000", 1, 10)
    assert values[2] == ("0.200", 1, 10)       # a=2 only arrives at 0.25
    assert values[3] == ("0.300", 2, 10)
    assert values[-1] == ("0.500", 3, 10)


def test_list_drives_counts_samples(store):
    s, con, _ = store
    s._on_sensor("sensor/a", 1)
    s._on_sensor("sensor/a", 2)
    s.flush(con)
    (did, car, start, end, n), = export.list_drives(con)
    assert (did, car, n) == (1, "corolla_hev", 2)
