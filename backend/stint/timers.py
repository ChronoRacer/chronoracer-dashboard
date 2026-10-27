"""
Timers — monotonic race/stint timers with persist and lap support.

MonotonicTimer: base class
RaceTimer:  overall session timer
StintTimer: per-stint timer (reset on each stint)

Persist state to timer_state.json (in the state directory, see
backend/app/state_dir.py) on pause/reset for crash recovery.
"""
import json
import os
import threading
import time
from typing import Optional

from backend.data_bus.telemetry_bus import TelemetryBus
import logging

log = logging.getLogger(__name__)

# Default file, relative to the CWD; main() passes the one in the state directory.
_STATE_FILE = "timer_state.json"
# Both RaceTimer and StintTimer persist into the same file via read-modify-write.
# A shared lock serialises those updates so concurrent pause()/reset() calls from
# different threads can't lose an update or interleave a partial write.
_STATE_LOCK = threading.Lock()


class MonotonicTimer:
    """Thread-safe monotonic timer. Uses time.monotonic() for accuracy."""

    def __init__(self, name: str, bus: TelemetryBus, state_file: str = _STATE_FILE):
        self._state_file = state_file
        self._name = name
        self._bus = bus
        self._lock = threading.RLock()
        self._accumulated: float = 0.0   # seconds elapsed before last pause
        self._start_mono: Optional[float] = None  # monotonic time at last resume
        # Wall-clock time the current running segment began — the only clock that
        # survives a power-cut (monotonic resets on reboot). Lets a running timer
        # recover its elapsed time, including the downtime, across a restart.
        self._start_wall: Optional[float] = None
        self._running = False
        self._laps: list[float] = []

    # ── control ───────────────────────────────────────────────────────────────

    def start(self) -> None:
        with self._lock:
            if not self._running:
                self._start_mono = time.monotonic()
                self._start_wall = time.time()
                self._running = True
        self._persist()

    def pause(self) -> None:
        with self._lock:
            if self._running and self._start_mono is not None:
                self._accumulated += time.monotonic() - self._start_mono
                self._start_mono = None
                self._start_wall = None
                self._running = False
        self._persist()

    def resume(self) -> None:
        with self._lock:
            if not self._running:
                self._start_mono = time.monotonic()
                self._start_wall = time.time()
                self._running = True
        self._persist()

    def reset(self) -> None:
        with self._lock:
            self._accumulated = 0.0
            self._start_mono = None
            self._start_wall = None
            self._running = False
            self._laps = []
        self._persist()

    def lap(self) -> float:
        """Record a split and publish event/lap. Returns lap time in seconds."""
        with self._lock:
            current = self.elapsed()
            split = current - (self._laps[-1] if self._laps else 0.0)
            self._laps.append(current)
        self._bus.publish("event/lap", {
            "timer": self._name,
            "lap": len(self._laps),
            "split": split,
            "elapsed": current,
        })
        self._persist()
        return split

    # ── queries ───────────────────────────────────────────────────────────────

    def elapsed(self) -> float:
        """Total elapsed seconds (including current running segment)."""
        with self._lock:
            base = self._accumulated
            if self._running and self._start_mono is not None:
                base += time.monotonic() - self._start_mono
            return base

    @property
    def is_running(self) -> bool:
        with self._lock:
            return self._running

    def get_laps(self) -> list[float]:
        with self._lock:
            return list(self._laps)

    # ── persistence ────────────────────────────────────────────────────────────

    def _get_state(self) -> dict:
        with self._lock:
            return {
                "name": self._name,
                "accumulated": self._accumulated,
                "running": self._running,
                # Wall-clock anchor for the in-progress running segment, so a
                # restart can recover the time that elapsed while it was running
                # (and during the downtime).
                "start_wall": self._start_wall if self._running else None,
                "laps": list(self._laps),
            }

    def _apply_state(self, state: dict) -> None:
        with self._lock:
            self._accumulated = state.get("accumulated", 0.0)
            self._laps = state.get("laps", [])
            start_wall = state.get("start_wall")
            if state.get("running") and start_wall is not None:
                # Timer was running at the last checkpoint. Fold the running
                # segment so far — from its wall-clock start to now, which also
                # covers the power-off gap — into accumulated, and keep running.
                # A race/stint clock must not silently stop across a power-cut.
                self._accumulated += max(0.0, time.time() - float(start_wall))
                self._start_mono = time.monotonic()
                self._start_wall = time.time()
                self._running = True
            else:
                self._running = False
                self._start_mono = None
                self._start_wall = None

    def _persist(self) -> None:
        pass  # override in concrete classes


class RaceTimer(MonotonicTimer):
    def __init__(self, bus: TelemetryBus, state_file: str = _STATE_FILE):
        super().__init__("race", bus, state_file)
        self._load()

    def _persist(self) -> None:
        _save_timer_state("race", self._get_state(), self._state_file)

    def _load(self) -> None:
        state = _load_timer_state("race", self._state_file)
        if state:
            self._apply_state(state)


class StintTimer(MonotonicTimer):
    def __init__(self, bus: TelemetryBus, state_file: str = _STATE_FILE):
        super().__init__("stint", bus, state_file)
        self._load()

    def _persist(self) -> None:
        _save_timer_state("stint", self._get_state(), self._state_file)

    def _load(self) -> None:
        state = _load_timer_state("stint", self._state_file)
        if state:
            self._apply_state(state)


# ── file helpers ────────────────────────────────────────────────────────────

def _load_timer_state(name: str, path: str = _STATE_FILE) -> Optional[dict]:
    with _STATE_LOCK:
        if not os.path.exists(path):
            return None
        try:
            with open(path, "r") as f:
                all_states = json.load(f)
            return all_states.get(name)
        except Exception as e:
            log.warning(f"[timers] load error: {e}")
            return None


def _save_timer_state(name: str, state: dict, path: str = _STATE_FILE) -> None:
    with _STATE_LOCK:
        try:
            all_states: dict = {}
            if os.path.exists(path):
                with open(path, "r") as f:
                    all_states = json.load(f)
            all_states[name] = state
            # Atomic write: dump to a temp file in the same dir, then replace,
            # so a crash mid-write can never corrupt the existing state file.
            tmp_path = path + ".tmp"
            with open(tmp_path, "w") as f:
                json.dump(all_states, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, path)
        except Exception as e:
            log.warning(f"[timers] save error: {e}")
