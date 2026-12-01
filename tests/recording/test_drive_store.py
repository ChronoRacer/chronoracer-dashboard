"""
Tests for backend/recording/drive_store.py and tools/drive_export.py — values
go in through the bus callbacks, flush() writes them; drives follow the car's
data link (trigger topic) or explicit sessions (begin/end, with their laps);
old files upgrade in place; export reshapes them. Fake clock and temp DB —
a few end-to-end tests run the real writer thread on a real bus.
"""
import importlib.util
import json
import pathlib
import sqlite3

import pytest

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.recording.drive_store import DriveStore, close_dangling, connect
from backend.sessions.model import SessionInfo, SessionSummary
from backend.sessions.repository import SqliteSessionRepository

_spec = importlib.util.spec_from_file_location(
    "drive_export", pathlib.Path(__file__).resolve().parents[2] / "tools" / "drive_export.py")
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
    """A GPS logger reporting 'no fix' 25×/s with the car off
    opened endless drives."""
    s, con, clock, _ = store
    for i in range(100):
        clock.t = 1000 + i * 0.04
        s._on_sensor("sensor/gps_sats", 0)
        s._on_sensor("sensor/gps_pdop", 99.99)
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
    s._on_sensor("sensor/rpm", 800)
    s.flush(con)
    clock.t += 5
    link(s, False)                                      # adapter hiccup
    s.flush(con)
    clock.t += 10
    link(s, True)
    s._on_sensor("sensor/rpm", 900)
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
    s._on_sensor("sensor/rpm", 800)
    s.flush(con)
    assert drives(con) == [] and "recording paused" in capsys.readouterr().out
    free["bytes"] = 5 * GB
    clock.t += 31                                       # next disk check
    link(s, True)
    s._on_sensor("sensor/rpm", 900)
    s.flush(con)
    assert len(drives(con)) == 1 and "resumed" in capsys.readouterr().out


def test_write_errors_do_not_kill_the_writer(store, capsys):
    s, con, clock, _ = store
    link(s, True)
    s.flush(con)
    con.execute("DROP TABLE samples")                   # every insert now fails
    s._on_sensor("sensor/rpm", 800)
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
    con.execute("INSERT INTO samples VALUES (2, 0.6, 'rpm', 800)")         # has car data
    con.execute("INSERT INTO raw_replies VALUES (3, 0.5, '7B0', '2106', 'AA')") # raw reply only
    con.execute("INSERT INTO samples VALUES (4, 0.5, 'gpsXsats', 1)")          # LIKE '_' must not match X
    con.commit()
    assert export.empty_drives(con) == [1]
    export.prune(con, [1])
    assert [d for (d,) in con.execute("SELECT id FROM drives ORDER BY id")] == [2, 3, 4]
    assert con.execute("SELECT COUNT(*) FROM samples WHERE drive_id=1").fetchone()[0] == 0



# ── explicit sessions (SessionRecorder) ─────────────────────────────────────
DRIVE = SessionInfo(kind="drive", car="corolla_hev")
RACE = SessionInfo(kind="race", car="corolla_hev", track_id="poznan", track_name="Tor Poznań")


@pytest.fixture
def sessions(tmp_path):
    """A store recording explicit sessions only (trigger_topic=None, as bootstrap.run() runs it)."""
    clock = Clock()
    free = {"bytes": 5 * GB}
    s = DriveStore(bus=None, path=str(tmp_path / "drives.db"), car="corolla_hev",
                   trigger_topic=None, clock=clock, free_bytes=lambda: free["bytes"])
    con = connect(s._path)
    return s, con, clock, free

INSERT_LAP = "INSERT INTO laps(drive_id, lap_num, lap_time, sectors, valid, ended_at) VALUES "

def lap_event(s, num, lap_time, sectors, valid=True, **extra):
    s._on_lap("event/lap_completed", {
        "lap_num": num, "lap_time": lap_time, "sectors": sectors,
        "valid": valid, "best_lap_time": lap_time, **extra})


def session_rows(con):
    return con.execute("SELECT id, car, started_at, ended_at, kind, track_id, track_name "
                       "FROM drives ORDER BY id").fetchall()


def test_begin_opens_a_session_with_kind_and_track_and_end_closes_it(sessions):
    s, con, clock, _ = sessions
    s.begin(RACE)
    clock.t += 0.5
    s._on_sensor("sensor/rpm", 2500)
    clock.t += 600
    s.end()
    s.flush(con)
    assert session_rows(con) == [(1, "corolla_hev", 1000.0, 1600.5, "race", "poznan", "Tor Poznań")]
    assert con.execute("SELECT drive_id, ts, key, value FROM samples").fetchall() == [(1, 1000.5, "rpm", 2500.0)]
    assert s.drive_id is None


def test_laps_are_stored_with_their_session(sessions):
    s, con, clock, _ = sessions
    s.begin(RACE)
    clock.t = 1101.5
    lap_event(s, 1, 101.5, [30.1, 40.2, 31.2])
    clock.t = 1201.25
    lap_event(s, 2, 99.75, [29.9, None, 69.85], valid=False)
    s.end()
    s.flush(con)
    rows = con.execute("SELECT drive_id, lap_num, lap_time, sectors, valid, ended_at FROM laps "
                       "ORDER BY lap_num").fetchall()
    assert rows == [(1, 1, 101.5, "[30.1, 40.2, 31.2]", 1, 1101.5),
                    (1, 2, 99.75, "[29.9, null, 69.85]", 0, 1201.25)]
    assert json.loads(rows[1][3]) == [29.9, None, 69.85]


def test_laps_outside_a_session_and_malformed_laps_are_dropped(sessions):
    s, con, clock, _ = sessions
    lap_event(s, 1, 60.0, [60.0])                      # no session open
    s.begin(DRIVE)
    for bad in ("x", {"lap_num": 1}, {"lap_num": "one", "lap_time": 60.0, "sectors": [], "valid": True},
                {"lap_num": 1, "lap_time": float("nan"), "sectors": [], "valid": True},
                {"lap_num": 1, "lap_time": 60.0, "sectors": "fast", "valid": True}):
        s._on_lap("event/lap_completed", bad)
    s.flush(con)
    assert con.execute("SELECT COUNT(*) FROM laps").fetchone()[0] == 0


def test_begin_and_end_keep_their_place_among_the_samples(sessions):
    """One flush holding a sample before the session, the session, and a
    sample after it: only the middle one is the session's."""
    s, con, clock, _ = sessions
    s._on_sensor("sensor/rpm", 800)
    clock.t += 1
    s.begin(DRIVE)
    clock.t += 1
    s._on_sensor("sensor/rpm", 900)
    clock.t += 1
    s.end()
    clock.t += 1
    s._on_sensor("sensor/rpm", 1000)
    s.flush(con)
    assert session_rows(con) == [(1, "corolla_hev", 1001.0, 1003.0, "drive", None, None)]
    assert con.execute("SELECT value FROM samples").fetchall() == [(900.0,)]


def test_begin_while_a_session_is_open_closes_it_first(sessions):
    s, con, clock, _ = sessions
    s.begin(DRIVE)
    s._on_sensor("sensor/rpm", 800)
    clock.t += 300
    s.begin(RACE)
    s._on_sensor("sensor/rpm", 900)
    s.flush(con)
    assert [r[:5] for r in session_rows(con)] == [(1, "corolla_hev", 1000.0, 1300.0, "drive"),
                                                  (2, "corolla_hev", 1300.0, None, "race")]
    assert con.execute("SELECT drive_id, value FROM samples ORDER BY ts").fetchall() == [(1, 800.0), (2, 900.0)]


def test_end_without_a_session_does_nothing(sessions):
    s, con, clock, _ = sessions
    s.end()
    s.begin(DRIVE)
    s.end()
    s.end()
    s.flush(con)
    assert len(session_rows(con)) == 1


def test_session_car_comes_from_the_session(sessions):
    s, con, _, _ = sessions
    s.begin(SessionInfo(kind="drive", car="sim"))
    s.flush(con)
    assert session_rows(con)[0][1] == "sim"


def test_low_disk_still_records_the_session_and_its_laps_but_no_samples(sessions):
    s, con, clock, free = sessions
    free["bytes"] = 100 * 2 ** 20
    s.begin(RACE)
    s._on_sensor("sensor/rpm", 800)
    lap_event(s, 1, 61.0, [61.0])
    s.end()
    s.flush(con)
    assert len(session_rows(con)) == 1
    assert con.execute("SELECT COUNT(*) FROM laps").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 0


def test_session_events_are_never_dropped_by_a_full_queue(tmp_path):
    s = DriveStore(bus=None, path=str(tmp_path / "d.db"), car="x", trigger_topic=None, queue_max=3)
    for i in range(10):
        s._on_sensor("sensor/a", i)
    s.begin(DRIVE)
    lap_event(s, 1, 60.0, [60.0])
    s.end()
    assert s.dropped == 7 and s._q.qsize() == 6


def test_with_a_trigger_an_explicit_session_outlives_the_link(store):
    """Automatic drives (trigger topic set) and explicit sessions together:
    begin() takes over from the automatic drive, the link going down doesn't
    end the session, end() does."""
    s, con, clock, _ = store
    link(s, True)
    s._on_sensor("sensor/rpm", 800)
    clock.t += 10
    s.begin(RACE)
    link(s, False)
    s.flush(con)
    clock.t += 500                                      # far beyond idle_secs
    s.flush(con)
    assert s.drive_id == 2
    link(s, True)                                       # doesn't open another drive
    s.end()
    s.flush(con)
    assert [r[2:5] for r in session_rows(con)] == [(1000.0, 1010.0, None), (1010.0, 1510.0, "race")]


OLD_SCHEMA = """
CREATE TABLE drives (id INTEGER PRIMARY KEY, car TEXT NOT NULL, started_at REAL NOT NULL, ended_at REAL);
CREATE TABLE channels (key TEXT PRIMARY KEY, label TEXT, unit TEXT, source TEXT);
CREATE TABLE samples (drive_id INTEGER NOT NULL REFERENCES drives(id), ts REAL NOT NULL,
                      key TEXT NOT NULL, value REAL NOT NULL);
CREATE INDEX samples_drive_key_ts ON samples(drive_id, key, ts);
CREATE TABLE raw_replies (drive_id INTEGER NOT NULL REFERENCES drives(id), ts REAL NOT NULL,
                          module TEXT NOT NULL, request TEXT NOT NULL, hex TEXT NOT NULL);
CREATE INDEX raw_drive_ts ON raw_replies(drive_id, ts);
"""


def test_old_database_is_upgraded_in_place(tmp_path):
    """A drives.db from before sessions: the new columns and the laps table
    are added, a drive left open is closed, nothing is lost."""
    path = str(tmp_path / "drives.db")
    old = sqlite3.connect(path)
    old.executescript(OLD_SCHEMA)
    old.execute("INSERT INTO drives(id, car, started_at, ended_at) VALUES (1, 'mx5', 100.0, 150.0)")
    old.execute("INSERT INTO drives(id, car, started_at) VALUES (2, 'corolla_hev', 200.0)")    # open
    old.executemany("INSERT INTO samples VALUES (?, ?, ?, ?)",
                    [(1, 120.0, "rpm", 800.0), (2, 210.0, "rpm", 900.0), (2, 250.0, "rpm", 950.0)])
    old.execute("INSERT INTO raw_replies VALUES (2, 240.0, '7E8', '010C', '41 0C 0E 10')")
    old.commit()
    old.close()

    s = DriveStore(TelemetryBus(), path, car="corolla_hev", trigger_topic=None, flush_secs=0.01)
    s.start()
    s.stop()

    con = sqlite3.connect(path)
    cols = [row[1] for row in con.execute("PRAGMA table_info(drives)")]
    assert cols == ["id", "car", "started_at", "ended_at", "kind", "track_id", "track_name"]
    assert con.execute("SELECT id, car, started_at, ended_at, kind FROM drives ORDER BY id").fetchall() == [
        (1, "mx5", 100.0, 150.0, None), (2, "corolla_hev", 200.0, 250.0, None)]
    assert con.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 3
    assert con.execute("SELECT COUNT(*) FROM raw_replies").fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM laps").fetchone()[0] == 0
    assert SqliteSessionRepository(path).list()[0] == SessionSummary(
        2, "drive", "corolla_hev", None, 200.0, 250.0, 0, None, has_values=True)


def test_session_open_at_shutdown_ends_at_shutdown(tmp_path):
    clock = Clock(1000.0)
    path = str(tmp_path / "d.db")
    s = DriveStore(TelemetryBus(), path, car="x", trigger_topic=None, flush_secs=0.01, clock=clock)
    s.begin(RACE)
    clock.t = 1900.0                                    # no samples; the app closes 15 min later
    s.start()
    s.stop()
    con = sqlite3.connect(path)
    assert con.execute("SELECT started_at, ended_at FROM drives").fetchall() == [(1000.0, 1900.0)]


def test_stop_without_start_is_harmless(tmp_path):
    DriveStore(bus=None, path=str(tmp_path / "d.db"), car="x").stop()


def test_dangling_session_closes_at_its_last_lap(tmp_path):
    con = connect(str(tmp_path / "d.db"))
    con.execute("INSERT INTO drives(id, car, started_at, kind) VALUES (1, 'x', 100.0, 'race')")
    con.execute("INSERT INTO samples VALUES (1, 150.0, 'rpm', 800.0)")
    con.execute(INSERT_LAP + "(1, 1, 60.0, '[60.0]', 1, 170.0)")
    assert close_dangling(con) == 1
    assert con.execute("SELECT ended_at FROM drives").fetchone() == (170.0,)


def test_sessions_on_the_bus_end_to_end(tmp_path):
    """The real thread and bus: the OBD link opens nothing, a session records
    samples and laps, and the Sessions screen's repository reads it back."""
    bus = TelemetryBus()
    path = str(tmp_path / "drives.db")
    s = DriveStore(bus, path, car="corolla_hev", trigger_topic=None, flush_secs=0.01)
    s.start()
    bus.publish("event/obd_status", {"connected": True, "state": "x"})
    bus.publish("sensor/rpm", 800.0)
    s.begin(RACE)
    bus.publish("sensor/rpm", 900.0)
    bus.publish("event/lap_completed", {"lap_num": 1, "lap_time": 101.5, "sectors": [30.1, None, 71.4],
                                        "valid": False,
                                        "best_lap_time": 101.5})
    bus.publish("event/lap_completed", {"lap_num": 2, "lap_time": 99.25, "sectors": [29.0, 40.0, 30.25],
                                        "valid": True,
                                        "best_lap_time": 99.25})
    s.end()
    bus.publish("sensor/rpm", 1000.0)
    s.stop()
    repo = SqliteSessionRepository(path)
    summary, = repo.list()
    assert (summary.kind, summary.track_name, summary.lap_count, summary.best_lap) == (
        "race", "Tor Poznań", 2, 99.25)
    assert summary.ended_at is not None
    laps = repo.laps(summary.id)
    assert [(lap.lap_number, lap.sectors, lap.valid) for lap in laps] == [
        (1, (30.1, None, 71.4), False), (2, (29.0, 40.0, 30.25), True)]
    con = sqlite3.connect(path)
    assert con.execute("SELECT value FROM samples").fetchall() == [(900.0,)]


def test_without_values_a_session_keeps_its_laps_and_nothing_else(tmp_path):
    """values=False (bootstrap.run() without DRIVE_STORE_ENABLED): the session
    and its laps reach the Sessions screen; no value, raw reply or channel is
    written."""
    bus = TelemetryBus()
    path = str(tmp_path / "drives.db")
    s = DriveStore(bus, path, car="corolla_hev", trigger_topic=None, values=False, flush_secs=0.01,
                   channels=[{"key": "rpm", "label": "RPM", "unit": "rpm", "source": "obd"}])
    s.start()
    s.begin(RACE)
    bus.publish("sensor/rpm", 900.0)
    bus.publish("obd/raw", {"module": "7E0", "request": "2101", "hex": "6101"})
    bus.publish("event/lap_completed", {"lap_num": 1, "lap_time": 101.5, "sectors": [30.1, 71.4], "valid": True})
    s.end()
    s.stop()
    summary, = SqliteSessionRepository(path).list()
    assert (summary.kind, summary.track_name, summary.lap_count, summary.best_lap) == ("race", "Tor Poznań", 1, 101.5)
    assert summary.ended_at is not None
    con = sqlite3.connect(path)
    assert [con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("samples", "raw_replies", "channels")] == [0, 0, 0]


def test_export_prune_never_drops_a_session_the_driver_started(tmp_path):
    """Only automatic drives (kind NULL) with no car data are prunable. A race
    or drive started from the menu stays even with GPS data only and no lap —
    race data is not deleted from the car (review 2026-10-07)."""
    con = connect(str(tmp_path / "d.db"))
    con.execute("INSERT INTO drives(id, car, started_at, ended_at, kind) VALUES (1, 'x', 0, 1, 'race')")
    con.execute("INSERT INTO drives(id, car, started_at, ended_at) VALUES (2, 'x', 0, 1)")
    con.execute("INSERT INTO samples VALUES (1, 0.5, 'gps_sats', 9)")          # GPS only, no laps
    con.execute("INSERT INTO samples VALUES (2, 0.5, 'gps_sats', 9)")          # GPS only, automatic
    con.commit()
    assert export.empty_drives(con) == [2]
    con.execute(INSERT_LAP + "(2, 1, 61.0, '[61.0]', 1, 0.9)")
    export.prune(con, [2])                                                     # its laps go with it
    assert con.execute("SELECT id FROM drives").fetchall() == [(1,)]
    assert con.execute("SELECT drive_id FROM laps").fetchall() == []


def test_an_uncertain_lap_is_stored_as_such(sessions):
    """`certain` from the lap event (False: a start/finish crossing in doubt);
    an event without it — an older timer — is a certain lap."""
    s, con, clock, _ = sessions
    s.begin(RACE)
    lap_event(s, 1, 201.0, [100.0, 101.0], valid=False, certain=False)
    lap_event(s, 2, 100.5, [50.0, 50.5])
    s.end()
    s.flush(con)
    assert con.execute("SELECT lap_num, valid, certain FROM laps ORDER BY lap_num").fetchall() == [
        (1, 0, 0), (2, 1, 1)]


def test_a_laps_table_from_before_certain_gets_the_column(tmp_path):
    import sqlite3
    path = str(tmp_path / "d.db")
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE drives (id INTEGER PRIMARY KEY, car TEXT NOT NULL, started_at REAL NOT NULL, ended_at REAL);
        CREATE TABLE laps (drive_id INTEGER NOT NULL, lap_num INTEGER NOT NULL, lap_time REAL NOT NULL,
                           sectors TEXT NOT NULL, valid INTEGER NOT NULL, ended_at REAL NOT NULL);
        INSERT INTO drives VALUES (1, 'x', 0, 10);
        INSERT INTO laps VALUES (1, 1, 60.0, '[60.0]', 1, 5.0);""")              # the old six columns
    old.commit()
    old.close()
    con = connect(path)
    assert con.execute("SELECT lap_num, certain FROM laps").fetchall() == [(1, 1)]
    con.close()
