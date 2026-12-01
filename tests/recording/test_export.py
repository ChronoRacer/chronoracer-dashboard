"""
Tests for backend/recording/export.py — a session's CSV files out of the
drive store's file: the laps of a race that has any, the values of a session
recorded with them, nothing for a session with neither; and deleting those
files without touching a recording.
"""
import csv
import datetime
import json
import os

import pytest

from backend.recording.drive_store import connect
from backend.recording.export import CsvSessionExporter, delete_exports, exported_files

DRIVE, RACE = 1, 2
LAPS = [(1, 101.5, [30.1, 40.2, 31.2], True, True, 1101.5),
        (2, 99.75, [29.9, None, 69.85], False, False, 1201.25)]
VALUES = [(1000.0, "rpm", 900.0), (1000.0, "speed", 50.0), (1000.1, "rpm", 950.0)]


@pytest.fixture
def store(tmp_path):
    """obd_logs/drives.db with a drive (session 1) and a race (session 2), both empty."""
    folder = tmp_path / "obd_logs"
    folder.mkdir()
    path = str(folder / "drives.db")
    con = connect(path)
    for sid, kind, track in ((DRIVE, "drive", None), (RACE, "race", "Tor Poznań")):
        con.execute("INSERT INTO drives(id, car, started_at, ended_at, kind, track_name) VALUES (?,?,?,?,?,?)",
                    (sid, "corolla_hev", 1000.0, 1600.0, kind, track))
    con.commit()
    yield path, con, str(folder)
    con.close()


def add_laps(con, session_id):
    con.executemany("INSERT INTO laps(drive_id, lap_num, lap_time, sectors, valid, certain, ended_at) "
                    "VALUES (?,?,?,?,?,?,?)",
                    [(session_id, num, t, json.dumps(sectors), int(valid), int(certain), ended)
                     for num, t, sectors, valid, certain, ended in LAPS])
    con.commit()


def add_values(con, session_id):
    con.executemany("INSERT INTO samples(drive_id, ts, key, value) VALUES (?,?,?,?)",
                    [(session_id,) + row for row in VALUES])
    con.commit()


def read(path):
    with open(path, newline="") as f:
        return list(csv.reader(f))


def iso(ts):
    return datetime.datetime.fromtimestamp(ts).isoformat(timespec="milliseconds")


def test_a_drive_recorded_without_values_has_nothing_to_write(store):
    path, _, folder = store
    assert CsvSessionExporter(path, folder).export(DRIVE) == {}
    assert exported_files(folder) == [] and not [n for n in os.listdir(folder) if n.endswith(".csv")]


def test_a_drive_recorded_with_values_writes_the_values_and_no_laps(store):
    path, con, folder = store
    add_values(con, DRIVE)
    written = CsvSessionExporter(path, folder).export(DRIVE)
    assert written == {"values": os.path.join(folder, "drive_1_wide.csv")}
    assert read(written["values"]) == [["t_s", "time", "rpm", "speed"],
                                ["0.000", iso(1000.0), "900.0", "50.0"],
                                ["0.100", iso(1000.1), "950.0", "50.0"]]


def test_a_race_recorded_without_values_writes_its_laps_only(store):
    path, con, folder = store
    add_laps(con, RACE)
    written = CsvSessionExporter(path, folder).export(RACE)
    assert written == {"laps": os.path.join(folder, "drive_2_laps.csv")}
    assert read(written["laps"]) == [["lap", "time_s", "s1", "s2", "s3", "valid", "certain", "ended"],
                                ["1", "101.500", "30.100", "40.200", "31.200", "1", "1", iso(1101.5)],
                                ["2", "99.750", "29.900", "", "69.850", "0", "0", iso(1201.25)]]


def test_a_race_recorded_with_values_writes_its_laps_and_the_values(store):
    path, con, folder = store
    add_laps(con, RACE)
    add_values(con, RACE)
    written = CsvSessionExporter(path, folder).export(RACE)
    assert written == {"laps": os.path.join(folder, "drive_2_laps.csv"),
                       "values": os.path.join(folder, "drive_2_wide.csv")}
    assert len(read(written["laps"])) == 3 and len(read(written["values"])) == 3


def test_one_sessions_files_hold_only_that_session(store):
    path, con, folder = store
    add_values(con, DRIVE)
    add_laps(con, RACE)
    assert CsvSessionExporter(path, folder).export(RACE) == {"laps": os.path.join(folder, "drive_2_laps.csv")}


def test_no_store_or_no_such_session_writes_nothing(store, tmp_path):
    path, _, folder = store
    assert CsvSessionExporter(str(tmp_path / "missing.db"), folder).export(1) == {}
    assert CsvSessionExporter(path, folder).export(99) == {}
    assert exported_files(folder) == []


def test_writing_again_replaces_the_files_and_leaves_nothing_else(store):
    path, con, folder = store
    add_laps(con, RACE)
    exporter = CsvSessionExporter(path, folder)
    exporter.export(RACE)
    con.execute("DELETE FROM laps WHERE lap_num = 2")
    con.commit()
    exporter.export(RACE)
    assert len(read(os.path.join(folder, "drive_2_laps.csv"))) == 2
    assert [n for n in os.listdir(folder) if n.endswith((".csv", ".tmp"))] == ["drive_2_laps.csv"]


def test_a_folder_that_cannot_be_written_is_an_oserror(store, tmp_path):
    path, con, _ = store
    add_laps(con, RACE)
    blocked = tmp_path / "a-file"
    blocked.write_text("")
    with pytest.raises(OSError):
        CsvSessionExporter(path, str(blocked)).export(RACE)


def test_deleting_the_written_files_leaves_every_recording(store):
    path, con, folder = store
    add_laps(con, RACE)
    add_values(con, RACE)
    CsvSessionExporter(path, folder).export(RACE)
    kept = ["obd_full_log.csv", "sesja_2026-11-30_190500_race.csv", "drive_notes.csv", "drive_x_wide.csv"]
    for name in kept + ["drive_7_long.csv", "drive_7_raw.csv"]:
        open(os.path.join(folder, name), "w").close()
    found = [os.path.basename(p) for p in exported_files(folder)]
    assert found == ["drive_2_laps.csv", "drive_2_wide.csv", "drive_7_long.csv", "drive_7_raw.csv"]
    assert [os.path.basename(p) for p in delete_exports(folder)] == found
    assert sorted(n for n in os.listdir(folder) if n.endswith(".csv")) == sorted(kept)
    assert os.path.isfile(path) and delete_exports(folder) == []
    assert exported_files(os.path.join(folder, "nie-ma")) == []


def test_the_files_written_by_session_and_deleting_one_sessions_files(store):
    path, con, folder = store
    add_laps(con, RACE)
    add_values(con, RACE)
    add_values(con, DRIVE)
    exporter = CsvSessionExporter(path, folder)
    assert exporter.exported() == {}
    exporter.export(RACE)
    exporter.export(DRIVE)
    open(os.path.join(folder, "obd_full_log.csv"), "w").close()
    open(os.path.join(folder, "drive_2_raw.csv"), "w").close()      # tools/drive_export.py --raw
    drive_files = [os.path.join(folder, "drive_1_wide.csv")]
    race_files = [os.path.join(folder, f"drive_2_{kind}.csv") for kind in ("laps", "wide", "raw")]
    assert exporter.exported() == {DRIVE: drive_files, RACE: race_files}
    assert exporter.delete(RACE) == race_files
    assert exporter.exported() == {DRIVE: drive_files}
    assert exporter.delete(RACE) == []
    assert os.path.isfile(os.path.join(folder, "obd_full_log.csv"))
    assert con.execute("SELECT COUNT(*) FROM drives").fetchone()[0] == 2
