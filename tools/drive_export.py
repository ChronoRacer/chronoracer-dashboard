#!/usr/bin/env python3
"""
drive_export.py — list recorded drives and export one to CSV.

    ./venv/bin/python tools/drive_export.py                      # list drives
    ./venv/bin/python tools/drive_export.py 7                    # drive 7, wide, 10 rows/s
    ./venv/bin/python tools/drive_export.py 7 --hz 20 --keys steering_angle,brake_pressure_raw
    ./venv/bin/python tools/drive_export.py 7 --long             # every sample as recorded
    ./venv/bin/python tools/drive_export.py 7 --raw              # raw car replies
    ./venv/bin/python tools/drive_export.py 7 --laps             # the laps of a race
    ./venv/bin/python tools/drive_export.py --delete-exports     # delete the exported files
    ./venv/bin/python tools/drive_export.py --prune-empty [--yes] # drives with no car data

Wide = one column per channel on a fixed time grid, each cell holding the last
value received at or before that instant (what the dash showed then) — the
shape a spreadsheet chart wants. Long = ts,key,value exactly as recorded.
Output defaults to drive_<id>_<kind>.csv next to the database (obd_logs/):
the files Sesje writes with "Dodaj pliki CSV" (backend/recording/export.py).
--delete-exports removes those files, whoever wrote them, and nothing else:
the database keeps the sessions.
"""
import argparse
import datetime
import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.recording.drive_store import delete_drives  # noqa: E402
from backend.recording.export import (delete_exports, delete_session_exports, export_path, lap_rows,  # noqa: E402
                                      long_rows, wide_rows, write_csv)
from backend.sessions.repository import SqliteSessionRepository  # noqa: E402

DEFAULT_DB = ROOT / "obd_logs" / "drives.db"


def list_drives(con) -> list:
    return con.execute("""
        SELECT d.id, d.car, d.started_at, d.ended_at,
               (SELECT COUNT(*) FROM samples s WHERE s.drive_id = d.id)
        FROM drives d ORDER BY d.id""").fetchall()


def _has_table(con, name: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                       (name,)).fetchone() is not None


def _has_column(con, table: str, column: str) -> bool:
    return any(row[1] == column for row in con.execute(f"PRAGMA table_info({table})"))


def empty_drives(con) -> list:
    """Drives with no car data at all: no raw OBD reply and no value other than
    GPS status — what a GPS logger reporting "no fix" left behind before drives
    followed the OBD link. Only those automatic drives: a session the driver
    started (a drive or race from the menu, `kind` set) is never pruned, even
    with GPS data only and no lap: only the driver deletes one, from Sesje."""
    no_laps = ("AND NOT EXISTS (SELECT 1 FROM laps l WHERE l.drive_id = d.id)"
               if _has_table(con, "laps") else "")
    if _has_column(con, "drives", "kind"):
        no_laps += " AND d.kind IS NULL"
    return [did for (did,) in con.execute(f"""
        SELECT d.id FROM drives d
        WHERE NOT EXISTS (SELECT 1 FROM raw_replies r WHERE r.drive_id = d.id)
          AND NOT EXISTS (SELECT 1 FROM samples s WHERE s.drive_id = d.id AND s.key NOT LIKE 'gps\\_%' ESCAPE '\\')
          {no_laps}
        ORDER BY d.id""")]


def prune(con, ids: list, folder=None) -> None:
    """Delete the drives, and their exported files in `folder`: SQLite hands
    a deleted drive's id to the next session, which must not show them."""
    delete_drives(con, ids)
    if folder is not None:
        for did in ids:
            delete_session_exports(str(folder), did)
    con.execute("VACUUM")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("drive", nargs="?", type=int)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--hz", type=float, default=10.0)
    ap.add_argument("--keys", help="comma-separated channels (default: all)")
    kind = ap.add_mutually_exclusive_group()
    kind.add_argument("--long", action="store_true")
    kind.add_argument("--raw", action="store_true")
    kind.add_argument("--laps", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--prune-empty", action="store_true",
                    help="list drives with no car data (GPS status only); delete them with --yes")
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--delete-exports", action="store_true",
                    help="delete the exported CSV files next to the database")
    a = ap.parse_args()

    folder = pathlib.Path(a.db).parent
    if a.delete_exports:
        deleted = delete_exports(str(folder))
        for path in deleted:
            print(f"deleted {path}")
        if not deleted:
            print(f"no exported files in {folder}")
        return

    con = sqlite3.connect(a.db)
    if a.prune_empty:
        ids = empty_drives(con)
        print(f"drives without car data: {ids or 'none'}")
        if ids and a.yes:
            prune(con, ids, folder)
            print(f"deleted {len(ids)} drive(s) and compacted the database")
        elif ids:
            print("re-run with --yes to delete them")
        return
    if a.drive is None:
        for did, car, start, end, n in list_drives(con):
            s = datetime.datetime.fromtimestamp(start)
            dur = f"{(end - start) / 60:5.1f} min" if end else "  (open)"
            print(f"{did:4d}  {car:12s} {s:%Y-%m-%d %H:%M}  {dur}  {n:8d} samples")
        return

    kind_name = "raw" if a.raw else "long" if a.long else "laps" if a.laps else "wide"
    out = a.out or export_path(str(folder), a.drive, kind_name)
    if a.raw:
        rows = [("ts", "module", "request", "hex")] + con.execute(
            "SELECT ts, module, request, hex FROM raw_replies WHERE drive_id=? ORDER BY ts", (a.drive,)).fetchall()
    elif a.long:
        rows = [("ts", "key", "value"), *long_rows(con, a.drive)]
    elif a.laps:
        rows = lap_rows(SqliteSessionRepository(a.db).laps(a.drive))
    else:
        rows = wide_rows(con, a.drive, a.hz, a.keys.split(",") if a.keys else None)
    write_csv(out, rows)
    print(f"wrote {out}")


if __name__ == "__main__":
    sys.exit(main())
