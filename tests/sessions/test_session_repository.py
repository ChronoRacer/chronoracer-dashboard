"""
Tests for backend/sessions/repository.py — SqliteSessionRepository reads the
drive store's file read-only: newest first, lap count and best lap from the
laps table, sectors from JSON; files from before sessions (no kind/track
columns, no laps) read as drives without laps; a missing or broken file is
an empty list, never an exception.
"""
import json
import os
import sqlite3

import pytest

from backend.recording.drive_store import connect
from backend.sessions.model import LapRecord, SessionSummary
from backend.sessions.repository import SqliteSessionRepository

OLD_DDL = """
CREATE TABLE drives (id INTEGER PRIMARY KEY, car TEXT NOT NULL, started_at REAL NOT NULL, ended_at REAL);
CREATE TABLE samples (drive_id INTEGER NOT NULL, ts REAL NOT NULL, key TEXT NOT NULL, value REAL NOT NULL);
"""
NEW_DDL = """
CREATE TABLE drives (id INTEGER PRIMARY KEY, car TEXT NOT NULL, started_at REAL NOT NULL, ended_at REAL,
                     kind TEXT, track_id TEXT, track_name TEXT);
CREATE TABLE samples (drive_id INTEGER NOT NULL, ts REAL NOT NULL, key TEXT NOT NULL, value REAL NOT NULL);
CREATE TABLE laps (drive_id INTEGER NOT NULL, lap_num INTEGER NOT NULL, lap_time REAL NOT NULL,
                   sectors TEXT NOT NULL, valid INTEGER NOT NULL, ended_at REAL NOT NULL);
"""
CERTAIN_DDL = NEW_DDL.replace("ended_at REAL NOT NULL);", "ended_at REAL NOT NULL, certain INTEGER NOT NULL DEFAULT 1);")

INSERT_LAP = "INSERT INTO laps(drive_id, lap_num, lap_time, sectors, valid, ended_at) VALUES "

def _db(path, ddl, drives=(), laps=()):
    con = sqlite3.connect(path)
    con.executescript(ddl)
    for row in drives:
        con.execute(f"INSERT INTO drives VALUES ({','.join('?' * len(row))})", row)
    for drive_id, lap_num, lap_time, sectors, valid, ended_at in laps:
        con.execute(INSERT_LAP + "(?,?,?,?,?,?)",
                    (drive_id, lap_num, lap_time, json.dumps(sectors), int(valid), ended_at))
    con.commit()
    con.close()
    return str(path)


def test_missing_file_lists_nothing_and_creates_nothing(tmp_path):
    path = tmp_path / "drives.db"
    repo = SqliteSessionRepository(str(path))
    assert repo.list() == [] and repo.laps(1) == []
    assert not path.exists()


def test_sessions_newest_first_with_lap_count_and_best(tmp_path):
    path = _db(tmp_path / "d.db", NEW_DDL, drives=[
        (1, "corolla_hev", 1000.0, 1600.0, "drive", None, None),
        (2, "corolla_hev", 2000.0, 2900.0, "race", "poznan", "Tor Poznań"),
        (3, "corolla_hev", 3000.0, None, "race", "most", "Autodrom Most"),   # still open
    ], laps=[
        (2, 1, 101.5, [30.1, 40.2, 31.2], True, 2200.0),
        (2, 2, 99.75, [29.9, None, 69.85], False, 2300.0),     # invalid, but the fastest
        (2, 3, 100.25, [30.0, 40.0, 30.25], True, 2400.0),
    ])
    sessions = SqliteSessionRepository(path).list()
    assert sessions == [
        SessionSummary(3, "race", "corolla_hev", "Autodrom Most", 3000.0, None, 0, None),
        SessionSummary(2, "race", "corolla_hev", "Tor Poznań", 2000.0, 2900.0, 3, 99.75),
        SessionSummary(1, "drive", "corolla_hev", None, 1000.0, 1600.0, 0, None),
    ]
    assert sessions[0].duration_s is None and sessions[1].duration_s == 900.0


def test_a_session_says_whether_its_values_were_recorded(tmp_path):
    path = _db(tmp_path / "d.db", NEW_DDL, drives=[(1, "corolla_hev", 1000.0, 1600.0, "drive", None, None),
                                                   (2, "corolla_hev", 2000.0, 2600.0, "drive", None, None)])
    con = sqlite3.connect(path)
    con.execute("INSERT INTO samples VALUES (2, 2001.0, 'rpm', 900.0)")
    con.commit()
    con.close()
    assert [(s.id, s.has_values) for s in SqliteSessionRepository(path).list()] == [(2, True), (1, False)]


def test_a_file_without_a_samples_table_has_no_values(tmp_path):
    path = _db(tmp_path / "d.db", "CREATE TABLE drives (id INTEGER PRIMARY KEY, car TEXT NOT NULL, "
                                  "started_at REAL NOT NULL, ended_at REAL);", drives=[(1, "mx5", 100.0, 200.0)])
    assert [s.has_values for s in SqliteSessionRepository(path).list()] == [False]


def test_limit_keeps_the_newest(tmp_path):
    path = _db(tmp_path / "d.db", NEW_DDL, drives=[
        (i, "x", 1000.0 * i, 1000.0 * i + 10, "drive", None, None) for i in range(1, 6)])
    assert [s.id for s in SqliteSessionRepository(path).list(limit=2)] == [5, 4]


def test_laps_in_order_with_sectors_from_json(tmp_path):
    path = _db(tmp_path / "d.db", NEW_DDL, drives=[(7, "x", 0.0, 500.0, "race", "t", "T")], laps=[
        (7, 2, 99.75, [29.9, None, 69.85], False, 300.0),
        (7, 1, 101.5, [30.1, 40.2, 31.2], True, 200.0),
        (8, 1, 50.0, [50.0], True, 900.0),                      # another session
    ])
    assert SqliteSessionRepository(path).laps(7) == [
        LapRecord(1, 101.5, (30.1, 40.2, 31.2), True, 200.0),
        LapRecord(2, 99.75, (29.9, None, 69.85), False, 300.0),
    ]
    assert SqliteSessionRepository(path).laps(99) == []


def test_malformed_sectors_read_as_none_or_nothing(tmp_path):
    path = _db(tmp_path / "d.db", NEW_DDL, drives=[(1, "x", 0.0, 1.0, "race", "t", "T")])
    con = sqlite3.connect(path)
    con.execute(INSERT_LAP + "(1, 1, 60.0, 'not json', 1, 100.0)")
    con.execute(INSERT_LAP + """(1, 2, 61.0, '[20.0, "x", null]', 1, 200.0)""")
    con.commit()
    con.close()
    assert [lap.sectors for lap in SqliteSessionRepository(path).laps(1)] == [(), (20.0, None, None)]


def test_old_schema_reads_as_drives_without_laps(tmp_path):
    """drives.db from before sessions: no kind/track columns, no laps table."""
    path = _db(tmp_path / "d.db", OLD_DDL, drives=[(1, "mx5", 100.0, 200.0), (2, "mx5", 300.0, None)])
    repo = SqliteSessionRepository(path)
    assert repo.list() == [SessionSummary(2, "drive", "mx5", None, 300.0, None, 0, None),
                           SessionSummary(1, "drive", "mx5", None, 100.0, 200.0, 0, None)]
    assert repo.laps(1) == []


def test_automatic_drive_without_a_kind_reads_as_a_drive(tmp_path):
    path = _db(tmp_path / "d.db", NEW_DDL, drives=[(1, "x", 0.0, 1.0, None, None, None)])
    assert SqliteSessionRepository(path).list()[0].kind == "drive"


def test_file_without_a_drives_table_lists_nothing(tmp_path):
    path = _db(tmp_path / "d.db", "CREATE TABLE other (x INTEGER);")
    assert SqliteSessionRepository(path).list() == []


def test_broken_file_lists_nothing(tmp_path, capsys):
    path = tmp_path / "d.db"
    path.write_bytes(b"this is not a database" * 100)
    repo = SqliteSessionRepository(str(path))
    assert repo.list() == [] and repo.laps(1) == []
    assert "d.db" in capsys.readouterr().out


def test_reading_never_writes(tmp_path):
    path = _db(tmp_path / "d.db", OLD_DDL, drives=[(1, "mx5", 100.0, 200.0)])
    os.chmod(path, 0o444)
    try:
        before = open(path, "rb").read()
        assert len(SqliteSessionRepository(path).list()) == 1
        assert open(path, "rb").read() == before                # no migration from the read side
    finally:
        os.chmod(path, 0o644)


def test_deleting_a_session_removes_everything_recorded_with_it(tmp_path):
    path = str(tmp_path / "drives.db")
    con = connect(path)
    for sid in (1, 2):
        con.execute("INSERT INTO drives(id, car, started_at, ended_at, kind) VALUES (?, 'corolla_hev', ?, ?, 'race')",
                    (sid, sid * 1000.0, sid * 1000.0 + 600))
        con.execute("INSERT INTO samples VALUES (?, ?, 'rpm', 900.0)", (sid, sid * 1000.0 + 1))
        con.execute("INSERT INTO raw_replies VALUES (?, ?, '7E8', '010C', '41 0C')", (sid, sid * 1000.0 + 1))
        con.execute(INSERT_LAP + "(?, 1, 60.0, '[]', 1, ?)", (sid, sid * 1000.0 + 61))
    con.commit()
    repo = SqliteSessionRepository(path)
    assert repo.delete(1) is True
    assert [s.id for s in repo.list()] == [2] and repo.laps(1) == []
    for table in ("drives", "samples", "raw_replies", "laps"):
        key = "id" if table == "drives" else "drive_id"
        assert [r for (r,) in con.execute(f"SELECT {key} FROM {table}")] == [2], table
    assert repo.delete(1) is False
    con.close()


def test_deleting_from_a_file_that_is_not_there_makes_none(tmp_path):
    path = tmp_path / "drives.db"
    assert SqliteSessionRepository(str(path)).delete(1) is False
    assert not path.exists()


def test_deleting_from_a_file_without_sessions_is_false(tmp_path):
    path = _db(tmp_path / "d.db", "CREATE TABLE other (x INTEGER);")
    assert SqliteSessionRepository(path).delete(1) is False


def test_a_file_that_cannot_be_written_is_an_oserror(tmp_path):
    path = _db(tmp_path / "d.db", NEW_DDL, drives=[(1, "x", 0.0, 1.0, "race", "t", "T")])
    os.chmod(path, 0o444)
    try:
        with pytest.raises(OSError):
            SqliteSessionRepository(path).delete(1)
        assert len(SqliteSessionRepository(path).list()) == 1
    finally:
        os.chmod(path, 0o644)


def _on_tracks(tmp_path):
    path = str(tmp_path / "drives.db")
    con = connect(path)
    for sid, track_id, name in ((1, "owal", "Owal"), (2, "owal", "Owal"), (3, "kolo", "Koło"), (4, None, None)):
        con.execute("INSERT INTO drives(id, car, started_at, ended_at, kind, track_id, track_name) "
                    "VALUES (?, 'symulator', ?, ?, ?, ?, ?)",
                    (sid, sid * 100.0, sid * 100.0 + 50, "race" if track_id else "drive", track_id, name))
    con.commit()
    con.close()
    return path


def test_sessions_on_a_track_are_counted_by_its_id(tmp_path):
    repo = SqliteSessionRepository(_on_tracks(tmp_path))
    assert (repo.count_on_track("owal"), repo.count_on_track("kolo"), repo.count_on_track("nie-ma")) == (2, 1, 0)
    assert repo.track_ids() == {"owal", "kolo"}


def test_renaming_a_track_renames_it_in_its_sessions_only(tmp_path):
    repo = SqliteSessionRepository(_on_tracks(tmp_path))
    assert repo.rename_track("owal", "Owal długi") == 2
    assert [(s.id, s.track_name) for s in repo.list()] == [(4, None), (3, "Koło"), (2, "Owal długi"),
                                                            (1, "Owal długi")]
    assert repo.rename_track("nie-ma", "X") == 0


def test_sessions_on_tracks_without_a_file_or_a_column(tmp_path):
    missing = SqliteSessionRepository(str(tmp_path / "nie-ma.db"))
    assert (missing.count_on_track("owal"), missing.track_ids(), missing.rename_track("owal", "X")) == (0, set(), 0)
    assert not (tmp_path / "nie-ma.db").exists()
    old = SqliteSessionRepository(_db(tmp_path / "old.db", OLD_DDL, drives=[(1, "mx5", 100.0, 200.0)]))
    assert (old.count_on_track("owal"), old.track_ids(), old.rename_track("owal", "X")) == (0, set(), 0)


def test_renaming_in_a_file_that_cannot_be_written_is_an_oserror(tmp_path):
    path = _on_tracks(tmp_path)
    os.chmod(path, 0o444)
    try:
        with pytest.raises(OSError):
            SqliteSessionRepository(path).rename_track("owal", "X")
    finally:
        os.chmod(path, 0o644)


def test_reads_a_database_the_writer_keeps_open_in_wal_mode(tmp_path):
    path = _db(tmp_path / "d.db", NEW_DDL, drives=[(1, "x", 0.0, 1.0, "race", "t", "T")])
    writer = sqlite3.connect(path)
    writer.execute("PRAGMA journal_mode=WAL")
    writer.execute(INSERT_LAP + "(1, 1, 60.0, '[60.0]', 1, 100.0)")
    writer.commit()
    try:
        assert SqliteSessionRepository(path).list()[0].lap_count == 1
        writer.execute(INSERT_LAP + "(1, 2, 59.0, '[59.0]', 1, 200.0)")   # not committed
        assert SqliteSessionRepository(path).list()[0].best_lap == pytest.approx(60.0)
    finally:
        writer.rollback()
        writer.close()


def test_an_uncertain_lap_is_never_the_sessions_best(tmp_path):
    """The shortest lap here is one whose start/finish crossing was in doubt
    (laps.certain 0): the list's best skips it, the laps say so."""
    path = _db(tmp_path / "d.db", CERTAIN_DDL, drives=[(1, "x", 0.0, 900.0, "race", "t", "T")], laps=[
        (1, 1, 101.5, [50.0, 51.5], True, 200.0),
        (1, 2, 88.0, [44.0, 44.0], False, 300.0),
    ])
    con = sqlite3.connect(path)
    con.execute("UPDATE laps SET certain = 0 WHERE lap_num = 2")
    con.commit()
    con.close()
    repo = SqliteSessionRepository(path)
    assert repo.list()[0].best_lap == 101.5
    assert [(lap.lap_number, lap.certain) for lap in repo.laps(1)] == [(1, True), (2, False)]


def test_the_lists_best_lap_is_the_models_best_lap(tmp_path):
    """The list computes the best lap in SQL, the lap table with
    sessions.model.best_lap(): both must name the same lap."""
    from backend.sessions.model import best_lap
    path = _db(tmp_path / "d.db", CERTAIN_DDL, drives=[(1, "x", 0.0, 900.0, "race", "t", "T")], laps=[
        (1, 1, 101.5, [50.0, 51.5], True, 200.0),
        (1, 2, 88.0, [44.0, 44.0], False, 300.0),            # uncertain below: never the best
        (1, 3, 99.0, [49.0, None], False, 400.0),            # a missed sector gate: still counts
    ])
    con = sqlite3.connect(path)
    con.execute("UPDATE laps SET certain = 0 WHERE lap_num = 2")
    con.commit()
    con.close()
    repo = SqliteSessionRepository(path)
    assert repo.list()[0].best_lap == best_lap(repo.laps(1)).lap_time == 99.0
