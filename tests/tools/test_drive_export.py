"""tools/drive_export.py on drives recorded before the 2026-10-06 channel
rename: old keys come out under their new names."""
import sqlite3

from tools.drive_export import long_rows, wide_rows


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
