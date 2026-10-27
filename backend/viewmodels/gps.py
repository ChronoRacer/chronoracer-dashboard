"""GPS position, lap timing and session replay for the driver dash.

Exposed to QML as the `gps` context property. Fed by the sensor/gps_* and
event/{gps_fix,lap_completed,sector_crossed,crossing_debug,replay_progress,
replay_done,race_started} bus topics; bus callbacks run on producer threads and
are marshalled to the GUI thread before any signal is emitted.
"""
import os
import time

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer, QMetaObject, Qt

import config
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.replay_service import ReplayService
import logging

log = logging.getLogger(__name__)


class GpsViewModel(QObject):
    currentLatChanged = Signal()
    currentLonChanged = Signal()
    gpsFixChanged = Signal()
    gpsDataChanged = Signal()
    gpsExtChanged = Signal()
    replayChanged = Signal()
    lapTimingChanged = Signal()

    def __init__(self, bus: TelemetryBus, *, replay_service: "ReplayService | None" = None):
        super().__init__()
        self._bus = bus
        self._replay_service = replay_service

        # ── GPS state ────────────────────────────────────────────────────────
        self._currentLat  = 0.0
        self._currentLon  = 0.0
        self._gpsSpeed    = 0.0
        self._gpsHeading  = 0.0
        self._gpsAltitude = 0.0
        self._gpsFix      = False
        self._gpsQuality  = 0
        self._gpsSats     = 0

        # ── GPS extended metrics (Phase 2) ────────────────────────────────────
        self._gpsHdop            = 0.0
        self._gpsLapDistance     = 0.0
        self._gpsSessionDistance = 0.0
        self._gpsDeltaBest       = 0.0
        self._gpsPredictedTime   = 0.0
        self._gpsTrackProgress   = 0.0

        # ── Replay state ──────────────────────────────────────────────────────
        self._replayActive   = False
        self._replayProgress = 0.0

        # ── Lap timing state ─────────────────────────────────────────────────
        self._lapCount        = 0
        self._currentLapTime  = 0.0
        self._lastLapTime     = 0.0
        self._bestLapTime     = 0.0
        self._currentSector   = 0
        self._lastSectorTime  = 0.0
        self._gpsLapTimes:    list[dict] = []
        self._lapStartTs:     float | None = None

        # ── Debug: last 10 gate crossings for map markers ────────────────────
        self._gpsLastCrossings: list[dict] = []

        # ── GPS bus subscriptions ────────────────────────────────────────────
        bus.subscribe_prefix("sensor/gps_",       self._on_gps_sensor)
        bus.subscribe("event/gps_fix",            self._on_gps_fix_event)
        bus.subscribe("event/lap_completed",      self._on_lap_completed)
        bus.subscribe("event/sector_crossed",     self._on_sector_crossed)
        bus.subscribe("event/crossing_debug",     self._on_crossing_debug)
        bus.subscribe("event/replay_progress",    self._on_replay_progress)
        bus.subscribe("event/replay_done",        self._on_replay_done)
        bus.subscribe("event/race_started",       self._on_race_started)

        # Ticks the running lap time (split out of the old Dashboard.update_data tick).
        self._lap_timer = QTimer()
        self._lap_timer.timeout.connect(self.tick)
        self._lap_timer.start(42)

    def tick(self):
        if self._lapStartTs is not None:
            # monotonic: immune to an NTP/GPS clock step on the RTC-less Pi
            self._currentLapTime = time.monotonic() - self._lapStartTs

    @Property(float, notify=lapTimingChanged)
    def currentLapTime(self):
        return self._currentLapTime

    # ---------- GPS PROPERTIES ----------
    @Property(float, notify=currentLatChanged)
    def currentLat(self):
        return self._currentLat

    @Property(float, notify=currentLonChanged)
    def currentLon(self):
        return self._currentLon

    @Property(float, notify=gpsDataChanged)
    def gpsSpeed(self):
        return self._gpsSpeed

    @Property(float, notify=gpsDataChanged)
    def gpsHeading(self):
        return self._gpsHeading

    @Property(float, notify=gpsDataChanged)
    def gpsAltitude(self):
        return self._gpsAltitude

    @Property(bool, notify=gpsFixChanged)
    def gpsFix(self):
        return self._gpsFix

    @Property(int, notify=gpsFixChanged)
    def gpsQuality(self):
        return self._gpsQuality

    @Property(int, notify=gpsFixChanged)
    def gpsSats(self):
        return self._gpsSats

    @Property(float, notify=gpsExtChanged)
    def gpsHdop(self):
        return self._gpsHdop

    @Property(float, notify=gpsExtChanged)
    def gpsLapDistance(self):
        return self._gpsLapDistance

    @Property(float, notify=gpsExtChanged)
    def gpsSessionDistance(self):
        return self._gpsSessionDistance

    @Property(float, notify=gpsExtChanged)
    def gpsDeltaBest(self):
        return self._gpsDeltaBest

    @Property(float, notify=gpsExtChanged)
    def gpsPredictedTime(self):
        return self._gpsPredictedTime

    @Property(float, notify=gpsExtChanged)
    def gpsTrackProgress(self):
        return self._gpsTrackProgress

    @Property(bool, notify=replayChanged)
    def replayActive(self):
        return self._replayActive

    @Property(float, notify=replayChanged)
    def replayProgress(self):
        return self._replayProgress

    # ---------- LAP TIMING PROPERTIES ----------
    @Property(int, notify=lapTimingChanged)
    def lapCount(self):
        return self._lapCount

    @Property(float, notify=lapTimingChanged)
    def lastLapTime(self):
        return self._lastLapTime

    @Property(float, notify=lapTimingChanged)
    def bestLapTime(self):
        return self._bestLapTime

    @Property(int, notify=lapTimingChanged)
    def currentSector(self):
        return self._currentSector

    @Property(float, notify=lapTimingChanged)
    def lastSectorTime(self):
        return self._lastSectorTime

    @Property("QVariantList", notify=lapTimingChanged)
    def gpsLapTimes(self):
        return list(self._gpsLapTimes)

    @Property("QVariantList", notify=lapTimingChanged)
    def gpsLastCrossings(self):
        return list(self._gpsLastCrossings)

    # ---------- SESSION FILES / REPLAY ----------
    @Slot(result="QVariantList")
    def getSessionFiles(self) -> list:
        """Return list of available session DB files from LOG_DIR."""
        import glob as _glob
        import sqlite3 as _sqlite3
        result = []
        pattern = os.path.join(config.LOG_DIR, "session_*.db")
        for path in sorted(_glob.glob(pattern), reverse=True):
            con = None
            try:
                con = _sqlite3.connect(path, check_same_thread=False)
                cur = con.cursor()
                cur.execute(
                    "SELECT started_ts, ended_ts, car, track, driver, notes "
                    "FROM sessions LIMIT 1"
                )
                row = cur.fetchone()
                if row:
                    result.append({
                        "path":       path,
                        "filename":   os.path.basename(path),
                        "started_ts": float(row[0] or 0.0),
                        "ended_ts":   float(row[1] or 0.0),
                        "car":        str(row[2] or ""),
                        "track":      str(row[3] or ""),
                        "driver":     str(row[4] or ""),
                        "notes":      str(row[5] or ""),
                    })
            except Exception:
                pass
            finally:
                # A corrupt/partial session_*.db can make execute() raise before
                # the old in-try close() ran, leaking a connection/FD per call.
                if con is not None:
                    try:
                        con.close()
                    except Exception:
                        pass
        return result

    @Slot(str, float)
    def startReplay(self, db_path: str, speed: float):
        if self._replay_service is None:
            return
        ok = self._replay_service.load_and_play(db_path, speed)
        if ok:
            self._replayActive   = True
            self._replayProgress = 0.0
            QMetaObject.invokeMethod(self, "_emit_replay_changed", Qt.QueuedConnection)

    @Slot()
    def stopReplay(self):
        if self._replay_service:
            self._replay_service.stop()
        self._replayActive   = False
        self._replayProgress = 0.0
        QMetaObject.invokeMethod(self, "_emit_replay_changed", Qt.QueuedConnection)

    # ---------- GPS BUS CALLBACKS ----------
    def _on_gps_sensor(self, topic: str, data) -> None:
        try:
            val = float(data)
        except (TypeError, ValueError):
            return
        key = topic[len("sensor/"):]
        changed_lat = changed_lon = changed_data = changed_ext = False
        if key == "gps_latitude":
            if val != self._currentLat:
                self._currentLat = val
                changed_lat = True
        elif key == "gps_longitude":
            if val != self._currentLon:
                self._currentLon = val
                changed_lon = True
        elif key == "gps_speed":
            self._gpsSpeed = val;             changed_data = True
        elif key == "gps_heading":
            self._gpsHeading = val;           changed_data = True
        elif key == "gps_altitude":
            self._gpsAltitude = val;          changed_data = True
        elif key == "gps_hdop":
            self._gpsHdop = val;              changed_ext = True
        elif key == "gps_lap_distance":
            self._gpsLapDistance = val;       changed_ext = True
        elif key == "gps_session_distance":
            self._gpsSessionDistance = val;   changed_ext = True
        elif key == "gps_delta_best":
            self._gpsDeltaBest = val;         changed_ext = True
        elif key == "gps_predicted_time":
            self._gpsPredictedTime = val;     changed_ext = True
        elif key == "gps_track_progress":
            self._gpsTrackProgress = val;     changed_ext = True
        if changed_lat:
            QMetaObject.invokeMethod(self, "_emit_lat_changed", Qt.QueuedConnection)
        if changed_lon:
            QMetaObject.invokeMethod(self, "_emit_lon_changed", Qt.QueuedConnection)
        if changed_data:
            QMetaObject.invokeMethod(self, "_emit_gps_data_changed", Qt.QueuedConnection)
        if changed_ext:
            QMetaObject.invokeMethod(self, "_emit_gps_ext_changed", Qt.QueuedConnection)

    @Slot()
    def _emit_lat_changed(self):
        self.currentLatChanged.emit()

    @Slot()
    def _emit_lon_changed(self):
        self.currentLonChanged.emit()

    @Slot()
    def _emit_gps_data_changed(self):
        self.gpsDataChanged.emit()

    def _on_gps_fix_event(self, topic: str, data) -> None:
        if not isinstance(data, dict):
            return
        fix     = bool(data.get("fix", False))
        quality = int(data.get("quality", 0))
        sats    = int(data.get("sats", 0))
        if fix != self._gpsFix or quality != self._gpsQuality or sats != self._gpsSats:
            self._gpsFix     = fix
            self._gpsQuality = quality
            self._gpsSats    = sats
            QMetaObject.invokeMethod(self, "_emit_gps_fix_changed", Qt.QueuedConnection)

    @Slot()
    def _emit_gps_fix_changed(self):
        self.gpsFixChanged.emit()

    @Slot()
    def _emit_gps_ext_changed(self):
        self.gpsExtChanged.emit()

    @Slot()
    def _emit_replay_changed(self):
        self.replayChanged.emit()

    def _on_replay_progress(self, topic: str, data) -> None:
        if not isinstance(data, dict):
            return
        self._replayProgress = float(data.get("session_pct", 0.0))
        QMetaObject.invokeMethod(self, "_emit_replay_changed", Qt.QueuedConnection)

    def _on_replay_done(self, topic: str, data) -> None:
        self._replayActive   = False
        self._replayProgress = 1.0
        QMetaObject.invokeMethod(self, "_emit_replay_changed", Qt.QueuedConnection)

    def _on_lap_completed(self, topic: str, data) -> None:
        if not isinstance(data, dict):
            return
        self._lapCount      = int(data.get("lap_num", self._lapCount + 1))
        self._lastLapTime   = float(data.get("lap_time", 0.0))
        # Trust the service's authoritative best-lap value when present so the
        # dash and the LapTimingService never disagree.
        if isinstance(data.get("best_lap_time"), (int, float)):
            self._bestLapTime = float(data["best_lap_time"])
        elif "best_lap_time" not in data:               # None: no certain lap yet (backend/timing)
            best = self._bestLapTime
            if best == 0.0 or self._lastLapTime < best:
                self._bestLapTime = self._lastLapTime
        self._gpsLapTimes.insert(0, data)
        if len(self._gpsLapTimes) > 200:
            self._gpsLapTimes = self._gpsLapTimes[:200]
        self._lapStartTs     = time.monotonic()   # duration anchor (see tick())
        self._currentSector  = 0
        QMetaObject.invokeMethod(self, "_emit_lap_timing_changed", Qt.QueuedConnection)

    def _on_race_started(self, topic: str, data) -> None:
        # Official race start (pit wall's race_set for a NEW race — see
        # RaceInfoViewModel.setRaceRemaining): clear the dash lap display so laps
        # count from 1. Resends of the same race after a reconnect don't fire this.
        log.info("[GpsViewModel] race started → lap display reset")
        self._lapCount       = 0
        self._currentLapTime = 0.0
        self._lastLapTime    = 0.0
        self._bestLapTime    = 0.0
        self._currentSector  = 0
        self._lastSectorTime = 0.0
        self._gpsLapTimes    = []
        self._lapStartTs     = None
        QMetaObject.invokeMethod(self, "_emit_lap_timing_changed", Qt.QueuedConnection)

    def _on_sector_crossed(self, topic: str, data) -> None:
        if not isinstance(data, dict):
            return
        self._currentSector  = int(data.get("sector", 0)) + 1
        self._lastSectorTime = float(data.get("sector_time", 0.0))
        QMetaObject.invokeMethod(self, "_emit_lap_timing_changed", Qt.QueuedConnection)

    def _on_crossing_debug(self, topic: str, data) -> None:
        if not isinstance(data, dict):
            return
        self._gpsLastCrossings.insert(0, data)
        if len(self._gpsLastCrossings) > 10:
            self._gpsLastCrossings = self._gpsLastCrossings[:10]
        QMetaObject.invokeMethod(self, "_emit_lap_timing_changed", Qt.QueuedConnection)

    @Slot()
    def _emit_lap_timing_changed(self):
        self.lapTimingChanged.emit()
