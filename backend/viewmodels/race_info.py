import json
import os
import time

from PySide6.QtCore import (QObject, Property, Signal, Slot,
                            QTimer, QMetaObject, Qt, Q_ARG)

import config
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.stint.timers import RaceTimer, StintTimer
from backend.timing.parse import parse_lap_seconds, parse_signed_seconds


class RaceInfoViewModel(QObject):
    """
    Race/stint/pit timers, flags, position and lap tracking for the driver dash
    (RaceInfo.qml) — driven by pit-wall commands. Exposed to QML as
    the `raceInfo` context property.

    A 100 ms QTimer drives raceInfoChanged so timer displays refresh smoothly
    without the main Dashboard 42 ms tick.
    """
    raceInfoChanged = Signal()

    def __init__(self, race_timer: RaceTimer, stint_timer: StintTimer, bus: TelemetryBus,
                 *, root: str, fuel=lambda: 0.0, lap_times=lambda: []):
        super().__init__()
        self._race_timer  = race_timer
        self._stint_timer = stint_timer
        self._bus         = bus
        # Callbacks reading Dashboard state (fuelMain %, gpsLapTimes) — used by
        # fuelLapsLeft / lapsToFlag. Injected rather than a Dashboard reference
        # so RaceInfoViewModel stays independent of Dashboard's full interface.
        self._fuel_provider = fuel
        self._lap_times_provider = lap_times

        # Race position from the server (delivered as a pit-wall command, same inbound
        # path as flags). Marshalled onto the GUI thread before touching QML state.
        bus.subscribe("event/race_position", self._on_race_position)

        # Car-settings commands (tire_targets / fuel_per_lap / pit_target) —
        # see backend/controls/commands.py. Marshalled onto the GUI thread before
        # touching _race_cfg / emitting raceInfoChanged.
        bus.subscribe("event/tire_targets", self._on_tire_targets)
        bus.subscribe("event/fuel_per_lap", self._on_fuel_per_lap)
        bus.subscribe("event/pit_target",   self._on_pit_target)

        self._lap_times: list[dict] = []
        self._position_in_class: int = 0
        self._last_position_update_ts: float = 0.0
        self._position_decay_duration: float = float(getattr(config, "POSITION_DECAY_SECS", 60))

        # Server-driven race clock. When the pit wall/server pushes the race time
        # (event/race_time, from a pit-wall `race_time` command), it becomes the
        # authoritative source for raceElapsed/raceRunning — the local monotonic
        # RaceTimer is bypassed for display. We extrapolate locally between
        # updates (sync_mono) so the clock ticks smoothly at 1 update/sec.
        self._server_race_active: bool = False
        self._server_race_base: float = 0.0          # elapsed secs at last sync
        self._server_race_running: bool = False
        self._server_race_sync_mono = None   # monotonic ts at last server sync
        bus.subscribe("event/race_time", self._on_race_time)

        # Target / best lap times (seconds), pushed by the server (pit-wall
        # target_lap / best_lap commands) OR seeded in race_config.json. Shown on
        # the driver dash. Persisted in race_config.json so they survive a restart.
        bus.subscribe("event/target_lap", self._on_target_lap)
        bus.subscribe("event/best_lap", self._on_best_lap)
        bus.subscribe("event/gap_ahead", self._on_gap_ahead)
        bus.subscribe("event/stint_cmd", self._on_stint_cmd)
        bus.subscribe("event/race_cmd", self._on_race_cmd)

        # Race countdown: a wall-clock-anchored timer that counts DOWN from
        # duration (default 6 h). Anchored to a real start epoch persisted in
        # race_config.json so a mid-race app restart resumes at the correct
        # remaining time. correction_secs is a ± fudge the crew tweaks later.
        self._race_cfg_path = os.path.join(root, "race_config.json")
        self._race_cfg = self._load_race_config() or self._default_race_cfg()
        self._race_cfg_mtime = self._race_cfg_file_mtime()

        self._last_stint_pub = 0.0   # throttle for the display_stint mirror
        self._refresh_timer = QTimer()
        self._refresh_timer.timeout.connect(self._on_refresh)
        self._refresh_timer.start(100)

    # ── Race timer ────────────────────────────────────────────────────────────

    @Slot(float, bool)
    def applyServerRaceTime(self, elapsed_secs: float, running: bool):
        """Apply an authoritative race time pushed by the server. Switches the
        dash race clock to server-driven mode and re-syncs the local
        extrapolation base. Runs on the GUI thread (marshalled)."""
        self._server_race_active   = True
        self._server_race_base     = max(0.0, float(elapsed_secs))
        self._server_race_running  = bool(running)
        self._server_race_sync_mono = time.monotonic()
        self.raceInfoChanged.emit()

    def _on_race_time(self, topic, data):
        """Bus callback for a server-pushed race time (runs on the pit-wall link
        thread). Marshal to the GUI thread before mutating QML-facing state.
        data: {elapsed_secs: float, running: bool}."""
        if not isinstance(data, dict):
            return
        try:
            elapsed = float(data.get("elapsed_secs"))
        except (TypeError, ValueError):
            return
        running = bool(data.get("running", True))
        QMetaObject.invokeMethod(
            self, "applyServerRaceTime", Qt.QueuedConnection,
            Q_ARG(float, elapsed), Q_ARG(bool, running)
        )

    # ── Race countdown (wall-clock anchored) ───────────────────────────────────
    _DEFAULT_RACE_DURATION = 21600.0   # 6 h

    def _default_race_cfg(self) -> dict:
        return {"start_epoch": None,
                "duration_secs": self._DEFAULT_RACE_DURATION,
                "correction_secs": 0.0,
                "target_lap_secs": 0.0,
                "best_lap_secs": 0.0,
                "gap_ahead_secs": 0.0,
                "stint_start_epoch": None,
                "stint_correction_secs": 0.0,
                "tire_targets": {"fl": 2.1, "fr": 2.1, "rl": 2.1, "rr": 2.1},
                "fuel_per_lap_pct": 0.0,
                "pit_target_secs": 80.0}

    def _load_race_config(self):
        """Return the merged config, or None if the file exists but couldn't be
        read/parsed (e.g. caught mid-write). A missing file yields defaults."""
        try:
            with open(self._race_cfg_path) as f:
                data = json.load(f)
        except FileNotFoundError:
            return self._default_race_cfg()
        except (ValueError, OSError):
            return None  # partial/corrupt read — caller keeps the current config
        if not isinstance(data, dict):
            return None
        cfg = self._default_race_cfg()
        cfg.update({k: data[k] for k in cfg if k in data})
        return cfg

    def _save_race_config(self) -> None:
        # Atomic write: dump to a temp file then os.replace, so a concurrent
        # reader (this app's own live reload, or the crew tailing the file) can
        # never observe a half-written, unparseable race_config.json.
        try:
            tmp = self._race_cfg_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self._race_cfg, f, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self._race_cfg_path)
            self._race_cfg_mtime = self._race_cfg_file_mtime()
        except OSError as e:
            print("[race] config save error:", e)

    def _race_cfg_file_mtime(self):
        try:
            return os.path.getmtime(self._race_cfg_path)
        except OSError:
            return None

    def _maybe_reload_race_config(self) -> None:
        """Pick up external edits to race_config.json live (no restart) — so a
        start time or ± correction can be applied mid-race."""
        mt = self._race_cfg_file_mtime()
        if mt is not None and mt != self._race_cfg_mtime:
            cfg = self._load_race_config()
            if cfg is not None:
                # Only adopt a successfully parsed config (and only then advance
                # mtime); a mid-write partial read keeps the current values and
                # retries next frame, avoiding a one-frame jump to "not started".
                self._race_cfg = cfg
                self._race_cfg_mtime = mt

    @Property(float, notify=raceInfoChanged)
    def raceRemaining(self):
        """Seconds left in the race, counting DOWN from duration(+correction),
        anchored to the wall-clock start_epoch so it survives an app restart.
        Before a start is set (or before it is reached) it shows the full
        duration."""
        self._maybe_reload_race_config()
        cfg = self._race_cfg
        try:
            dur  = float(cfg.get("duration_secs") or self._DEFAULT_RACE_DURATION)
            corr = float(cfg.get("correction_secs") or 0.0)
        except (TypeError, ValueError):
            dur, corr = self._DEFAULT_RACE_DURATION, 0.0
        total = max(0.0, dur + corr)
        start = cfg.get("start_epoch")
        if start is None:
            return total
        try:
            elapsed = time.time() - float(start)
        except (TypeError, ValueError):
            return total
        if elapsed < 0:
            return total          # pre-race: hold at full duration
        return max(0.0, total - elapsed)

    @Property(bool, notify=raceInfoChanged)
    def raceCountdownStarted(self):
        """True once the wall-clock start has been set and reached."""
        self._maybe_reload_race_config()
        start = self._race_cfg.get("start_epoch")
        if start is None:
            return False
        try:
            return time.time() >= float(start)
        except (TypeError, ValueError):
            return False

    @Slot(float)
    def setRaceStartEpoch(self, epoch: float):
        """Anchor the countdown to a Unix start time (seconds). The user supplies
        the exact race start; the countdown is then computed from the device clock."""
        self._race_cfg["start_epoch"] = float(epoch)
        self._save_race_config()
        self.raceInfoChanged.emit()

    @Slot(float)
    def setRaceCorrection(self, secs: float):
        """Absolute correction offset (± seconds) applied to the countdown."""
        self._race_cfg["correction_secs"] = float(secs)
        self._save_race_config()
        self.raceInfoChanged.emit()

    # A race_set whose finish time moves by more than this is a NEW race, not a
    # resend (server re-pushes dash state after every reconnect) or a small
    # mid-race correction — only a new race resets the driver's lap display.
    _NEW_RACE_SHIFT_SECS = 30 * 60

    @Slot(float)
    def setRaceRemaining(self, secs: float):
        """Server-authoritative: start the countdown now with `secs` remaining.
        Anchors start=now, duration=secs, correction=0 so it counts down to 0.
        Publishes event/race_started when this is a fresh race (no countdown
        running, or the finish time moved a lot) so the dash restarts laps at 1."""
        secs = max(0.0, float(secs))
        now = time.time()
        old_start = self._race_cfg.get("start_epoch")
        old_end = (old_start + float(self._race_cfg.get("duration_secs") or 0.0)
                   + float(self._race_cfg.get("correction_secs") or 0.0)) if old_start else None
        new_race = (old_end is None or old_end <= now
                    or abs((now + secs) - old_end) > self._NEW_RACE_SHIFT_SECS)
        self._race_cfg["start_epoch"] = now
        self._race_cfg["duration_secs"] = secs
        self._race_cfg["correction_secs"] = 0.0
        self._save_race_config()
        self.raceInfoChanged.emit()
        if new_race:
            self._bus.publish("event/race_started", {"source": "pitwall", "remaining_secs": secs})

    @Slot()
    def clearRace(self):
        """Clear the race countdown (no active race)."""
        self._race_cfg["start_epoch"] = None
        self._save_race_config()
        self.raceInfoChanged.emit()

    def _on_race_cmd(self, topic, data):
        """Server-pushed race-countdown control (pit-wall race_set / race_clear)."""
        if not isinstance(data, dict):
            return
        action = str(data.get("action") or "").lower()
        if action == "clear":
            QMetaObject.invokeMethod(self, "clearRace", Qt.QueuedConnection)
            # RaceInfoViewModel has no reference to the dash, so hand the driver
            # inbox clear off over the bus instead (AlertsViewModel subscribes to
            # event/inbox_clear and marshals it to clear_inbox()).
            self._bus.publish("event/inbox_clear", {})
        elif action == "set":
            body = data.get("body")
            secs = None
            if isinstance(body, dict):
                if body.get("remaining_ms") is not None:
                    try: secs = float(body["remaining_ms"]) / 1000.0
                    except (TypeError, ValueError): secs = None
                elif body.get("remaining_s") is not None:
                    secs = parse_lap_seconds(body.get("remaining_s"))
                else:
                    secs = parse_lap_seconds(body)
            else:
                secs = parse_lap_seconds(body)   # number or "H:MM:SS"
            if secs is not None:
                QMetaObject.invokeMethod(self, "setRaceRemaining",
                                         Qt.QueuedConnection, Q_ARG(float, secs))

    # ── Target / best lap (from server or race_config.json) ────────────────────
    @Property(float, notify=raceInfoChanged)
    def targetLapTime(self):
        self._maybe_reload_race_config()
        try:
            return max(0.0, float(self._race_cfg.get("target_lap_secs") or 0.0))
        except (TypeError, ValueError):
            return 0.0

    @Property(float, notify=raceInfoChanged)
    def bestLapTime(self):
        self._maybe_reload_race_config()
        try:
            return max(0.0, float(self._race_cfg.get("best_lap_secs") or 0.0))
        except (TypeError, ValueError):
            return 0.0

    @Slot(float)
    def setTargetLapTime(self, secs: float):
        self._race_cfg["target_lap_secs"] = max(0.0, float(secs))
        self._save_race_config()
        self.raceInfoChanged.emit()

    @Slot(float)
    def setBestLapTime(self, secs: float):
        self._race_cfg["best_lap_secs"] = max(0.0, float(secs))
        self._save_race_config()
        self.raceInfoChanged.emit()

    def _on_target_lap(self, topic, data):
        """Bus callback for a server-pushed target lap (pit-wall link thread).
        Accepts a number (seconds), {seconds|ms|time}, or a 'M:SS.t' string."""
        secs = parse_lap_seconds(data)
        if secs is not None:
            QMetaObject.invokeMethod(
                self, "setTargetLapTime", Qt.QueuedConnection, Q_ARG(float, secs)
            )

    def _on_best_lap(self, topic, data):
        """Bus callback for a server-pushed best lap (pit-wall link thread)."""
        secs = parse_lap_seconds(data)
        if secs is not None:
            QMetaObject.invokeMethod(
                self, "setBestLapTime", Qt.QueuedConnection, Q_ARG(float, secs)
            )

    # ── Gap to the car ahead (position in class − 1) ───────────────────────────
    @Property(float, notify=raceInfoChanged)
    def gapAhead(self):
        self._maybe_reload_race_config()
        try:
            return max(0.0, float(self._race_cfg.get("gap_ahead_secs") or 0.0))
        except (TypeError, ValueError):
            return 0.0

    @Slot(float)
    def setGapAhead(self, secs: float):
        self._race_cfg["gap_ahead_secs"] = max(0.0, float(secs))
        self._save_race_config()
        self.raceInfoChanged.emit()

    def _on_gap_ahead(self, topic, data):
        """Bus callback for a server-pushed gap to the car ahead (seconds)."""
        secs = parse_lap_seconds(data)
        if secs is not None:
            QMetaObject.invokeMethod(
                self, "setGapAhead", Qt.QueuedConnection, Q_ARG(float, secs)
            )

    # ── Car settings (tire targets / fuel per lap / pit target) ────────────────
    # Pushed by the pit wall (see backend/controls/commands.py: tire_targets,
    # fuel_per_lap, pit_target) and persisted in race_config.json alongside the
    # other server-set values, same pattern as target/best lap above.
    _TIRE_CORNERS = ("fl", "fr", "rl", "rr")
    _DEFAULT_TIRE_TARGET = 2.1
    _DEFAULT_PIT_TARGET_SECS = 80.0

    @Property("QVariantMap", notify=raceInfoChanged)
    def tireTargets(self):
        self._maybe_reload_race_config()
        tt = self._race_cfg.get("tire_targets") or {}
        out = {}
        for k in self._TIRE_CORNERS:
            try:
                out[k] = float(tt.get(k, self._DEFAULT_TIRE_TARGET))
            except (TypeError, ValueError):
                out[k] = self._DEFAULT_TIRE_TARGET
        return out

    @Slot(str, float)
    def setTireTarget(self, corner: str, val: float):
        if corner not in self._TIRE_CORNERS:
            return
        tt = dict(self._race_cfg.get("tire_targets") or {})
        tt[corner] = max(0.0, float(val))
        self._race_cfg["tire_targets"] = tt
        self._save_race_config()
        self.raceInfoChanged.emit()

    def _on_tire_targets(self, topic, data):
        """Bus callback (pit-wall link thread) for a pit-wall tire_targets command.
        data: {fl|fr|rl|rr: float} — one setTireTarget call per corner present
        (avoids marshalling a whole dict across the Qt thread boundary)."""
        if not isinstance(data, dict):
            return
        for k in self._TIRE_CORNERS:
            if k not in data:
                continue
            try:
                v = float(data[k])
            except (TypeError, ValueError):
                continue
            QMetaObject.invokeMethod(
                self, "setTireTarget", Qt.QueuedConnection,
                Q_ARG(str, k), Q_ARG(float, v)
            )

    @Property(float, notify=raceInfoChanged)
    def fuelPerLapPct(self):
        self._maybe_reload_race_config()
        try:
            return max(0.0, float(self._race_cfg.get("fuel_per_lap_pct") or 0.0))
        except (TypeError, ValueError):
            return 0.0

    @Slot(float)
    def setFuelPerLapPct(self, pct: float):
        self._race_cfg["fuel_per_lap_pct"] = max(0.0, float(pct))
        self._save_race_config()
        self.raceInfoChanged.emit()

    def _on_fuel_per_lap(self, topic, data):
        """Bus callback (pit-wall link thread) for a pit-wall fuel_per_lap command.
        data: {pct: float}."""
        if not isinstance(data, dict):
            return
        try:
            pct = float(data.get("pct"))
        except (TypeError, ValueError):
            return
        QMetaObject.invokeMethod(
            self, "setFuelPerLapPct", Qt.QueuedConnection, Q_ARG(float, pct)
        )

    @Property(float, notify=raceInfoChanged)
    def pitTargetSecs(self):
        self._maybe_reload_race_config()
        try:
            return max(0.0, float(self._race_cfg.get("pit_target_secs") or self._DEFAULT_PIT_TARGET_SECS))
        except (TypeError, ValueError):
            return self._DEFAULT_PIT_TARGET_SECS

    @Slot(float)
    def setPitTargetSecs(self, secs: float):
        self._race_cfg["pit_target_secs"] = max(0.0, float(secs))
        self._save_race_config()
        self.raceInfoChanged.emit()

    def _on_pit_target(self, topic, data):
        """Bus callback (pit-wall link thread) for a pit-wall pit_target command.
        data: {seconds: float}."""
        if not isinstance(data, dict):
            return
        try:
            secs = float(data.get("seconds"))
        except (TypeError, ValueError):
            return
        QMetaObject.invokeMethod(
            self, "setPitTargetSecs", Qt.QueuedConnection, Q_ARG(float, secs)
        )

    # ── Derived: laps to flag / fuel laps left ──────────────────────────────────
    def _avg_lap_secs(self) -> float:
        """Average of the last 5 completed lap times (from the lap_times_provider
        callback, newest-first — see GpsViewModel.gpsLapTimes), falling back to
        targetLapTime, or 0 if neither is known. An uncertain lap (a missed
        start/finish crossing can make it two laps long) is left out."""
        laps = self._lap_times_provider() if self._lap_times_provider else None
        secs = []
        for entry in [e for e in (laps or []) if not (isinstance(e, dict) and e.get("certain") is False)][:5]:
            v = entry.get("lap_time") if isinstance(entry, dict) else entry
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if v > 0:
                secs.append(v)
        if secs:
            return sum(secs) / len(secs)
        return self.targetLapTime

    @Property(float, notify=raceInfoChanged)
    def lapsToFlag(self):
        avg = self._avg_lap_secs()
        if avg > 0:
            return self.raceRemaining / avg
        return 0.0

    @Property(float, notify=raceInfoChanged)
    def fuelLapsLeft(self):
        pct = self.fuelPerLapPct
        if pct > 0:
            try:
                fuel = float(self._fuel_provider()) if self._fuel_provider else 0.0
            except (TypeError, ValueError):
                fuel = 0.0
            return fuel / pct
        return 0.0

    # ── Stint timer (wall-clock anchored, counts UP) ───────────────────────────
    # Same principle as the race countdown but counting up from a start epoch
    # persisted in race_config.json, so it survives a restart. Started on demand;
    # correction_secs is a ± fudge applied later.
    @Property(float, notify=raceInfoChanged)
    def stintElapsedWall(self):
        self._maybe_reload_race_config()
        cfg = self._race_cfg
        start = cfg.get("stint_start_epoch")
        if start is None:
            return 0.0
        try:
            corr = float(cfg.get("stint_correction_secs") or 0.0)
            return max(0.0, (time.time() - float(start)) + corr)
        except (TypeError, ValueError):
            return 0.0

    @Property(bool, notify=raceInfoChanged)
    def stintStarted(self):
        self._maybe_reload_race_config()
        return self._race_cfg.get("stint_start_epoch") is not None

    @Slot(float)
    def setStintStartEpoch(self, epoch: float):
        self._race_cfg["stint_start_epoch"] = float(epoch)
        self._save_race_config()
        self.raceInfoChanged.emit()

    @Slot()
    def setStintStartNow(self):
        self.setStintStartEpoch(time.time())

    @Slot()
    def resetStint(self):
        self._race_cfg["stint_start_epoch"] = None
        self._race_cfg["stint_correction_secs"] = 0.0
        self._save_race_config()
        self.raceInfoChanged.emit()

    @Slot(float)
    def setStintCorrection(self, secs: float):
        self._race_cfg["stint_correction_secs"] = float(secs)
        self._save_race_config()
        self.raceInfoChanged.emit()

    @Slot(float)
    def adjustStintCorrection(self, delta_secs: float):
        cur = float(self._race_cfg.get("stint_correction_secs") or 0.0)
        self.setStintCorrection(cur + float(delta_secs))

    @Slot(float)
    def setStintElapsed(self, secs: float):
        """Set the stint clock to read exactly `secs` right now (absolute)."""
        secs = max(0.0, float(secs))
        self._race_cfg["stint_start_epoch"] = time.time() - secs
        self._race_cfg["stint_correction_secs"] = 0.0
        self._save_race_config()
        self.raceInfoChanged.emit()

    def _on_refresh(self):
        """Drives the 100 ms QML refresh. The stint/countdown are NOT streamed as
        ticking values — the pit wall extrapolates them from the static anchors in
        race_config.json, the static anchors a pit-wall mirror reads."""
        self.raceInfoChanged.emit()

    def _on_stint_cmd(self, topic, data):
        """Server-pushed stint control (pit-wall `stint` / `stint_*` command).
        data: {action: "start"|"reset"|"correction", body: <for correction>}.
        Runs on the pit-wall link thread → marshal each call to the GUI thread."""
        if not isinstance(data, dict):
            return
        action = str(data.get("action") or "").lower()
        if action == "start":
            QMetaObject.invokeMethod(self, "setStintStartNow", Qt.QueuedConnection)
        elif action == "reset":
            QMetaObject.invokeMethod(self, "resetStint", Qt.QueuedConnection)
        elif action == "set":
            secs = parse_lap_seconds(data.get("body"))  # unsigned "M:SS"/number
            if secs is not None:
                QMetaObject.invokeMethod(self, "setStintElapsed",
                                         Qt.QueuedConnection, Q_ARG(float, secs))
        elif action == "correction":
            body = data.get("body")
            # {adjust: N} = relative nudge; number / "±M:SS" / {set: N} = absolute
            if isinstance(body, dict) and body.get("adjust") is not None:
                secs = parse_signed_seconds(body.get("adjust"))
                if secs is not None:
                    QMetaObject.invokeMethod(self, "adjustStintCorrection",
                                             Qt.QueuedConnection, Q_ARG(float, secs))
            else:
                val = body.get("set") if isinstance(body, dict) else body
                secs = parse_signed_seconds(val)
                if secs is not None:
                    QMetaObject.invokeMethod(self, "setStintCorrection",
                                             Qt.QueuedConnection, Q_ARG(float, secs))

    # ── Stint elapsed (StintTimer-based; RaceInfo.qml) ───────────────────────

    @Property(float, notify=raceInfoChanged)
    def stintElapsed(self):
        return self._stint_timer.elapsed()

    # ── Lap number shown by RaceInfo.qml ────────────────────────────────────

    @Property(int, notify=raceInfoChanged)
    def lapNumber(self):
        return len(self._lap_times) + 1

    # ── Position in class ─────────────────────────────────────────────────────

    @Property(float, notify=raceInfoChanged)
    def now(self):
        """Current Unix timestamp — updates every 100 ms so QML freshness bindings refresh."""
        return time.time()

    @Property(int, notify=raceInfoChanged)
    def positionInClass(self):
        return self._position_in_class

    @Property(float, notify=raceInfoChanged)
    def lastPositionUpdateTs(self):
        return self._last_position_update_ts

    @Property(float, notify=raceInfoChanged)
    def positionDecayDuration(self):
        return self._position_decay_duration

    @Slot(int)
    def setPositionInClass(self, pos: int):
        self._position_in_class = max(0, pos)
        self._last_position_update_ts = time.time()
        self.raceInfoChanged.emit()
        # Mirror what the dash actually shows back to the server (car→server),
        # so the pit wall can confirm its position command landed.
        self._bus.publish("event/display_position", {
            "position": self._position_in_class,
            "ts":       self._last_position_update_ts,
        })

    def _on_race_position(self, topic, data):
        """Bus callback for server-pushed race position (runs on the pit-wall link
        thread). Marshal to the GUI thread before mutating QML-facing state."""
        try:
            pos = int(data.get("position")) if isinstance(data, dict) else int(data)
        except (TypeError, ValueError):
            return
        QMetaObject.invokeMethod(
            self, "setPositionInClass", Qt.QueuedConnection, Q_ARG(int, pos)
        )
