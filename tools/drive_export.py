#!/usr/bin/env python3
"""
drive_export.py — list recorded drives and export one to CSV.

    ./venv/bin/python tools/drive_export.py                      # list drives
    ./venv/bin/python tools/drive_export.py 7                    # drive 7, wide, 10 rows/s
    ./venv/bin/python tools/drive_export.py 7 --hz 20 --keys steering_angle,brake_pressure_raw
    ./venv/bin/python tools/drive_export.py 7 --long             # every sample as recorded
    ./venv/bin/python tools/drive_export.py 7 --raw              # raw car replies
    ./venv/bin/python tools/drive_export.py --prune-empty [--yes] # drives with no car data

Wide = one column per channel on a fixed time grid, each cell holding the last
value received at or before that instant (what the dash showed then) — the
shape a spreadsheet chart wants. Long = ts,key,value exactly as recorded.
Output defaults to obd_logs/drive_<id>_<kind>.csv.
"""
import argparse, csv, datetime, pathlib, sqlite3, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "obd_logs" / "drives.db"


def list_drives(con) -> list:
    return con.execute("""
        SELECT d.id, d.car, d.started_at, d.ended_at,
               (SELECT COUNT(*) FROM samples s WHERE s.drive_id = d.id)
        FROM drives d ORDER BY d.id""").fetchall()


def empty_drives(con) -> list:
    """Drives with no car data at all: no raw OBD reply and no value other than
    GPS status — what a GPS logger reporting "no fix" left behind before drives
    followed the OBD link."""
    return [did for (did,) in con.execute("""
        SELECT d.id FROM drives d
        WHERE NOT EXISTS (SELECT 1 FROM raw_replies r WHERE r.drive_id = d.id)
          AND NOT EXISTS (SELECT 1 FROM samples s WHERE s.drive_id = d.id AND s.key NOT LIKE 'gps\\_%' ESCAPE '\\')
        ORDER BY d.id""")]


def prune(con, ids: list) -> None:
    with con:
        for did in ids:
            con.execute("DELETE FROM samples WHERE drive_id=?", (did,))
            con.execute("DELETE FROM raw_replies WHERE drive_id=?", (did,))
            con.execute("DELETE FROM drives WHERE id=?", (did,))
    con.execute("VACUUM")


def wide_rows(con, drive_id: int, hz: float, keys: list | None):
    """Header + rows on a 1/hz grid, forward-filled per channel."""
    if keys is None:
        keys = [k for (k,) in con.execute(
            "SELECT DISTINCT key FROM samples WHERE drive_id=? ORDER BY key", (drive_id,))]
    marks = ",".join("?" * len(keys))
    data = con.execute(f"SELECT ts, key, value FROM samples WHERE drive_id=? AND key IN ({marks}) "
                       "ORDER BY ts", (drive_id, *keys)).fetchall()
    yield ["t_s", "time"] + keys
    if not data:
        return
    t0, t_end, step = data[0][0], data[-1][0], 1.0 / hz
    last = {}
    i, n = 0, 0
    while True:
        t = t0 + n * step
        if t > t_end + 1e-9:
            break
        while i < len(data) and data[i][0] <= t + 1e-9:
            last[data[i][1]] = data[i][2]
            i += 1
        yield ([f"{t - t0:.3f}", datetime.datetime.fromtimestamp(t).isoformat(timespec="milliseconds")]
               + [last.get(k, "") for k in keys])
        n += 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("drive", nargs="?", type=int)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--hz", type=float, default=10.0)
    ap.add_argument("--keys", help="comma-separated channels (default: all)")
    kind = ap.add_mutually_exclusive_group()
    kind.add_argument("--long", action="store_true")
    kind.add_argument("--raw", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--prune-empty", action="store_true",
                    help="list drives with no car data (GPS status only); delete them with --yes")
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()

    con = sqlite3.connect(a.db)
    if a.prune_empty:
        ids = empty_drives(con)
        print(f"drives without car data: {ids or 'none'}")
        if ids and a.yes:
            prune(con, ids)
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

    kind_name = "raw" if a.raw else "long" if a.long else "wide"
    out = pathlib.Path(a.out or ROOT / "obd_logs" / f"drive_{a.drive}_{kind_name}.csv")
    with open(out, "w", newline="") as f:
        w = csv.writer(f)
        if a.raw:
            w.writerow(["ts", "module", "request", "hex"])
            w.writerows(con.execute("SELECT ts, module, request, hex FROM raw_replies "
                                    "WHERE drive_id=? ORDER BY ts", (a.drive,)))
        elif a.long:
            w.writerow(["ts", "key", "value"])
            w.writerows(con.execute("SELECT ts, key, value FROM samples WHERE drive_id=? ORDER BY ts",
                                    (a.drive,)))
        else:
            keys = a.keys.split(",") if a.keys else None
            w.writerows(wide_rows(con, a.drive, a.hz, keys))
    print(f"wrote {out}")


if __name__ == "__main__":
    sys.exit(main())
