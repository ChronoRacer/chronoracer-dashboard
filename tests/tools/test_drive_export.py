"""tools/drive_export.py on drives recorded before the 2026-10-06 channel
rename: old keys come out under their new names; and from the command line:
a session's laps to a file, and the exported files deleted again."""
import os
import sqlite3
import sys

from backend.recording.drive_store import connect
from tools.drive_export import long_rows, main, wide_rows


def _db():
    con = sqlite3.connect(":memory:")
    con.execute("CREATE TABLE samples (drive_id INTEGER, ts REAL, key TEXT, value REAL)")
    con.executemany("INSERT INTO samples VALUES (1, ?, ?, ?)", [
        (100.0, "rpm", 900), (100.0, "coolant_temp", 80), (100.1, "rpm", 950)])
    return con


def test_wide_export_uses_new_names_for_old_drives():
    rows = list(wide_rows(_db(), 1, 10.0, None))
    assert rows[0] == ["t_s", "time", "coolant_temp", "rpm"]
    assert rows[1][2:] == [80, 900] and rows[2][2:] == [80, 950]


def test_wide_export_key_filter_matches_old_samples():
    rows = list(wide_rows(_db(), 1, 10.0, ["rpm"]))
    assert rows[0][2:] == ["rpm"] and rows[1][2] == 900


def test_long_export_renames():
    assert [r[1] for r in long_rows(_db(), 1)] == ["rpm", "coolant_temp", "rpm"]


def _run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["drive_export.py", *args])
    main()


def test_laps_to_a_file_next_to_the_database_and_deleted_again(tmp_path, monkeypatch, capsys):
    db = str(tmp_path / "drives.db")
    con = connect(db)
    con.execute("INSERT INTO drives(id, car, started_at, ended_at, kind) VALUES (2, 'corolla_hev', 1000, 1600, 'race')")
    con.execute("INSERT INTO laps(drive_id, lap_num, lap_time, sectors, valid, certain, ended_at) "
                "VALUES (2, 1, 101.5, '[30.1, 71.4]', 1, 1, 1101.5)")
    con.execute("INSERT INTO samples(drive_id, ts, key, value) VALUES (2, 1000.0, 'rpm', 900.0)")
    con.commit()
    con.close()
    _run(monkeypatch, "2", "--laps", "--db", db)
    _run(monkeypatch, "2", "--db", db)
    laps, wide = str(tmp_path / "drive_2_laps.csv"), str(tmp_path / "drive_2_wide.csv")
    assert open(laps).read().splitlines()[0] == "lap,time_s,s1,s2,valid,certain,ended"
    assert open(wide).read().splitlines()[0] == "t_s,time,rpm"
    capsys.readouterr()
    _run(monkeypatch, "--delete-exports", "--db", db)
    out = capsys.readouterr().out
    assert not os.path.exists(laps) and not os.path.exists(wide) and os.path.isfile(db)
    assert "drive_2_laps.csv" in out and "drive_2_wide.csv" in out


def test_deleting_exports_makes_no_database(tmp_path, monkeypatch, capsys):
    db = tmp_path / "nie-ma" / "drives.db"
    _run(monkeypatch, "--delete-exports", "--db", str(db))
    assert not db.exists() and not db.parent.exists()
    assert "no exported files" in capsys.readouterr().out


def test_pruning_also_deletes_the_pruned_drives_files(tmp_path, monkeypatch, capsys):
    """A pruned drive's id can be given to the next session: its files must
    not be left to look like that session's."""
    db = str(tmp_path / "drives.db")
    con = connect(db)
    con.execute("INSERT INTO drives(id, car, started_at, ended_at) VALUES (1, 'x', 0, 1)")
    con.execute("INSERT INTO drives(id, car, started_at, ended_at) VALUES (2, 'x', 0, 1)")
    con.execute("INSERT INTO samples VALUES (2, 0.5, 'rpm', 800)")
    con.commit()
    con.close()
    for name in ("drive_1_wide.csv", "drive_1_raw.csv", "drive_2_wide.csv"):
        (tmp_path / name).write_text("")
    _run(monkeypatch, "--prune-empty", "--yes", "--db", db)
    assert sorted(p.name for p in tmp_path.glob("drive_*.csv")) == ["drive_2_wide.csv"]
