"""
LocalCsvLoggerService — periodic local CSV dump of every live sensor value.

Runs INSIDE the app alongside the dashboard, so it shares the one OBD stream
(no serial-port contention): it just reads StateStore, which already holds every
channel the app receives (OBD monitor channels, CAN sensors, GPS, analog...).
One row every `period` seconds. Stable, complete header from the sensor catalog
so columns never shift. Values are blank when a channel hasn't reported yet.
"""
import csv
import os
import threading
import time

from backend.data_bus.state_store import StateStore
import logging

log = logging.getLogger(__name__)


class LocalCsvLoggerService:
    def __init__(self, state_store: StateStore, path: str,
                 period: float = 5.0, columns: list[str] | None = None):
        self._store = state_store
        self._path = path
        self._period = period
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        if columns is None:
            try:
                from backend.channels.definitions import BY_KEY
                columns = sorted(BY_KEY.keys())
            except Exception:
                columns = []
        self._columns = columns

    def start(self) -> None:
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        self._thread = threading.Thread(target=self._run, name="csv-logger", daemon=True)
        self._thread.start()
        log.info(f"[csvlog] logging {len(self._columns)} channels every "
              f"{self._period:.0f}s -> {self._path}")

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        header = ["ts", "iso"] + self._columns
        new_file = (not os.path.exists(self._path)) or os.path.getsize(self._path) == 0

        # If appending, make sure the existing header still matches our columns.
        # The catalog (and thus column set/order) can change between runs; writing
        # new-shaped rows under an old header silently misaligns every column for
        # the rest of the file. On a mismatch, archive the old file and start fresh.
        if not new_file:
            try:
                with open(self._path, "r", newline="") as rf:
                    existing = next(csv.reader(rf), [])
            except Exception:
                existing = []
            if existing != header:
                archive = f"{self._path}.{time.strftime('%Y%m%d-%H%M%S')}.bak"
                try:
                    os.rename(self._path, archive)
                    log.info(f"[csvlog] column set changed — archived old log to {archive}")
                except Exception as e:
                    log.warning(f"[csvlog] header mismatch but archive failed: {e}")
                new_file = True

        try:
            f = open(self._path, "a", newline="", buffering=1)
        except Exception as e:
            log.warning(f"[csvlog] cannot open {self._path}: {e}")
            return
        w = csv.writer(f)
        if new_file:
            w.writerow(header)
        while not self._stop.is_set():
            t0 = time.time()
            vals = self._store.get_sensor_values()
            now = time.localtime(t0)
            row = [int(t0), time.strftime("%Y-%m-%dT%H:%M:%S", now)]
            for k in self._columns:
                v = vals.get(k)
                row.append("" if v is None else round(v, 3) if isinstance(v, float) else v)
            try:
                w.writerow(row)
            except Exception as e:
                log.warning(f"[csvlog] write error: {e}")
            dt = self._period - (time.time() - t0)
            self._stop.wait(dt if dt > 0 else 0)
        try:
            f.close()
        except Exception:
            pass
