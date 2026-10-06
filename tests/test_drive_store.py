"""
Tests for backend/recording/drive_store.py and tools/drive_export.py — values
go in through the bus callbacks, flush() writes them, drives follow the car's
data link, export reshapes them. Fake clock, temp DB, no threads.
"""
import importlib.util
import pathlib

import pytest

from backend.recording.drive_store import DriveStore, close_dangling, connect

_spec = importlib.util.spec_from_file_location(
    "drive_export", pathlib.Path(__file__).resolve().parents[1] / "tools" / "drive_export.py")
export = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(export)

GB = 10 ** 9


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


@pytest.fixture
def store(tmp_path):
    clock = Clock()
    free = {"bytes": 5 * GB}
    s = DriveStore(bus=None, path=str(tmp_path / "drives.db"), car="corolla_hev",
                   channels=[{"key": "steering_angle", "label": "Steering", "unit": "°", "source": "obd"}],
                   idle_secs=120, heartbeat_secs=1.0, clock=clock, free_bytes=lambda: free["bytes"])
    con = connect(s._path)
    return s, con, clock, free


def link(s, up):
    s._on_link("event/obd_status", {"connected": up, "state": "x"})


def drives(con):
    return con.execute("SELECT id, started_at, ended_at FROM drives ORDER BY id").fetchall()


def test_values_without_the_car_link_open_nothing(store):
    """Today's bug: a GPS logger reporting 'no fix' 25×/s with the car off
    opened endless drives."""
    s, con, clock, _ = store
    for i in range(100):
        clock.t = 1000 + i * 0.04
        s._on_sensor("sensor/gps_sats", 0)
        s._on_sensor("sensor/gps_hdop", 99.99)
    s.flush(con)
    assert drives(con) == []
    assert con.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 0


def test_link_up_opens_a_drive_and_records_samples_and_raw(store):
    s, con, clock, _ = store
    link(s, True)
    s._on_sensor("sensor/steering_angle", -34.5)
    s._on_raw("obd/raw", {"module": "7B0", "request": "2106", "hex": "8080788F"})
    clock.t += 0.2
    s._on_sensor("sensor/steering_angle", -30.0)
    s.flush(con)
    assert drives(con) == [(1, 1000.0, None)]
    assert con.execute("SELECT key, value FROM samples ORDER BY ts").fetchall() == [
        ("steering_angle", -34.5), ("steering_angle", -30.0)]
    assert con.execute("SELECT module, request, hex FROM raw_replies").fetchall() == [("7B0", "2106", "8080788F")]


def test_unchanged_values_are_stored_once_per_heartbeat(store):
    s, con, clock, _ = store
    link(s, True)
    for i in range(50):                                 # 2 s at 25 Hz, constant
        clock.t = 1000 + i * 0.04
        s._on_sensor("sensor/gps_sats", 0)
    clock.t = 1002.0
    s._on_sensor("sensor/gps_sats", 7)                  # a change is stored at once
    s.flush(con)
    ts = [t for (t,) in con.execute("SELECT ts FROM samples ORDER BY ts")]
    assert ts == pytest.approx([1000.0, 1001.0, 1002.0])


def test_brief_link_drop_keeps_one_drive_long_drop_ends_it(store):
    s, con, clock, _ = store
    link(s, True)
    s._on_sensor("sensor/obd_rpm", 800)
    s.flush(con)
    clock.t += 5
    link(s, False)                                      # adapter hiccup
    s.flush(con)
    clock.t += 10
    link(s, True)
    s._on_sensor("sensor/obd_rpm", 900)
    s.flush(con)
    assert [d[0] for d in drives(con)] == [1] and s.drive_id == 1
    clock.t += 1
    link(s, False)                                      # car switched off
    s.flush(con)
    clock.t += 121
    s.flush(con)
    assert drives(con) == [(1, 1000.0, 1015.0)]
    assert s.drive_id is None
    s._on_sensor("sensor/gps_sats", 0)                  # after the drive: not recorded
    s.flush(con)
    assert con.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 2


def test_low_disk_pauses_and_resumes_recording(store, capsys):
    s, con, clock, free = store
    free["bytes"] = 100 * 2 ** 20                       # 100 MB < 300 MB
    link(s, True)
    s._on_sensor("sensor/obd_rpm", 800)
    s.flush(con)
    assert drives(con) == [] and "recording paused" in capsys.readouterr().out
    free["bytes"] = 5 * GB
    clock.t += 31                                       # next disk check
    link(s, True)
    s._on_sensor("sensor/obd_rpm", 900)
    s.flush(con)
    assert len(drives(con)) == 1 and "resumed" in capsys.readouterr().out


def test_write_errors_do_not_kill_the_writer(store, capsys):
    s, con, clock, _ = store
    link(s, True)
    s.flush(con)
    con.execute("DROP TABLE samples")                   # every insert now fails
    s._on_sensor("sensor/obd_rpm", 800)
    s._safe_flush(con)                                  # logged, not raised
    assert "batch skipped" in capsys.readouterr().out


def test_queue_is_bounded(tmp_path):
    s = DriveStore(bus=None, path=str(tmp_path / "d.db"), car="x", queue_max=3)
    for i in range(10):
        s._on_sensor("sensor/a", i)
    assert s._q.qsize() == 3 and s.dropped == 7


def test_drives_left_open_are_closed_at_start(tmp_path):
    con = connect(str(tmp_path / "d.db"))
    con.execute("INSERT INTO drives(id, car, started_at) VALUES (1, 'x', 100.0)")
    con.execute("INSERT INTO samples VALUES (1, 150.0, 'a', 1.0)")
    con.execute("INSERT INTO raw_replies VALUES (1, 160.0, '7B0', '2106', 'AA')")
    con.execute("INSERT INTO drives(id, car, started_at) VALUES (2, 'x', 200.0)")   # no data at all
    con.execute("INSERT INTO drives(id, car, started_at, ended_at) VALUES (3, 'x', 300.0, 310.0)")
    assert close_dangling(con) == 2
    assert drives(con) == [(1, 100.0, 160.0), (2, 200.0, 200.0), (3, 300.0, 310.0)]


def test_bad_inputs_are_ignored(store):
    s, con, _, _ = store
    s._on_link("event/obd_status", {"connected": "yes"})
    s._on_link("event/obd_status", "up")
    s._on_sensor("sensor/a", "n/a")
    s._on_raw("obd/raw", "not a dict")
    assert s.flush(con) == 0


# ── export ────────────────────────────────────────────────────────────────────
def test_wide_export_forward_fills_on_grid(store):
    s, con, clock, _ = store
    link(s, True)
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
    s, con, clock, _ = store
    link(s, True)
    s._on_sensor("sensor/a", 1)
    clock.t += 0.1
    s._on_sensor("sensor/a", 2)
    s.flush(con)
    (did, car, start, end, n), = export.list_drives(con)
    assert (did, car, n) == (1, "corolla_hev", 2)


def test_prune_removes_only_drives_without_car_data(tmp_path):
    con = connect(str(tmp_path / "d.db"))
    for did in (1, 2, 3, 4):
        con.execute("INSERT INTO drives(id, car, started_at, ended_at) VALUES (?, 'x', 0, 1)", (did,))
    con.execute("INSERT INTO samples VALUES (1, 0.5, 'gps_sats', 0)")          # GPS status only → empty
    con.execute("INSERT INTO samples VALUES (2, 0.5, 'gps_sats', 0)")
    con.execute("INSERT INTO samples VALUES (2, 0.6, 'obd_rpm', 800)")         # has car data
    con.execute("INSERT INTO raw_replies VALUES (3, 0.5, '7B0', '2106', 'AA')") # raw reply only
    con.execute("INSERT INTO samples VALUES (4, 0.5, 'gpsXsats', 1)")          # LIKE '_' must not match X
    con.commit()
    assert export.empty_drives(con) == [1]
    export.prune(con, [1])
    assert [d for (d,) in con.execute("SELECT id FROM drives ORDER BY id")] == [2, 3, 4]
    assert con.execute("SELECT COUNT(*) FROM samples WHERE drive_id=1").fetchone()[0] == 0

