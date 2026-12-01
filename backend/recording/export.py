"""
A saved session as CSV files, read out of the drive store's file
(backend/recording/drive_store.py).

  drive_<id>_laps.csv   one row per lap: time, sector times, valid, certain
  drive_<id>_wide.csv   the sensor values: one column per channel on a fixed
                        time grid, each cell the last value received at or
                        before that instant (what the dash showed then)

CsvSessionExporter writes the two for the Sesje screen, says which sessions
have files and deletes a session's files. A drive is not on a
track, so it has no laps; values are in the store only for sessions recorded
with DRIVE_STORE_ENABLED. What a session lacks gets no file.
tools/drive_export.py writes the same files from a terminal, and two more
(`long`: every sample as recorded; `raw`: the car's raw replies).
"""
import csv
import datetime
import os
import pathlib
import re
import sqlite3
from typing import Iterable, Iterator, Optional

from backend.channels.definitions import rename
from backend.sessions.model import LapRecord
from backend.sessions.repository import SqliteSessionRepository

KINDS = ("laps", "wide", "long", "raw")
_EXPORT_NAME = re.compile(rf"drive_(\d+)_({'|'.join(KINDS)})\.csv")
WIDE_HZ = 10.0


def export_path(directory: str, drive_id: int, kind: str) -> str:
    return os.path.join(directory, f"drive_{drive_id}_{kind}.csv")


def exported_files(directory: str) -> list[str]:
    """The files export_path() names that are in `directory`, by session and
    kind. Nothing else there matches: not the store, not a recorder's CSV."""
    return [path for paths in exported_by_session(directory).values() for path in paths]


def exported_by_session(directory: str) -> dict[int, list[str]]:
    """exported_files() grouped by session, in KINDS order within one."""
    try:
        names = os.listdir(directory)
    except OSError:
        return {}
    found = sorted((int(m.group(1)), KINDS.index(m.group(2)), name) for name in names
                   if (m := _EXPORT_NAME.fullmatch(name)))
    out: dict[int, list[str]] = {}
    for session_id, _, name in found:
        out.setdefault(session_id, []).append(os.path.join(directory, name))
    return out


def delete_exports(directory: str) -> list[str]:
    """Delete the exported files in `directory` and return their paths. The
    store keeps the sessions, so every file can be written again."""
    paths = exported_files(directory)
    for path in paths:
        os.remove(path)
    return paths


def delete_session_exports(directory: str, session_id: int) -> list[str]:
    """Delete one session's exported files and return their paths."""
    paths = exported_by_session(directory).get(session_id, [])
    for path in paths:
        os.remove(path)
    return paths


def long_rows(con: sqlite3.Connection, drive_id: int) -> Iterator[tuple]:
    """(ts, key, value) as recorded; keys from before the 2026-10-06 rename
    come out under their current names."""
    for ts, key, value in con.execute(
            "SELECT ts, key, value FROM samples WHERE drive_id=? ORDER BY ts", (drive_id,)):
        yield ts, rename(key), value


def wide_rows(con: sqlite3.Connection, drive_id: int, hz: float, keys: Optional[list]) -> Iterator[list]:
    """Header + rows on a 1/hz grid, forward-filled per channel."""
    data = list(long_rows(con, drive_id))
    if keys is None:
        keys = sorted({k for _, k, _ in data})
    else:
        keys = [rename(k) for k in keys]
        wanted = set(keys)
        data = [r for r in data if r[1] in wanted]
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
        yield ([f"{t - t0:.3f}", _iso(t)] + [last.get(k, "") for k in keys])
        n += 1


def lap_rows(laps: Iterable[LapRecord]) -> Iterator[list]:
    """Header + one row per lap. As many sector columns as the longest lap
    has; a missed sector gate is an empty cell."""
    laps = list(laps)
    sectors = max((len(lap.sectors) for lap in laps), default=0)
    yield ["lap", "time_s"] + [f"s{i}" for i in range(1, sectors + 1)] + ["valid", "certain", "ended"]
    for lap in laps:
        times = [lap.sectors[i] if i < len(lap.sectors) else None for i in range(sectors)]
        yield ([lap.lap_number, f"{lap.lap_time:.3f}"] + ["" if t is None else f"{t:.3f}" for t in times]
               + [int(lap.valid), int(lap.certain), _iso(lap.ended_at)])


def write_csv(path: str, rows: Iterable[Iterable]) -> None:
    """The whole file or nothing: written beside `path` and moved over it."""
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", newline="") as f:
            csv.writer(f).writerows(rows)
        os.replace(tmp, path)
    except OSError:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


class CsvSessionExporter:
    """SessionExporter (backend/sessions/contracts.py): the files go to
    `directory`. Reads the store read-only, like the Sesje screen."""

    def __init__(self, db_path: str, directory: str, hz: float = WIDE_HZ):
        self._db_path = db_path
        self._directory = directory
        self._hz = hz

    def export(self, session_id: int) -> dict[str, str]:
        written = {}
        laps = SqliteSessionRepository(self._db_path).laps(session_id)
        if laps:
            written["laps"] = self._write(session_id, "laps", lap_rows(laps))
        if os.path.isfile(self._db_path):
            uri = pathlib.Path(self._db_path).resolve().as_uri() + "?mode=ro"
            con = sqlite3.connect(uri, uri=True, timeout=2.0)
            try:
                if _has_values(con, session_id):
                    written["values"] = self._write(session_id, "wide",
                                                    wide_rows(con, session_id, self._hz, None))
            except sqlite3.Error as e:
                raise OSError(f"cannot read {self._db_path}: {e}") from e
            finally:
                con.close()
        return written

    def exported(self) -> dict[int, list[str]]:
        return exported_by_session(self._directory)

    def delete(self, session_id: int) -> list[str]:
        return delete_session_exports(self._directory, session_id)

    def _write(self, session_id: int, kind: str, rows: Iterable[Iterable]) -> str:
        os.makedirs(self._directory, exist_ok=True)
        path = export_path(self._directory, session_id, kind)
        write_csv(path, rows)
        return path


def _has_values(con: sqlite3.Connection, session_id: int) -> bool:
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='samples'").fetchone() is None:
        return False
    return con.execute("SELECT 1 FROM samples WHERE drive_id=? LIMIT 1", (session_id,)).fetchone() is not None


def _iso(ts: float) -> str:
    return datetime.datetime.fromtimestamp(ts).isoformat(timespec="milliseconds")
