import sys
import os
import threading
import time
import subprocess
import json

# Add backend/ to path so Python can find config, sensor_profiles, services, etc.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))

from PySide6.QtCore import (QObject, Property, Signal, Slot,
                            QTimer, QMetaObject, Qt, Q_ARG)
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase
from PySide6.QtQml import QQmlApplicationEngine

from sensor_profiles import (load_sensor_profiles, save_sensor_profiles,
                             get_sensor_list_for_qml)
from zigbee import read_zigbee_buttons
import config

from services.telemetry_bus import TelemetryBus
from services.state_store import StateStore
from services.overlay_manager import OverlayManager
from services.driver_manager import DriverManager
from services.can_service import CANService
from services.obd_service import OBDService
from services.tpms_service import TPMSService
from services.chart_service import ChartDataService
from services.timers import RaceTimer, StintTimer, MonotonicTimer
from services.gps_service import ModemSerialWorker, GPSService, NmeaGPSService
from services.track_profile_service import TrackProfileService
from services.lap_timing_service import LapTimingService
from services.replay_service import ReplayService
from services.mqtt_service import MqttTelemetryService

# sensor key -> sensorIndex (from sensor_profiles DEFAULT_SENSOR_PROFILES)
_KEY_TO_INDEX: dict[str, int] = {
    "oil_temperature":      0,
    "water_temperature":    1,
    "oil_pressure":         2,
    "brake_temp_fl":        3,
    "brake_temp_fr":        4,
    "brake_temp_rl":        5,
    "brake_temp_rr":        6,
    "tire_pressure_fl":     7,
    "tire_pressure_fr":     8,
    "tire_pressure_rl":     9,
    "tire_pressure_rr":     10,
    "ambient_temperature":  11,
}
_N_SENSOR_SLOTS = 15  # keep room for future sensors

# Dash module QML files, indexed by the slot "module" integer. Server uses
# moduleName (basename) to reconstruct which widget each slot renders.
_MODULE_FILES = [
    "single_gauge.qml", "tire_pressure.qml", "temp_bars.qml",
    "six_data.qml", "QML/LiveChart.qml", "race_info.qml",
    "four_gauges.qml", "single_gauge_v2.qml", "two_slot.qml",
]

# Layout dimensions (avoid hard-coded magic numbers in button navigation).
_N_SECTIONS = 3                 # left / middle / right slots
_N_MODULES  = len(_MODULE_FILES)  # selectable widgets when cycling a slot

# Dashboard navigation levels (single source of truth — used by handle_button
# and the open_*/close_* overlay helpers). Kept in sync with the QML modules,
# which still compare against these numeric values.
LEVEL_NORMAL          = 1   # live dashboard, no menu
LEVEL_SECTION         = 2   # choosing a section / cycling its sensor
LEVEL_GAUGE_MENU      = 3   # a slot's module menu is open
LEVEL_SENSOR_LIST     = 5   # sensor list overlay
LEVEL_SETTINGS        = 25  # settings menu overlay
LEVEL_DRIVER_PROFILE  = 26  # driver profile menu overlay
LEVEL_DRIVER_MESSAGES = 27  # driver messages overlay
LEVEL_GPS_MAP         = 28  # GPS map overlay

# Levels whose overlay owns navigation entirely (Menu button is ignored there).
_OVERLAY_LEVELS = (
    LEVEL_SETTINGS, LEVEL_SENSOR_LIST, LEVEL_DRIVER_PROFILE,
    LEVEL_DRIVER_MESSAGES, LEVEL_GPS_MAP,
)


class Dashboard(QObject):
    """
    Navigation levels (see LEVEL_* constants):
      NORMAL     => no section selected
      SECTION    => section selected
      GAUGE_MENU => module main menu open
      plus overlay levels: SENSOR_LIST, SETTINGS, DRIVER_PROFILE,
      DRIVER_MESSAGES, GPS_MAP
    """
    sensorValuesChanged = Signal()
    fuelChanged = Signal()
    sensorProfilesChanged = Signal()
    sensorListChanged = Signal()
    selectionChanged = Signal()
    warningStatusChanged = Signal()
    flagOverlayChanged = Signal()
    gaugeMenuActiveChanged = Signal()
    gaugeAdjustingChanged = Signal()
    levelChanged = Signal()
    buttonPressed = Signal(str)
    signalStrengthChanged = Signal()
    serverConnectedChanged = Signal()
    networkNameChanged = Signal()
    activeProfileChanged = Signal()
    driverProfilesChanged = Signal()
    slotConfigsChanged = Signal()
    configsChanged = Signal()
    currentLatChanged = Signal()
    currentLonChanged = Signal()
    gpsFixChanged = Signal()
    gpsDataChanged = Signal()
    gpsExtChanged = Signal()
    replayChanged = Signal()
    trackProfilesChanged = Signal()
    activeTrackChanged = Signal()
    lapTimingChanged = Signal()

    def __init__(
        self,
        bus: TelemetryBus,
        state_store: StateStore,
        overlay_manager: OverlayManager,
        driver_manager: DriverManager,
        chart_service: ChartDataService,
    ):
        super().__init__()
        self._bus = bus
        self._state_store = state_store
        self._overlay_manager = overlay_manager
        self._driver_manager = driver_manager
        self._chart_service = chart_service

        self._sensorValues = [0.0] * _N_SENSOR_SLOTS
        self._activeWarnings = []
        self._warningAcknowledged = False
        self._acknowledged_sensor_keys: set = set()  # keys suppressed by last ACK
        # Driver-UI mirror: overlays/module menus report their cursor + mode here
        # (via report_ui) so the pit wall can draw exactly what the driver sees.
        self._ui_state: dict = {}
        self._display_seq = 0            # bumps on every display_state publish
        self._uiPublishTimer = QTimer()
        self._uiPublishTimer.setSingleShot(True)
        self._uiPublishTimer.setInterval(40)   # coalesce bursts of cursor moves
        self._uiPublishTimer.timeout.connect(self._publish_display_state)
        self._activeFlagOverlay: dict = {}

        self._dashboardLevel = 1
        self._selectedSection = -1
        self._sectionSensorSelection = [0, 0, 0]

        self._gaugeMenuActive = [False, False, False]
        self._gaugeAdjusting = [False, False, False]

        self._signalStrength = 0
        self._serverConnected = False
        self._networkName = ""

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_data)
        self.timer.start(42)

        # Poll the connected Wi-Fi network name + signal strength every 5 s
        self.networkTimer = QTimer()
        self.networkTimer.timeout.connect(self.update_network_status)
        self.networkTimer.start(5000)
        self.update_network_status()

        self.warningTimer = QTimer()
        self.warningTimer.timeout.connect(self.cycle_warnings)
        self.warningTimer.start(2000)


        self._sensorProfiles = load_sensor_profiles()
        self._sensorList = get_sensor_list_for_qml()

        self._slotConfigs = self._driver_manager.get_slot_configs()

        self._appEngine = None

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

        # ── Fuel state ────────────────────────────────────────────────────────
        self._fuelMain = 0.0
        self._fuelAux  = 0.0

        # ── Replay state ──────────────────────────────────────────────────────
        self._gpsMapMode     = "start"
        self._replayActive   = False
        self._replayProgress = 0.0
        self._replay_service: "ReplayService | None" = None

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

        # ── Service references (injected after construction) ─────────────────
        self._track_profile_service: "TrackProfileService | None" = None
        self._lap_timing_service:    "LapTimingService | None"    = None

        # ── Fuel bus subscriptions ────────────────────────────────────────────
        bus.subscribe("sensor/fuel_level", self._on_fuel_main)
        bus.subscribe("sensor/fuel_aux",   self._on_fuel_aux)

        # ── GPS bus subscriptions ────────────────────────────────────────────
        bus.subscribe_prefix("sensor/gps_",       self._on_gps_sensor)
        bus.subscribe("event/gps_fix",            self._on_gps_fix_event)
        bus.subscribe("event/lap_completed",      self._on_lap_completed)
        bus.subscribe("event/sector_crossed",     self._on_sector_crossed)
        bus.subscribe("event/crossing_debug",     self._on_crossing_debug)
        bus.subscribe("event/track_profile_loaded", self._on_track_profile_loaded)
        bus.subscribe("event/replay_progress",    self._on_replay_progress)
        bus.subscribe("event/replay_done",        self._on_replay_done)
        bus.subscribe("event/race_started",       self._on_race_started)
        # Server-driven profile switch (delivered as an MQTT command, same inbound
        # path as flags/position). Marshalled onto the GUI thread.
        bus.subscribe("event/set_profile",        self._on_set_profile)
        # Server-driven remote control: a pit-wall button press injected as an
        # MQTT command. Marshalled onto the GUI thread → handle_button (same as a
        # physical Zigbee/keyboard press).
        bus.subscribe("event/remote_button",      self._on_remote_button)

    # ---------- PROPERTIES ----------
    @Property("QVariantList", notify=sensorValuesChanged)
    def sensorValues(self):
        return self._sensorValues

    @Property("QVariantList", notify=selectionChanged)
    def sectionSensorSelection(self):
        return self._sectionSensorSelection

    @Property(int, notify=selectionChanged)
    def selectedSection(self):
        return self._selectedSection

    @selectedSection.setter
    def selectedSection(self, val):
        if -1 <= val < 3:
            self._selectedSection = val
            self.selectionChanged.emit()
            self._schedule_display_publish()

    @Property("QVariantList", notify=gaugeMenuActiveChanged)
    def gaugeMenuActive(self):
        return self._gaugeMenuActive

    @Property("QVariantList", notify=gaugeAdjustingChanged)
    def gaugeAdjusting(self):
        return self._gaugeAdjusting

    @Property(int, notify=signalStrengthChanged)
    def signalStrength(self):
        return self._signalStrength

    @Property(bool, notify=serverConnectedChanged)
    def serverConnected(self):
        return self._serverConnected

    @Property(str, notify=networkNameChanged)
    def networkName(self):
        return self._networkName

    @Property(int, notify=levelChanged)
    def dashboardLevel(self):
        return self._dashboardLevel

    @dashboardLevel.setter
    def dashboardLevel(self, val):
        if val != self._dashboardLevel:
            self._dashboardLevel = val
            self.levelChanged.emit()
            self._publish_display_state()

    # ---------- SENSOR LIST FOR QML ----------
    @Property("QVariantList", notify=sensorListChanged)
    def sensorList(self):
        return self._sensorList

    # ---------- WARNING SYSTEM ----------
    @Property("QVariantList", notify=warningStatusChanged)
    def activeWarnings(self):
        return self._activeWarnings

    @Property(bool, notify=warningStatusChanged)
    def isWarningActive(self):
        return len(self._activeWarnings) > 0 and not self._warningAcknowledged

    @Property(bool, notify=warningStatusChanged)
    def hasAcknowledgedAlarms(self):
        """True when alarms are active but suppressed by ACK — badge strip shows."""
        return len(self._activeWarnings) > 0 and self._warningAcknowledged

    @Property(bool, notify=warningStatusChanged)
    def hasAlarms(self):
        return len(self._activeWarnings) > 0

    # ---------- FLAG OVERLAY ----------
    @Property("QVariantMap", notify=flagOverlayChanged)
    def activeFlagOverlay(self):
        return self._activeFlagOverlay

    @Property(bool, notify=flagOverlayChanged)
    def hasFlagOverlay(self):
        return bool(self._activeFlagOverlay)

    @Slot(str)
    def acknowledge_flag(self, overlay_id: str):
        self._overlay_manager.acknowledge_flag(overlay_id)
        flag = self._overlay_manager.get_top_flag()
        self._activeFlagOverlay = flag if flag else {}
        self.flagOverlayChanged.emit()

    def check_warnings(self):
        overlays = self._overlay_manager.get_active_overlays()
        # Only CRITICAL_ALARM (sensor >= alarm threshold) triggers the alarm display.
        # WARNING (sensor >= warning threshold only) is intentionally excluded.
        self._activeWarnings = [
            {
                "name":       o["display_name"],
                "sensor_key": o.get("sensor_key", ""),
                "value":      o["value"],
                "alarm":      o["threshold"],
                "over":       round(o["value"] - o["threshold"], 2),
                "offline":    False,
            }
            for o in overlays
            if o["type"] == "CRITICAL_ALARM" and o["value"] is not None
        ]
        if not self._activeWarnings:
            self._warningAcknowledged = False
            self._acknowledged_sensor_keys.clear()
        elif self._warningAcknowledged:
            # If any sensor key is active that wasn't part of the ACK set,
            # drop suppression so the bar slides back in for the new alarm.
            current_keys = {w["sensor_key"] for w in self._activeWarnings if w["sensor_key"]}
            if current_keys - self._acknowledged_sensor_keys:
                self._warningAcknowledged = False
                self._acknowledged_sensor_keys.clear()
        self.warningStatusChanged.emit()

        # Flag overlay (separate signal so QML can bind cleanly)
        flag = self._overlay_manager.get_top_flag()
        new_flag = flag if flag else {}
        if new_flag != self._activeFlagOverlay:
            self._activeFlagOverlay = new_flag
            self.flagOverlayChanged.emit()

    @Slot()
    def acknowledge_warning(self):
        # Record exactly which sensor keys we're suppressing so new ones still alert
        self._acknowledged_sensor_keys = {
            o.get("sensor_key", "") for o in self._overlay_manager.get_active_overlays()
            if o.get("sensor_key")
        }
        self._warningAcknowledged = True
        self._overlay_manager.acknowledge_all_sensor_overlays()
        self.warningStatusChanged.emit()

    def cycle_warnings(self):
        if self.isWarningActive:
            self.warningStatusChanged.emit()

    # ---------- SENSOR PROFILES ----------
    @Property("QVariantMap", notify=sensorProfilesChanged)
    def sensorProfiles(self):
        return self._sensorProfiles

    def update_sensor_profiles(self):
        self._sensorProfiles = load_sensor_profiles()
        self._sensorList = get_sensor_list_for_qml()
        self._overlay_manager.update_profiles(self._sensorProfiles)
        self.sensorProfilesChanged.emit()
        self.sensorListChanged.emit()

    # ---------- SENSOR DATA ----------
    @Slot(result="QVariantList")
    def getSensorValues(self):
        """Return a fresh copy so QML always sees a new JS array reference."""
        return list(self._sensorValues)

    @Slot(result="QVariantList")
    def sensorCatalogBySource(self):
        """Full sensor catalog grouped by source (for the DiagTab)."""
        from sensor_catalog import grouped_by_source
        return grouped_by_source()

    @Slot(result="QVariantMap")
    def sensorValuesByKey(self):
        """Live value for every published bus key (catalog channels)."""
        return self._state_store.get_sensor_values()

    @Slot(result="QVariantList")
    def obdGaugeProfiles(self):
        """Gauge profiles for OBD channels (RPM/throttle/etc.) so four_gauges
        can render them as dials. Value pulled by key from sensorValuesByKey()."""
        from sensor_catalog import obd_gauge_profiles
        return obd_gauge_profiles()

    @Slot()
    def update_data(self):
        try:
            self._overlay_manager.tick()
            sensor_values = self._state_store.get_sensor_values()
            new_list = list(self._sensorValues)
            for key, value in sensor_values.items():
                idx = _KEY_TO_INDEX.get(key)
                if idx is not None and idx < _N_SENSOR_SLOTS:
                    new_list[idx] = value
            self._sensorValues = new_list
            self.sensorValuesChanged.emit()
            self.check_warnings()
            # Update current lap time counter
            if self._lapStartTs is not None:
                # monotonic: immune to an NTP/GPS clock step on the RTC-less Pi
                self._currentLapTime = time.monotonic() - self._lapStartTs
        except Exception as e:
            print("Error updating sensors:", e)

    def update_network_status(self):
        """Read the connected Wi-Fi SSID and signal strength (0-4 bars)."""
        name = ""
        bars = 0
        try:
            name = subprocess.run(
                ["iwgetid", "-r"],
                capture_output=True, text=True, timeout=2
            ).stdout.strip()
        except Exception:
            name = ""

        if name:
            try:
                out = subprocess.run(
                    ["iwconfig", "wlan0"],
                    capture_output=True, text=True, timeout=2
                ).stdout
                # Parse "Signal level=-52 dBm" -> 0..4 bars
                import re
                m = re.search(r"Signal level=(-?\d+)", out)
                if m:
                    dbm = int(m.group(1))
                    if   dbm >= -50: bars = 4
                    elif dbm >= -60: bars = 3
                    elif dbm >= -70: bars = 2
                    elif dbm >= -80: bars = 1
                    else:            bars = 0
            except Exception:
                bars = 0

        if name != self._networkName:
            self._networkName = name
            self.networkNameChanged.emit()
        if bars != self._signalStrength:
            self._signalStrength = bars
            self.signalStrengthChanged.emit()

    @Property(float, notify=lapTimingChanged)
    def currentLapTime(self):
        return self._currentLapTime

    # ---------- CHART ----------
    @Slot(str, int, result="QVariantList")
    def getChartData(self, sensor_key: str, n_points: int = 200):
        return self._chart_service.get_chart_data(sensor_key, n_points)

    @Slot(str, float, int, result="QVariantList")
    def getChartDataWindowed(self, sensor_key: str, window_secs: float, n_points: int = 200):
        """Last `window_secs` of data as [[x_offset_secs, value], ...] where
        x_offset 0 = window start (now - window_secs) and ≈window_secs = newest."""
        return self._chart_service.get_chart_data_windowed(sensor_key, window_secs, n_points)

    # ---------- DRIVER PROFILES ----------
    @Property("QVariantList", notify=driverProfilesChanged)
    def driverProfiles(self):
        return self._driver_manager.get_profiles()

    @Property(str, notify=activeProfileChanged)
    def activeProfileName(self):
        return self._driver_manager.active_driver

    @Property("QVariantList", notify=slotConfigsChanged)
    def slotConfigs(self):
        return self._slotConfigs

    @Property("QVariantList", notify=configsChanged)
    def driverConfigs(self):
        return self._driver_manager.get_configs()

    @Property(int, notify=configsChanged)
    def activeConfigIndex(self):
        return self._driver_manager.get_active_config_idx()

    @Slot(str)
    def switch_profile(self, name):
        if self._driver_manager.switch_profile_immediate(name):
            self._slotConfigs = self._driver_manager.get_slot_configs()
            self.slotConfigsChanged.emit()
            self.activeProfileChanged.emit()
            self.configsChanged.emit()
            self._apply_profile()

    def _on_set_profile(self, topic, data):
        """Bus callback for a server-pushed profile switch (runs on the MQTT
        network thread). Marshal to the GUI thread before touching QML state.
        data: profile name str, or {profile|name, config?}."""
        if isinstance(data, dict):
            name = data.get("profile") or data.get("name")
            cfg  = data.get("config")
        else:
            name, cfg = data, None
        if not name:
            return
        QMetaObject.invokeMethod(
            self, "switch_profile", Qt.QueuedConnection, Q_ARG(str, str(name))
        )
        if cfg is not None:
            try:
                ci = int(cfg)
            except (TypeError, ValueError):
                return
            QMetaObject.invokeMethod(
                self, "loadConfig", Qt.QueuedConnection, Q_ARG(int, ci)
            )

    def _on_remote_button(self, topic, data):
        """Bus callback for a pit-wall button press (runs on the MQTT network
        thread). Marshal to the GUI thread so it goes through exactly the same
        handle_button path as a physical button. data: {key} (canonical name:
        Left/Right/Up/Down/OK/Cancel/Menu) or a bare button-name string."""
        key = data.get("key") if isinstance(data, dict) else data
        if not key:
            return
        cid = (data.get("id") if isinstance(data, dict) else None) or ""
        QMetaObject.invokeMethod(
            self, "handle_remote_button", Qt.QueuedConnection,
            Q_ARG(str, str(key)), Q_ARG(str, str(cid)),
        )

    @Slot(str, str)
    def handle_remote_button(self, key: str, cid: str) -> None:
        """GUI-thread handler for a pit-wall press: apply it exactly like a
        physical button, make sure the resulting screen state has been published,
        then report completion (→ MQTT ack carrying seqBefore/seq)."""
        if self._uiPublishTimer.isActive():      # flush anything still coalescing
            self._publish_display_state()
        seq_before = self._display_seq
        self.handle_button(key)
        # QML overlays/modules react synchronously inside handle_button (signal
        # emit + synchronous Loader), so their report_ui calls have landed by now.
        if self._uiPublishTimer.isActive():
            self._publish_display_state()
        if cid:
            self._bus.publish("event/button_done", {
                "id": cid, "key": key,
                "seqBefore": seq_before, "seq": self._display_seq,
            })

    @Slot(str)
    def create_profile(self, name):
        if self._driver_manager.create_driver(name):
            self.driverProfilesChanged.emit()
            self._publish_display_state()   # refresh availableProfiles on server

    @Slot(str)
    def delete_profile(self, name):
        if self._driver_manager.delete_driver(name):
            self._slotConfigs = self._driver_manager.get_slot_configs()
            self.slotConfigsChanged.emit()
            self.activeProfileChanged.emit()
            self.driverProfilesChanged.emit()
            self._publish_display_state()   # refresh availableProfiles on server

    @Slot()
    def save_current_layout(self):
        slots = self._capture_current_slots()
        if not slots:
            return
        self._driver_manager.save_slot_configs(None, slots)
        self._slotConfigs = slots
        self.configsChanged.emit()
        self._publish_display_state()

    def _apply_profile(self):
        if not self._appEngine:
            return
        modules = ["single_gauge.qml", "tire_pressure.qml",
                   "temp_bars.qml", "six_data.qml", "QML/LiveChart.qml",
                   "race_info.qml", "four_gauges.qml",
                   "single_gauge_v2.qml", "two_slot.qml"]
        loader_names = ["loaderLeft", "loaderMiddle", "loaderRight"]

        for i, slot_cfg in enumerate(self._slotConfigs):
            if i >= 3:
                break
            module_idx = slot_cfg.get("module", 0)
            if module_idx < 0 or module_idx >= len(modules):
                module_idx = 0
            self._sectionSensorSelection[i] = module_idx
            # Update the named loader in every root window (dash + admin mirror)
            for root_obj in self._appEngine.rootObjects():
                loader = root_obj.findChild(QObject, loader_names[i])
                if loader:
                    loader.setProperty("source", modules[module_idx])
        self.selectionChanged.emit()
        # Restore sensor key selections after QML items finish loading
        QTimer.singleShot(600, self._restore_sensor_keys)
        self._publish_display_state()

    def _capture_current_slots(self) -> list:
        """Read current module sources and sensor selections from all 3 loaders."""
        if not self._appEngine:
            return []
        rootObjs = self._appEngine.rootObjects()
        if not rootObjs:
            return []
        rootWin = rootObjs[0]
        modules = ["single_gauge.qml", "tire_pressure.qml",
                   "temp_bars.qml", "six_data.qml", "QML/LiveChart.qml",
                   "race_info.qml", "four_gauges.qml",
                   "single_gauge_v2.qml", "two_slot.qml"]
        loader_names = ["loaderLeft", "loaderMiddle", "loaderRight"]
        slots = []
        for ln in loader_names:
            loader = rootWin.findChild(QObject, ln)
            if not loader:
                slots.append({"module": 0, "config": {}})
                continue
            # QUrl.toString() gives the URL string; str() gives the Python repr
            src_prop = loader.property("source")
            source = src_prop.toString() if hasattr(src_prop, "toString") else str(src_prop)
            source_file = source.split("/")[-1] if "/" in source else source
            module_idx = 0
            for mi, m in enumerate(modules):
                if source_file == m.split("/")[-1]:
                    module_idx = mi
                    break
            config_dict = {}
            item = loader.property("item")
            if item:
                sensor_key = item.property("selectedSensorKey")
                if sensor_key:
                    config_dict["sensorKey"] = str(sensor_key)
                # two_slot keeps two independent keys (_keyA/_keyB); it restores
                # them from config.sensorKeyA/sensorKeyB (see two_slot.qml).
                for prop, ckey in (("_keyA", "sensorKeyA"), ("_keyB", "sensorKeyB")):
                    v = item.property(prop)
                    if v:
                        config_dict[ckey] = str(v)
                selected_sensors = item.property("selectedSensors")
                if selected_sensors is not None:
                    try:
                        sensors_list = list(selected_sensors)
                    except TypeError:
                        # QML array came back as QJSValue — convert via toVariant()
                        v = selected_sensors.toVariant() if hasattr(selected_sensors, "toVariant") else None
                        sensors_list = list(v) if v else []
                    if sensors_list:
                        config_dict["sensors"] = sensors_list
            slots.append({"module": module_idx, "config": config_dict})
        return slots

    def _build_display_state(self) -> dict:
        """Full snapshot of what the driver dash is currently showing, so the
        server can reconstruct the layout exactly: active driver, active config,
        navigation level, and each slot's module + sensor selection."""
        slots = self._capture_current_slots()
        out_slots = []
        panels = []        # module index per panel, [left, middle, right]
        panel_names = []   # module basename per panel
        panel_sensors = [] # selected sensor(s) per panel (str | list | None)
        for i, s in enumerate(slots):
            midx = s.get("module", 0)
            if 0 <= midx < len(_MODULE_FILES):
                mname = _MODULE_FILES[midx].rsplit("/", 1)[-1][:-4]  # strip ".qml"
            else:
                mname = str(midx)
            cfg = s.get("config", {}) or {}
            # Single-sensor modules expose sensorKey; multi-sensor modules
            # (six_data, four_gauges) expose a sensors[] list; others have none.
            if cfg.get("sensorKey"):
                sensor = cfg["sensorKey"]
            elif cfg.get("sensors"):
                sensor = cfg["sensors"]
            elif cfg.get("sensorKeyA") or cfg.get("sensorKeyB"):
                sensor = [cfg.get("sensorKeyA") or None, cfg.get("sensorKeyB") or None]
            else:
                sensor = None
            out_slots.append({
                "slot": i,
                "module": midx,
                "moduleName": mname,
                "config": cfg,
            })
            panels.append(midx)
            panel_names.append(mname)
            panel_sensors.append(sensor)
        configs = self._driver_manager.get_configs()
        cfg_idx = self._driver_manager.get_active_config_idx()
        cfg_name = configs[cfg_idx]["name"] if 0 <= cfg_idx < len(configs) else ""
        return {
            "driver":          self.activeProfileName,
            "configIndex":     cfg_idx,
            "configName":      cfg_name,
            "level":           self._dashboardLevel,
            "selectedSection": self._selectedSection,
            "seq":             self._display_seq,   # monotonic; lets the pit wall tell "changed" from "same"
            "ts":              time.time(),
            "gaugeMenu":       list(self._gaugeMenuActive),   # per-slot module-menu open flags
            "ui":              self._current_ui_state(),      # overlay / module-menu cursors (what the driver sees)
            "panels":          panels,         # [left, middle, right] module indices
            "panelNames":      panel_names,    # [left, middle, right] module names
            "panelSensors":    panel_sensors,  # [left, middle, right] sensor key(s)/None
            "slots":           out_slots,      # full per-slot detail
            "availableProfiles": list(self._driver_manager.get_profiles()),       # valid profile names the server may switch to
            "availableConfigs":  [c.get("name", "") for c in configs],            # active driver's layout config names
        }

    def _publish_display_state(self) -> None:
        """Publish the current display snapshot on the bus (mqtt mirrors it)."""
        if not self._appEngine:
            return
        self._uiPublishTimer.stop()
        self._display_seq += 1
        try:
            self._bus.publish("event/display_state", self._build_display_state())
        except Exception as e:
            print(f"[Dashboard] display_state publish error: {e}")

    def _schedule_display_publish(self) -> None:
        """Coalesced publish for high-rate cursor changes (one frame per burst)."""
        if self._appEngine:
            self._uiPublishTimer.start()

    # Overlay loader → ui-state key, so closing an overlay also clears its mirror entry.
    _UI_KEY_BY_LOADER = {
        "loaderSettings":       "settings",
        "loaderSensorList":     "sensor_list",
        "loaderDriverProfile":  "driver_profile",
        "loaderDriverMessages": "driver_messages",
        "loaderMap":            "gps_map",
    }

    def _current_ui_state(self) -> dict:
        """ui entries that are actually on screen: module-menu entries (slot0..2)
        only while that slot's menu is open; overlay entries as reported."""
        out = {}
        for k, v in self._ui_state.items():
            if k.startswith("slot"):
                try:
                    if not self._gaugeMenuActive[int(k[4:])]:
                        continue
                except (ValueError, IndexError):
                    continue
            out[k] = v
        return out

    @Slot()
    def layout_changed(self) -> None:
        """QML tells us a slot's module swap has finished on screen (the swap is
        animated, so the real loader only takes the new module ~300 ms after the
        press) — re-snapshot the layout for the pit-wall mirror."""
        self._schedule_display_publish()

    @Slot(str, "QVariant")
    def report_ui(self, name: str, state) -> None:
        """Called by QML overlays / module menus whenever their visible state
        (cursor, mode, edited value) changes. `state` = JS object or null (gone).
        Mirrored to the server inside display_state.ui so the pit wall shows what
        the driver sees — only ever what the car reports, never a guess."""
        if state is not None and hasattr(state, "toVariant"):
            state = state.toVariant()
        if not isinstance(state, dict) or not state:
            changed = self._ui_state.pop(name, None) is not None
        else:
            changed = self._ui_state.get(name) != state
            self._ui_state[name] = state
        if changed:
            self._schedule_display_publish()

    def _restore_sensor_keys(self):
        """Apply saved sensor key selections to the currently loaded QML items in all windows."""
        if not self._appEngine:
            return
        loader_names = ["loaderLeft", "loaderMiddle", "loaderRight"]
        for i, slot_cfg in enumerate(self._slotConfigs):
            if i >= 3:
                break
            cfg = slot_cfg.get("config", {})
            sensor_key = cfg.get("sensorKey")
            sensors = cfg.get("sensors")
            if not sensor_key and not sensors:
                continue
            for root_obj in self._appEngine.rootObjects():
                loader = root_obj.findChild(QObject, loader_names[i])
                if not loader:
                    continue
                item = loader.property("item")
                if not item:
                    continue
                if sensor_key:
                    item.setProperty("selectedSensorKey", sensor_key)
                    # Also sync selectedProfileIndex so the display updates immediately
                    # (setting only selectedSensorKey leaves selectedProfileIndex stale
                    # when the QML module didn't reload)
                    for pidx, s in enumerate(self._sensorList):
                        if isinstance(s, dict) and s.get("key") == sensor_key:
                            item.setProperty("selectedProfileIndex", pidx)
                            break
                if sensors:
                    item.setProperty("selectedSensors", sensors)
        self._publish_display_state()

    @Slot(str)
    def saveConfigAs(self, name: str):
        """Capture the current layout and save it as a new named config."""
        slots = self._capture_current_slots()
        ok = self._driver_manager.add_config(None, name.strip() or "Config", slots)
        if ok:
            self._slotConfigs = self._driver_manager.get_slot_configs()
            self.slotConfigsChanged.emit()
            self.configsChanged.emit()
            self._publish_display_state()

    @Slot()
    def saveCurrentConfig(self):
        """Overwrite the currently active config with the current layout."""
        slots = self._capture_current_slots()
        self._driver_manager.save_slot_configs(None, slots)
        self._slotConfigs = slots
        self.configsChanged.emit()
        self._publish_display_state()

    @Slot(int)
    def loadConfig(self, idx: int):
        """Switch to config at index and apply it to the dashboard."""
        ok = self._driver_manager.set_active_config(None, idx)
        if ok:
            self._slotConfigs = self._driver_manager.get_slot_configs()
            self.slotConfigsChanged.emit()
            self.configsChanged.emit()
            self._apply_profile()

    @Slot(int)
    def deleteConfig(self, idx: int):
        """Delete config at index."""
        ok = self._driver_manager.delete_config(None, idx)
        if ok:
            self._slotConfigs = self._driver_manager.get_slot_configs()
            self.slotConfigsChanged.emit()
            self.configsChanged.emit()
            self._publish_display_state()

    # ---------- BUTTON HANDLING ----------
    @Slot(str)
    def handle_button(self, button):
        # Priority: an active alarm/flag consumes OK/Cancel and the press must
        # NOT leak to the modules — so these checks run before buttonPressed.
        if self.isWarningActive and button in ("OK", "Cancel"):
            self.acknowledge_warning()
            return

        if self.hasFlagOverlay and button in ("OK", "Cancel"):
            flag_id = self._activeFlagOverlay.get("id", "")
            if flag_id:
                self.acknowledge_flag(flag_id)
            return

        # Not consumed by an overlay ACK → let the QML modules see it too.
        # Snapshot the level BEFORE the emit: QML overlays handle the press
        # synchronously and may already have changed the level (e.g. Cancel in
        # the driver-profile menu → back to Settings). Dispatching on the
        # post-emit level would then handle the same press a second time at the
        # new level (Cancel → Settings → closed to live dash).
        level = self._dashboardLevel
        self.buttonPressed.emit(button)

        if button == "Menu":
            if level in _OVERLAY_LEVELS:
                return
            for i in range(_N_SECTIONS):
                self._gaugeMenuActive[i] = False
                self._gaugeAdjusting[i] = False
            self.gaugeMenuActiveChanged.emit()
            self.gaugeAdjustingChanged.emit()
            self.selectedSection = -1
            self.open_settings_menu()
            return

        if level == LEVEL_NORMAL:
            if button == "Down" and self._warningAcknowledged and self._activeWarnings:
                self._warningAcknowledged = False
                self.warningStatusChanged.emit()
                return
            if button == "OK":
                self.selectedSection = 1
                self.dashboardLevel = LEVEL_SECTION
            return

        elif level == LEVEL_SECTION:
            if button == "Left":
                self.selectedSection = (self._selectedSection - 1) % _N_SECTIONS
            elif button == "Right":
                self.selectedSection = (self._selectedSection + 1) % _N_SECTIONS
            elif button == "Up":
                self._sectionSensorSelection[self._selectedSection] = (
                    self._sectionSensorSelection[self._selectedSection] - 1
                ) % _N_MODULES
                self.selectionChanged.emit()
                self._schedule_display_publish()
            elif button == "Down":
                self._sectionSensorSelection[self._selectedSection] = (
                    self._sectionSensorSelection[self._selectedSection] + 1
                ) % _N_MODULES
                self.selectionChanged.emit()
                self._schedule_display_publish()
            elif button == "OK":
                self._gaugeMenuActive[self._selectedSection] = True
                self.gaugeMenuActiveChanged.emit()
                self.dashboardLevel = LEVEL_GAUGE_MENU
            elif button == "Cancel":
                self.selectedSection = -1
                self.dashboardLevel = LEVEL_NORMAL

        elif level == LEVEL_GAUGE_MENU:
            # Up/Down are handled inside the module (via buttonPressed); Python
            # only owns closing the menu on OK/Cancel.
            if button in ("OK", "Cancel"):
                self._gaugeMenuActive[self._selectedSection] = False
                self.gaugeMenuActiveChanged.emit()
                self.dashboardLevel = LEVEL_SECTION

        elif level == LEVEL_SETTINGS:
            if button == "Cancel":
                self.close_settings_menu()

        elif level == LEVEL_DRIVER_PROFILE:
            if button == "Cancel":
                self.close_driver_profile_menu()

        elif level == LEVEL_DRIVER_MESSAGES:
            if button == "Cancel":
                self.close_driver_messages()

        elif level == LEVEL_GPS_MAP:
            if button == "Cancel":
                self.closeGpsMap()

        elif level == LEVEL_SENSOR_LIST:
            # Overlay owns all navigation (incl. Cancel) via buttonPressed.
            pass

    def _set_overlay(self, loader_name: str, source: str, visible: bool) -> None:
        """Set source + visible on a named overlay loader in ALL root windows (dash + admin mirror)."""
        if not self._appEngine:
            return
        for root_obj in self._appEngine.rootObjects():
            loader = root_obj.findChild(QObject, loader_name)
            if loader:
                loader.setProperty("source", source)
                loader.setProperty("visible", visible)
        if not visible:
            key = self._UI_KEY_BY_LOADER.get(loader_name)
            if key and self._ui_state.pop(key, None) is not None:
                self._schedule_display_publish()

    @Slot()
    def open_settings_menu(self):
        # Overlay first (its report_ui lands synchronously), level last: the
        # level setter publishes display_state, so one publish carries it all.
        self._set_overlay("loaderSettings", "settings_menu.qml", True)
        self.dashboardLevel = LEVEL_SETTINGS

    @Slot()
    def open_sensor_list(self):
        self._set_overlay("loaderSensorList", "sensor_list.qml", True)
        self.dashboardLevel = LEVEL_SENSOR_LIST

    @Slot()
    def close_sensor_list(self):
        self._set_overlay("loaderSensorList", "", False)
        self.dashboardLevel = LEVEL_SETTINGS

    @Slot()
    def open_driver_profile_menu(self):
        self._set_overlay("loaderDriverProfile", "driver_profile_menu.qml", True)
        self.dashboardLevel = LEVEL_DRIVER_PROFILE

    @Slot()
    def close_driver_profile_menu(self):
        self._set_overlay("loaderDriverProfile", "", False)
        self.dashboardLevel = LEVEL_SETTINGS

    # ---------- DRIVER MESSAGES ----------
    @Slot()
    def open_driver_messages(self):
        self._set_overlay("loaderDriverMessages", "driver_messages.qml", True)
        self.dashboardLevel = LEVEL_DRIVER_MESSAGES

    @Slot()
    def close_driver_messages(self):
        self._set_overlay("loaderDriverMessages", "", False)
        self.dashboardLevel = LEVEL_SETTINGS

    @Slot(str)
    def send_driver_message(self, message: str):
        self._bus.publish("event/driver_message", {
            "message": message,
            "driver":  self.activeProfileName,
            "ts":      time.time(),
        })
        self.close_driver_messages()

    @Slot(str, float, float)
    def update_sensor_thresholds(self, sensor_name, warning, alarm):
        profiles = load_sensor_profiles()
        if sensor_name in profiles:
            profiles[sensor_name]["warning"] = warning
            profiles[sensor_name]["alarm"] = alarm
            save_sensor_profiles(profiles)
            self._sensorProfiles = profiles
            self._sensorList = get_sensor_list_for_qml()
            self._overlay_manager.update_profiles(profiles)
            self.sensorProfilesChanged.emit()
            self.sensorListChanged.emit()
            # Push fresh sensor definitions (with new thresholds) to the server
            # immediately, instead of waiting for the next MQTT reconnect.
            self._bus.publish("event/sensor_defs_changed", {})

    @Slot()
    def close_settings_menu(self):
        self._set_overlay("loaderSettings", "", False)
        # Reset the level so the dash returns to normal — consistent with every
        # other close_*. Without this, tapping the close "X" (which calls this
        # directly) would leave the dash stuck at LEVEL_SETTINGS.
        self.dashboardLevel = LEVEL_NORMAL

    # ---------- GPS MAP OVERLAY ----------
    @Slot()
    def openGpsMap(self):
        self._gpsMapMode = "start"
        self._set_overlay("loaderMap", "gps_map.qml", True)
        self.dashboardLevel = LEVEL_GPS_MAP

    @Slot(str)
    def openGpsMapMode(self, mode: str):
        self._gpsMapMode = mode if mode in ("start", "s1", "s2") else "start"
        self._set_overlay("loaderMap", "gps_map.qml", True)
        self.dashboardLevel = LEVEL_GPS_MAP

    @Property(str)
    def gpsMapMode(self):
        return self._gpsMapMode

    @Slot()
    def closeGpsMap(self):
        self._set_overlay("loaderMap", "", False)
        self.dashboardLevel = LEVEL_NORMAL

    @Slot()
    def restartApp(self):
        """Replace the current process with a fresh instance (clean restart).

        Stop the acquisition services first — os.execv never returns, so without
        this the serial ports, the rtl_433 subprocess (RTL-SDR), the MQTT socket
        and sqlite handles would be leaked and the fresh process could fail to
        reopen the busy devices."""
        if _service_cleanup is not None:
            try:
                _service_cleanup()
            except Exception as e:
                print(f"[restart] cleanup error: {e}")
        os.execv(sys.executable, [sys.executable] + sys.argv)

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

    # ---------- FUEL PROPERTIES ----------
    @Property(float, notify=fuelChanged)
    def fuelMain(self):
        return self._fuelMain

    @Property(float, notify=fuelChanged)
    def fuelAux(self):
        return self._fuelAux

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

    # ---------- TRACK PROFILES ----------
    @Slot(result="QVariantList")
    def getTrackProfiles(self):
        if self._track_profile_service is None:
            return []
        return self._track_profile_service.get_all()

    @Slot(int)
    def loadTrackProfile(self, profile_id: int):
        if self._track_profile_service is None:
            return
        self._track_profile_service.load_active(profile_id)

    @Slot("QVariantMap", result=int)
    def saveTrackProfile(self, d: dict) -> int:
        if self._track_profile_service is None:
            return -1
        saved_id = self._track_profile_service.save(dict(d))
        self.trackProfilesChanged.emit()
        return saved_id

    @Slot(int, str)
    def renameTrackProfile(self, profile_id: int, name: str):
        if self._track_profile_service is None:
            return
        self._track_profile_service.rename(profile_id, name)
        self.trackProfilesChanged.emit()

    @Slot(int)
    def deleteTrackProfile(self, profile_id: int):
        if self._track_profile_service is None:
            return
        self._track_profile_service.delete(profile_id)
        self.trackProfilesChanged.emit()

    @Slot(int, result=str)
    def exportTrackProfile(self, profile_id: int) -> str:
        if self._track_profile_service is None:
            return "{}"
        return self._track_profile_service.export_json(profile_id)

    @Slot(str)
    def importTrackProfile(self, json_str: str):
        if self._track_profile_service is None:
            return
        self._track_profile_service.import_json(json_str)
        self.trackProfilesChanged.emit()

    @Property("QVariantMap", notify=activeTrackChanged)
    def activeTrackProfile(self):
        if self._track_profile_service is None:
            return {}
        p = self._track_profile_service.active_profile
        return p if p else {}

    @Slot()
    def snapLineToGps(self):
        """Publish current GPS coords as a snap target for the map QML."""
        self._bus.publish("event/gps_snap", {
            "lat":     self._currentLat,
            "lon":     self._currentLon,
            "heading": self._gpsHeading,
        })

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

    def _on_fuel_main(self, topic: str, data) -> None:
        self._fuelMain = float(data)
        QMetaObject.invokeMethod(self, "_emit_fuel_changed", Qt.QueuedConnection)

    def _on_fuel_aux(self, topic: str, data) -> None:
        self._fuelAux = float(data)
        QMetaObject.invokeMethod(self, "_emit_fuel_changed", Qt.QueuedConnection)

    @Slot()
    def _emit_fuel_changed(self):
        self.fuelChanged.emit()

    def _on_lap_completed(self, topic: str, data) -> None:
        if not isinstance(data, dict):
            return
        self._lapCount      = int(data.get("lap_num", self._lapCount + 1))
        self._lastLapTime   = float(data.get("lap_time", 0.0))
        # Trust the service's authoritative best-lap value when present so the
        # dash and the LapTimingService never disagree.
        if "best_lap_time" in data:
            self._bestLapTime = float(data["best_lap_time"])
        else:
            best = self._bestLapTime
            if best == 0.0 or self._lastLapTime < best:
                self._bestLapTime = self._lastLapTime
        self._gpsLapTimes.insert(0, data)
        if len(self._gpsLapTimes) > 200:
            self._gpsLapTimes = self._gpsLapTimes[:200]
        self._lapStartTs     = time.monotonic()   # duration anchor (see update_data)
        self._currentSector  = 0
        QMetaObject.invokeMethod(self, "_emit_lap_timing_changed", Qt.QueuedConnection)

    def _on_race_started(self, topic: str, data) -> None:
        # Official race start: clear the dash lap display so laps count from 1.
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

    def _on_track_profile_loaded(self, topic: str, data) -> None:
        QMetaObject.invokeMethod(self, "_emit_active_track_changed", Qt.QueuedConnection)

    @Slot()
    def _emit_lap_timing_changed(self):
        self.lapTimingChanged.emit()

    @Slot()
    def _emit_active_track_changed(self):
        self.activeTrackChanged.emit()

def _parse_lap_seconds(data):
    """Parse a lap time into float seconds from a number, a dict
    {seconds|ms|time|body}, or a 'M:SS.t' / 'SS.t' string. None if unparseable."""
    if isinstance(data, dict):
        for k in ("seconds", "time", "body"):
            if data.get(k) is not None:
                data = data[k]
                break
        else:
            if data.get("ms") is not None:
                try:
                    return max(0.0, float(data["ms"]) / 1000.0)
                except (TypeError, ValueError):
                    return None
            return None
    if isinstance(data, bool):
        return None
    if isinstance(data, (int, float)):
        return max(0.0, float(data))
    if isinstance(data, str):
        s = data.strip()
        try:
            if ":" in s:
                mm, rest = s.split(":", 1)
                return max(0.0, float(mm) * 60.0 + float(rest))
            return max(0.0, float(s))
        except (TypeError, ValueError):
            return None
    return None


def _parse_signed_seconds(data):
    """Parse a SIGNED duration into float seconds: number, or '±M:SS' / '±SS'
    string (leading +/- honored). None if unparseable. Unlike _parse_lap_seconds
    this keeps the sign (corrections can be negative)."""
    if isinstance(data, bool):
        return None
    if isinstance(data, (int, float)):
        return float(data)
    if isinstance(data, str):
        s = data.strip()
        neg = s.startswith("-")
        s = s.lstrip("+-").strip()
        try:
            if ":" in s:
                mm, rest = s.split(":", 1)
                v = float(mm) * 60.0 + float(rest)
            else:
                v = float(s)
            return -v if neg else v
        except (TypeError, ValueError):
            return None
    return None


class AdminBackend(QObject):
    """
    Backend for AdminWindow.qml — wraps race/stint/pit timers, flag management,
    and lap tracking. Exposed to QML as the `admin` context property.

    A 100 ms QTimer drives adminStateChanged so timer displays refresh smoothly
    without the main Dashboard 42 ms tick.
    """
    adminStateChanged = Signal()

    def __init__(
        self,
        race_timer:      RaceTimer,
        stint_timer:     StintTimer,
        bus:             TelemetryBus,
        overlay_manager: "OverlayManager",
        dashboard:       "Dashboard",
        chart_service:   "ChartDataService",
    ):
        super().__init__()
        self._race_timer      = race_timer
        self._stint_timer     = stint_timer
        self._pit_timer       = MonotonicTimer("pit", bus)  # base class = no persist
        self._overlay_manager = overlay_manager
        self._bus             = bus
        self._dashboard       = dashboard
        self._chart_service   = chart_service

        # Wired after construction in main(); guarded with getattr where used.
        self._lap_timing_service = None
        self._race_started       = False
        self._recording          = False

        # Pit history
        self._pit_history: list[dict] = []

        # Driver messages
        self._driver_messages: list[dict] = []
        bus.subscribe_prefix("event/driver_message", self._on_driver_message)
        # Race position from the server (delivered as an MQTT command, same inbound
        # path as flags). Marshalled onto the GUI thread before touching QML state.
        bus.subscribe("event/race_position", self._on_race_position)

        # Chart state
        self._chart_series:      list  = []   # up to 4 sensor keys
        self._chart_time_window: int   = 60   # seconds
        self._chart_paused:      bool  = False
        self._chart_events:      list  = []   # [{ts, type, label}]
        bus.subscribe_prefix("event/", self._on_chart_event)

        self._lap_times: list[dict] = []
        self._position_in_class: int = 0
        self._last_position_update_ts: float = 0.0
        self._position_decay_duration: float = float(getattr(config, "POSITION_DECAY_SECS", 60))

        # Server-driven race clock. When the pit wall/server pushes the race time
        # (event/race_time, from an MQTT `race_time` command), it becomes the
        # authoritative source for raceElapsed/raceRunning — the local monotonic
        # RaceTimer is bypassed for display. We extrapolate locally between
        # updates (sync_mono) so the clock ticks smoothly at 1 update/sec.
        self._server_race_active: bool = False
        self._server_race_base: float = 0.0          # elapsed secs at last sync
        self._server_race_running: bool = False
        self._server_race_sync_mono = None   # monotonic ts at last server sync
        bus.subscribe("event/race_time", self._on_race_time)

        # Target / best lap times (seconds), pushed by the server (MQTT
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
        self._race_cfg_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "race_config.json")
        self._race_cfg = self._load_race_config() or self._default_race_cfg()
        self._race_cfg_mtime = self._race_cfg_file_mtime()

        # Mode / lock state
        self._admin_mode: str = "pit"      # "pit" | "driving"
        self._admin_unlocked: bool = True   # pit mode = always accessible
        self._unlock_expires_at: float = 0.0
        self._driver_change_log: list[dict] = []

        self._relock_timer = QTimer()
        self._relock_timer.setSingleShot(True)
        self._relock_timer.setInterval(30_000)
        self._relock_timer.timeout.connect(self._do_relock)

        self._last_stint_pub = 0.0   # throttle for the display_stint mirror
        self._refresh_timer = QTimer()
        self._refresh_timer.timeout.connect(self._on_refresh)
        self._refresh_timer.start(100)

    # ── Race timer ────────────────────────────────────────────────────────────

    @Property(float, notify=adminStateChanged)
    def raceElapsed(self):
        if self._server_race_active:
            base = self._server_race_base
            if self._server_race_running and self._server_race_sync_mono is not None:
                base += time.monotonic() - self._server_race_sync_mono
            return base
        return self._race_timer.elapsed()

    @Property(bool, notify=adminStateChanged)
    def raceRunning(self):
        if self._server_race_active:
            return self._server_race_running
        return self._race_timer.is_running

    @Slot(float, bool)
    def applyServerRaceTime(self, elapsed_secs: float, running: bool):
        """Apply an authoritative race time pushed by the server. Switches the
        dash race clock to server-driven mode and re-syncs the local
        extrapolation base. Runs on the GUI thread (marshalled)."""
        self._server_race_active   = True
        self._server_race_base     = max(0.0, float(elapsed_secs))
        self._server_race_running  = bool(running)
        self._server_race_sync_mono = time.monotonic()
        self.adminStateChanged.emit()

    def _on_race_time(self, topic, data):
        """Bus callback for a server-pushed race time (runs on the MQTT network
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
                "stint_correction_secs": 0.0}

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

    @Property(float, notify=adminStateChanged)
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

    @Property(bool, notify=adminStateChanged)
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
        self.adminStateChanged.emit()

    @Slot()
    def setRaceStartNow(self):
        self.setRaceStartEpoch(time.time())

    @Slot(float)
    def setRaceDuration(self, secs: float):
        self._race_cfg["duration_secs"] = max(0.0, float(secs))
        self._save_race_config()
        self.adminStateChanged.emit()

    @Slot(float)
    def setRaceCorrection(self, secs: float):
        """Absolute correction offset (± seconds) applied to the countdown."""
        self._race_cfg["correction_secs"] = float(secs)
        self._save_race_config()
        self.adminStateChanged.emit()

    @Slot(float)
    def adjustRaceCorrection(self, delta_secs: float):
        """Nudge the correction by a delta (e.g. +90 for +1:30)."""
        cur = float(self._race_cfg.get("correction_secs") or 0.0)
        self.setRaceCorrection(cur + float(delta_secs))

    @Slot(float)
    def setRaceRemaining(self, secs: float):
        """Server-authoritative: start the countdown now with `secs` remaining.
        Anchors start=now, duration=secs, correction=0 so it counts down to 0."""
        secs = max(0.0, float(secs))
        self._race_cfg["start_epoch"] = time.time()
        self._race_cfg["duration_secs"] = secs
        self._race_cfg["correction_secs"] = 0.0
        self._save_race_config()
        self.adminStateChanged.emit()

    @Slot()
    def clearRace(self):
        """Clear the race countdown (no active race)."""
        self._race_cfg["start_epoch"] = None
        self._save_race_config()
        self.adminStateChanged.emit()

    def _on_race_cmd(self, topic, data):
        """Server-pushed race-countdown control (MQTT race_set / race_clear)."""
        if not isinstance(data, dict):
            return
        action = str(data.get("action") or "").lower()
        if action == "clear":
            QMetaObject.invokeMethod(self, "clearRace", Qt.QueuedConnection)
        elif action == "set":
            body = data.get("body")
            secs = None
            if isinstance(body, dict):
                if body.get("remaining_ms") is not None:
                    try: secs = float(body["remaining_ms"]) / 1000.0
                    except (TypeError, ValueError): secs = None
                elif body.get("remaining_s") is not None:
                    secs = _parse_lap_seconds(body.get("remaining_s"))
                else:
                    secs = _parse_lap_seconds(body)
            else:
                secs = _parse_lap_seconds(body)   # number or "H:MM:SS"
            if secs is not None:
                QMetaObject.invokeMethod(self, "setRaceRemaining",
                                         Qt.QueuedConnection, Q_ARG(float, secs))

    # ── Target / best lap (from server or race_config.json) ────────────────────
    @Property(float, notify=adminStateChanged)
    def targetLapTime(self):
        self._maybe_reload_race_config()
        try:
            return max(0.0, float(self._race_cfg.get("target_lap_secs") or 0.0))
        except (TypeError, ValueError):
            return 0.0

    @Property(float, notify=adminStateChanged)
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
        self.adminStateChanged.emit()

    @Slot(float)
    def setBestLapTime(self, secs: float):
        self._race_cfg["best_lap_secs"] = max(0.0, float(secs))
        self._save_race_config()
        self.adminStateChanged.emit()

    def _on_target_lap(self, topic, data):
        """Bus callback for a server-pushed target lap (MQTT network thread).
        Accepts a number (seconds), {seconds|ms|time}, or a 'M:SS.t' string."""
        secs = _parse_lap_seconds(data)
        if secs is not None:
            QMetaObject.invokeMethod(
                self, "setTargetLapTime", Qt.QueuedConnection, Q_ARG(float, secs)
            )

    def _on_best_lap(self, topic, data):
        """Bus callback for a server-pushed best lap (MQTT network thread)."""
        secs = _parse_lap_seconds(data)
        if secs is not None:
            QMetaObject.invokeMethod(
                self, "setBestLapTime", Qt.QueuedConnection, Q_ARG(float, secs)
            )

    # ── Gap to the car ahead (position in class − 1) ───────────────────────────
    @Property(float, notify=adminStateChanged)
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
        self.adminStateChanged.emit()

    def _on_gap_ahead(self, topic, data):
        """Bus callback for a server-pushed gap to the car ahead (seconds)."""
        secs = _parse_lap_seconds(data)
        if secs is not None:
            QMetaObject.invokeMethod(
                self, "setGapAhead", Qt.QueuedConnection, Q_ARG(float, secs)
            )

    # ── Stint timer (wall-clock anchored, counts UP) ───────────────────────────
    # Same principle as the race countdown but counting up from a start epoch
    # persisted in race_config.json, so it survives a restart. Started on demand;
    # correction_secs is a ± fudge applied later.
    @Property(float, notify=adminStateChanged)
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

    @Property(bool, notify=adminStateChanged)
    def stintStarted(self):
        self._maybe_reload_race_config()
        return self._race_cfg.get("stint_start_epoch") is not None

    @Slot(float)
    def setStintStartEpoch(self, epoch: float):
        self._race_cfg["stint_start_epoch"] = float(epoch)
        self._save_race_config()
        self.adminStateChanged.emit()

    @Slot()
    def setStintStartNow(self):
        self.setStintStartEpoch(time.time())

    @Slot()
    def resetStint(self):
        self._race_cfg["stint_start_epoch"] = None
        self._race_cfg["stint_correction_secs"] = 0.0
        self._save_race_config()
        self.adminStateChanged.emit()

    @Slot(float)
    def setStintCorrection(self, secs: float):
        self._race_cfg["stint_correction_secs"] = float(secs)
        self._save_race_config()
        self.adminStateChanged.emit()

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
        self.adminStateChanged.emit()

    def _on_refresh(self):
        """Drives the 100 ms QML refresh. The stint/countdown are NOT streamed as
        ticking values — the pit wall extrapolates them from the static anchors in
        race_config.json that mqtt_service mirrors into telemetry `extra`."""
        self.adminStateChanged.emit()

    def _on_stint_cmd(self, topic, data):
        """Server-pushed stint control (MQTT `stint` / `stint_*` command).
        data: {action: "start"|"reset"|"correction", body: <for correction>}.
        Runs on the MQTT network thread → marshal each call to the GUI thread."""
        if not isinstance(data, dict):
            return
        action = str(data.get("action") or "").lower()
        if action == "start":
            QMetaObject.invokeMethod(self, "setStintStartNow", Qt.QueuedConnection)
        elif action == "reset":
            QMetaObject.invokeMethod(self, "resetStint", Qt.QueuedConnection)
        elif action == "set":
            secs = _parse_lap_seconds(data.get("body"))  # unsigned "M:SS"/number
            if secs is not None:
                QMetaObject.invokeMethod(self, "setStintElapsed",
                                         Qt.QueuedConnection, Q_ARG(float, secs))
        elif action == "correction":
            body = data.get("body")
            # {adjust: N} = relative nudge; number / "±M:SS" / {set: N} = absolute
            if isinstance(body, dict) and body.get("adjust") is not None:
                secs = _parse_signed_seconds(body.get("adjust"))
                if secs is not None:
                    QMetaObject.invokeMethod(self, "adjustStintCorrection",
                                             Qt.QueuedConnection, Q_ARG(float, secs))
            else:
                val = body.get("set") if isinstance(body, dict) else body
                secs = _parse_signed_seconds(val)
                if secs is not None:
                    QMetaObject.invokeMethod(self, "setStintCorrection",
                                             Qt.QueuedConnection, Q_ARG(float, secs))

    @Slot()
    def raceStart(self):
        self._race_timer.start()
        self.adminStateChanged.emit()

    @Property(bool, notify=adminStateChanged)
    def raceStarted(self):
        return self._race_started

    @Property(bool, notify=adminStateChanged)
    def recording(self):
        return self._recording

    @Slot(str)
    def startRecording(self, driver=""):
        """Begin the official recording session with the chosen driver. Splits
        off a fresh, driver-tagged session so everything from here is grouped."""
        if driver:
            self._dashboard.switch_profile(driver)
        active_driver = driver or self._dashboard.activeProfileName
        self._recording = True
        self._bus.publish("event/recording_started", {"driver": active_driver})
        self.adminStateChanged.emit()

    @Slot()
    def stopRecording(self):
        """Mark recording as stopped (logger keeps a session open on disk, but
        the UI treats this as 'not recording' — START RACE is hidden again)."""
        self._recording    = False
        self._race_started = False
        self._bus.publish("event/recording_stopped", {})
        self.adminStateChanged.emit()

    @Slot(str)
    def startRace(self, driver=""):
        """Mark the official race start: optionally switch driver, restart lap
        counting from lap 1, restart the race timer, and split the recording
        into a new session named "Race" (the pre-race recording is kept)."""
        if driver:
            self._dashboard.switch_profile(driver)
        active_driver = driver or self._dashboard.activeProfileName

        # Lap counting restarts from lap 1 (timer laps + GPS lap timing).
        self._lap_times = []
        if self._lap_timing_service is not None:
            self._lap_timing_service.reset()

        # Race timer starts from the moment START RACE is pressed.
        self._race_timer.reset()
        self._race_timer.start()

        self._race_started = True
        self._bus.publish("event/race_started", {"driver": active_driver})
        self.adminStateChanged.emit()

    @Slot()
    def racePause(self):
        self._race_timer.pause()
        self.adminStateChanged.emit()

    @Slot()
    def raceReset(self):
        self._race_timer.reset()
        self._lap_times = []
        self.adminStateChanged.emit()

    @Slot()
    def raceLap(self):
        elapsed = self._race_timer.elapsed()
        prev = self._lap_times[-1]["elapsed"] if self._lap_times else 0.0
        split = elapsed - prev
        self._lap_times.append({
            "split": split,
            "elapsed": elapsed,
            "driver": self._dashboard.activeProfileName,
        })
        self._race_timer.lap()  # publishes event/lap → logger records it
        self.adminStateChanged.emit()

    # ── Stint timer ───────────────────────────────────────────────────────────

    @Property(float, notify=adminStateChanged)
    def stintElapsed(self):
        return self._stint_timer.elapsed()

    @Property(bool, notify=adminStateChanged)
    def stintRunning(self):
        return self._stint_timer.is_running

    @Slot()
    def stintStart(self):
        self._stint_timer.start()
        self.adminStateChanged.emit()

    @Slot()
    def stintPause(self):
        self._stint_timer.pause()
        self.adminStateChanged.emit()

    @Slot()
    def stintReset(self):
        self._stint_timer.reset()
        self.adminStateChanged.emit()

    # ── Pit timer ─────────────────────────────────────────────────────────────

    @Property(float, notify=adminStateChanged)
    def pitElapsed(self):
        return self._pit_timer.elapsed()

    @Property(bool, notify=adminStateChanged)
    def pitActive(self):
        return self._pit_timer.is_running

    @Slot()
    def pitStart(self):
        self._pit_timer.start()
        self.adminStateChanged.emit()

    @Slot()
    def pitStop(self):
        self._pit_timer.pause()
        self.adminStateChanged.emit()

    @Slot()
    def pitReset(self):
        self._pit_timer.reset()
        self.adminStateChanged.emit()

    # ── Flags ─────────────────────────────────────────────────────────────────

    @Property(str, notify=adminStateChanged)
    def currentFlag(self):
        flag = self._overlay_manager.get_top_flag()
        return flag.get("flag_type", "") if flag else ""

    @Property(float, notify=adminStateChanged)
    def flagCountdown(self):
        flag = self._overlay_manager.get_top_flag()
        if not flag or flag.get("expires_at") is None:
            return 0.0
        return max(0.0, flag["expires_at"] - time.time())

    @Property(str, notify=adminStateChanged)
    def flagState(self):
        flag = self._overlay_manager.get_top_flag()
        if not flag:
            return "none"
        return flag.get("ack_state", "pending")

    @Property("QVariantList", notify=adminStateChanged)
    def flagHistory(self):
        return self._overlay_manager.get_flag_event_log()

    @Slot(str)
    def setFlag(self, flag_type: str):
        self._overlay_manager.push_flag(flag_type, "", source="admin")
        self.adminStateChanged.emit()

    @Slot(str, str)
    def setFlagWithMessage(self, flag_type: str, message: str):
        self._overlay_manager.push_flag(flag_type, message.strip(), source="admin")
        self.adminStateChanged.emit()

    @Slot()
    def clearFlag(self):
        self._overlay_manager.cancel_top_flag()
        self.adminStateChanged.emit()

    # ── Lap times + race info ──────────────────────────────────────────────────

    @Property("QVariantList", notify=adminStateChanged)
    def lapTimes(self):
        return list(self._lap_times)

    @Property(int, notify=adminStateChanged)
    def lapNumber(self):
        return len(self._lap_times) + 1

    @Property(float, notify=adminStateChanged)
    def lastLapTime(self):
        return self._lap_times[-1]["split"] if self._lap_times else 0.0

    @Property(float, notify=adminStateChanged)
    def currentLapTime(self):
        elapsed = self._race_timer.elapsed()
        return elapsed - self._lap_times[-1]["elapsed"] if self._lap_times else elapsed

    # ── Position in class ─────────────────────────────────────────────────────

    @Property(float, notify=adminStateChanged)
    def now(self):
        """Current Unix timestamp — updates every 100 ms so QML freshness bindings refresh."""
        return time.time()

    @Property(int, notify=adminStateChanged)
    def positionInClass(self):
        return self._position_in_class

    @Property(float, notify=adminStateChanged)
    def lastPositionUpdateTs(self):
        return self._last_position_update_ts

    @Property(float, notify=adminStateChanged)
    def positionDecayDuration(self):
        return self._position_decay_duration

    @Slot(int)
    def setPositionInClass(self, pos: int):
        self._position_in_class = max(0, pos)
        self._last_position_update_ts = time.time()
        self.adminStateChanged.emit()
        # Mirror what the dash actually shows back to the server (car→server),
        # so the pit wall can confirm its position command landed.
        self._bus.publish("event/display_position", {
            "position": self._position_in_class,
            "ts":       self._last_position_update_ts,
        })

    def _on_race_position(self, topic, data):
        """Bus callback for server-pushed race position (runs on the MQTT network
        thread). Marshal to the GUI thread before mutating QML-facing state."""
        try:
            pos = int(data.get("position")) if isinstance(data, dict) else int(data)
        except (TypeError, ValueError):
            return
        QMetaObject.invokeMethod(
            self, "setPositionInClass", Qt.QueuedConnection, Q_ARG(int, pos)
        )

    # ── Admin mode / lock ─────────────────────────────────────────────────────

    @Property(str, notify=adminStateChanged)
    def adminMode(self):
        return self._admin_mode

    @Property(bool, notify=adminStateChanged)
    def adminUnlocked(self):
        return self._admin_unlocked

    @Property(float, notify=adminStateChanged)
    def unlockExpiresAt(self):
        return self._unlock_expires_at

    @Slot()
    def toggleMode(self):
        if self._admin_mode == "pit":
            self._admin_mode = "driving"
            self._admin_unlocked = False
            self._relock_timer.stop()
        else:
            self._admin_mode = "pit"
            self._admin_unlocked = True
        self._bus.publish("event/admin_mode", {"mode": self._admin_mode})
        self.adminStateChanged.emit()

    @Slot()
    def unlockTemporarily(self):
        if self._admin_mode == "driving":
            self._admin_unlocked = True
            self._unlock_expires_at = time.time() + 30.0
            self._relock_timer.stop()
            self._relock_timer.start()
            self.adminStateChanged.emit()

    def _do_relock(self):
        self._admin_unlocked = False
        self.adminStateChanged.emit()

    # ── Driver change approval ─────────────────────────────────────────────────

    @Property("QVariantList", notify=adminStateChanged)
    def driverChangeLog(self):
        return list(self._driver_change_log)

    @Slot(str, str, str, str)
    def updateSessionMeta(self, car: str, track: str, driver: str, notes: str) -> None:
        """Publish session metadata on the bus (e.g. for downstream consumers)."""
        self._bus.publish("event/session_info", {
            "car":    car.strip(),
            "track":  track.strip(),
            "driver": driver.strip(),
            "notes":  notes.strip(),
        })

    @Slot(str, str, bool)
    def approveDriverChange(self, new_driver: str, reason: str, sync_stint: bool):
        out_driver = self._dashboard.activeProfileName
        if not new_driver or new_driver == out_driver:
            return
        entry = {
            "ts":         time.time(),
            "driver_out": out_driver,
            "driver_in":  new_driver,
            "reason":     reason.strip(),
            "sync_stint": sync_stint,
        }
        self._bus.publish("event/driver_change", entry)
        self._driver_change_log.insert(0, entry)
        if len(self._driver_change_log) > 50:
            self._driver_change_log = self._driver_change_log[:50]
        self._dashboard.switch_profile(new_driver)
        if sync_stint:
            self._stint_timer.reset()
            if self._race_timer.is_running:
                self._stint_timer.start()
        self.adminStateChanged.emit()


    # ── Charts ────────────────────────────────────────────────────────────────

    # ── Driver messages ────────────────────────────────────────────────────────

    def _on_driver_message(self, topic: str, data) -> None:
        self._driver_messages.insert(0, data)
        if len(self._driver_messages) > 30:
            self._driver_messages = self._driver_messages[:30]
        self.adminStateChanged.emit()

    @Property("QVariantList", notify=adminStateChanged)
    def driverMessages(self):
        return list(self._driver_messages)

    def _on_chart_event(self, topic: str, data) -> None:
        event_type = topic[len("event/"):]
        labels = {
            "lap":            "LAP",
            "driver_change":  "DRV",
            "flag_raised":    "FLAG",
            "flag_cleared":   "CLR",
            "pit_in":         "PIT IN",
            "pit_out":        "PIT OUT",
        }
        if event_type not in labels:
            return
        self._chart_events.insert(0, {
            "ts":    time.time(),
            "type":  event_type,
            "label": labels[event_type],
        })
        if len(self._chart_events) > 300:
            self._chart_events = self._chart_events[:300]

    @Property("QVariantList", notify=adminStateChanged)
    def chartSeries(self):
        return list(self._chart_series)

    @Property(int, notify=adminStateChanged)
    def chartTimeWindow(self):
        return self._chart_time_window

    @Property(bool, notify=adminStateChanged)
    def chartPaused(self):
        return self._chart_paused

    @Slot(int)
    def setChartTimeWindow(self, secs: int):
        self._chart_time_window = max(10, secs)
        self.adminStateChanged.emit()

    @Slot()
    def toggleChartPause(self):
        self._chart_paused = not self._chart_paused
        self.adminStateChanged.emit()

    @Slot(str)
    def toggleChartChannel(self, key: str):
        if key in self._chart_series:
            self._chart_series.remove(key)
        elif len(self._chart_series) < 4:
            self._chart_series.append(key)
        self.adminStateChanged.emit()

    @Slot(str, int, result="QVariantList")
    def getChartPoints(self, key: str, n_points: int = 200) -> list:
        return self._chart_service.get_chart_data_windowed(
            key, float(self._chart_time_window), n_points
        )

    @Slot(result="QVariantList")
    def getChartEvents(self) -> list:
        _colors = {
            "lap":           "#2ECC71",
            "driver_change": "#4a90d9",
            "flag_raised":   "#E74C3C",
            "flag_cleared":  "#F39C12",
            "pit_in":        "#FFD700",
            "pit_out":       "#FFD700",
        }
        now    = time.time()
        cutoff = now - self._chart_time_window
        return [
            {
                "x_offset":   ev["ts"] - cutoff,
                "type":       ev["type"],
                "label":      ev["label"],
                "color_hint": _colors.get(ev["type"], "#FFD700"),
            }
            for ev in self._chart_events
            if ev["ts"] >= cutoff
        ]


    # ── Pit history ───────────────────────────────────────────────────────────

    @Property("QVariantList", notify=adminStateChanged)
    def pitHistory(self):
        return list(self._pit_history)

    @Slot(str, str, str)
    def savePitstop(self, driver_in: str, notes: str, tasks_json: str):
        import json as _json
        try:
            tasks = _json.loads(tasks_json) if tasks_json.strip() else []
        except Exception:
            tasks = []
        entry = {
            "ts":         time.time(),
            "duration":   self._pit_timer.elapsed(),
            "driver_out": self._dashboard.activeProfileName,
            "driver_in":  driver_in.strip(),
            "notes":      notes.strip(),
            "tasks":      tasks,
            "lap":        len(self._lap_times),
        }
        self._pit_history.insert(0, entry)
        if len(self._pit_history) > 100:
            self._pit_history = self._pit_history[:100]
        self._bus.publish("event/pit_out", {
            "driver_out": entry["driver_out"],
            "driver_in":  entry["driver_in"],
            "duration":   entry["duration"],
            "lap":        entry["lap"],
        })
        self.adminStateChanged.emit()

    # ── Team members ──────────────────────────────────────────────────────────

    @Property("QVariantList", notify=adminStateChanged)
    def teamMembers(self):
        dm = self._dashboard._driver_manager
        active = self._dashboard.activeProfileName
        return [
            {
                "name":     name,
                "role":     dm.get_member_role(name),
                "isActive": name == active,
            }
            for name in dm.get_profiles()
        ]

    @Slot(str, str)
    def createTeamMember(self, name: str, role: str):
        dm = self._dashboard._driver_manager
        ok = dm.create_driver(name.strip())
        if ok and role.strip() and role.strip() != "driver":
            dm.set_member_role(name.strip(), role.strip())
        self._dashboard.driverProfilesChanged.emit()
        self.adminStateChanged.emit()

    @Slot(str, str)
    def setMemberRole(self, name: str, role: str):
        self._dashboard._driver_manager.set_member_role(name, role)
        self.adminStateChanged.emit()

    @Slot(str)
    def deleteTeamMember(self, name: str):
        self._dashboard._driver_manager.delete_driver(name)
        self._dashboard.driverProfilesChanged.emit()
        self.adminStateChanged.emit()

    # ── Sensor thresholds ─────────────────────────────────────────────────────

    @Slot(result="QVariantList")
    def getSensorThresholds(self) -> list:
        profiles = load_sensor_profiles()
        return [
            {
                "key":            k,
                "displayName":    v.get("displayName", k),
                "unit":           v.get("unit", ""),
                "warning":        float(v.get("warning", 0)),
                "alarm":          float(v.get("alarm", 0)),
                "min":            float(v.get("min", 0)),
                "max":            float(v.get("max", 100)),
                "alarmDirection": v.get("alarmDirection", "high"),
            }
            for k, v in profiles.items()
        ]

    @Slot(str, float, float)
    def setSensorThreshold(self, key: str, warning: float, alarm: float):
        profiles = load_sensor_profiles()
        if key in profiles:
            profiles[key]["warning"] = warning
            profiles[key]["alarm"]   = alarm
            save_sensor_profiles(profiles)
            self._dashboard.update_sensor_profiles()
        self.adminStateChanged.emit()

    @Slot(str, str)
    def setSensorDirection(self, key: str, direction: str):
        if direction not in ("high", "low"):
            return
        profiles = load_sensor_profiles()
        if key in profiles:
            profiles[key]["alarmDirection"] = direction
            save_sensor_profiles(profiles)
            self._dashboard.update_sensor_profiles()
        self.adminStateChanged.emit()

    @Slot()
    def completeSession(self) -> None:
        """Pause timers (persists state), flush logger, quit application."""
        if self._race_timer.is_running:
            self._race_timer.pause()
        if self._stint_timer.is_running:
            self._stint_timer.pause()
        self._bus.publish("event/session_end", {"reason": "manual"})
        QApplication.instance().quit()

    # ── GPS lap timing (force triggers for testing) ────────────────────────────

    @Slot()
    def forceLapTrigger(self):
        if self._dashboard._lap_timing_service:
            self._dashboard._lap_timing_service.force_start_finish()

    @Slot()
    def forceSector1Trigger(self):
        if self._dashboard._lap_timing_service:
            self._dashboard._lap_timing_service.force_sector1()

    @Slot()
    def forceSector2Trigger(self):
        if self._dashboard._lap_timing_service:
            self._dashboard._lap_timing_service.force_sector2()


def button_listener(dashboard):
    while True:
        try:
            btn = read_zigbee_buttons()
        except (EOFError, OSError):
            # stdin closed (e.g. launched without a terminal) — back off instead
            # of spinning or letting the thread die on an uncaught exception.
            time.sleep(0.5)
            continue
        except Exception as e:
            # Any other decode/parse error must not kill the listener — that would
            # silently drop ALL physical button input for the rest of the session.
            print(f"[buttons] read error: {e}")
            time.sleep(0.2)
            continue
        if btn:
            QMetaObject.invokeMethod(
                dashboard,
                "handle_button",
                Qt.QueuedConnection,
                Q_ARG(str, btn)
            )
        else:
            time.sleep(0.05)


def _clear_qt_location_cache():
    """Remove any stale Qt Location providers cache that could override plugin settings."""
    import shutil
    home = os.path.expanduser("~")
    candidates = [
        os.path.join(home, ".cache", "QtLocation"),
        os.path.join(home, ".cache", "qt", "QtLocation"),
        os.path.join(home, ".local", "share", "QtLocation"),
    ]
    for d in candidates:
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)


# Set by main() to the service-cleanup closure; called on quit and by restartApp.
_service_cleanup = None


def main():
    # ── CLI flags ─────────────────────────────────────────────────────────────
    # Simulation has been removed entirely: the app always runs on real hardware
    # (real CAN → Picos, TPMS, GNSS and OBD). No fake/simulated data is ever
    # produced. The legacy --sim / --real-gps flags are accepted but ignored.

    _clear_qt_location_cache()

    # ── Qt application ────────────────────────────────────────────────────────
    app = QApplication(sys.argv)
    font_path = os.path.join(os.path.dirname(__file__), "assets", "fonts",
                             "AspireSCBlackOblique-Regular.ttf")
    font_id = QFontDatabase.addApplicationFont(font_path)
    if font_id < 0:
        print("Warning: can't load font.")
    else:
        families = QFontDatabase.applicationFontFamilies(font_id)
        print("Loaded font families:", families)

    # ── Service layer ─────────────────────────────────────────────────────────
    bus = TelemetryBus()
    state_store = StateStore(bus)

    sensor_profiles = load_sensor_profiles()
    overlay_manager = OverlayManager(bus, sensor_profiles)
    driver_manager = DriverManager(bus)
    chart_service = ChartDataService(bus)
    race_timer = RaceTimer(bus)
    stint_timer = StintTimer(bus)

    # ── GPS / track / lap services ─────────────────────────────────────────────
    track_profile_svc = TrackProfileService(bus, config.TRACK_PROFILES_DB)

    smooth_alpha    = getattr(config, "GPS_SMOOTH_ALPHA",    0.35)
    hdop_threshold  = getattr(config, "GPS_HDOP_THRESHOLD",  3.0)

    # Real GNSS only. ModemManager owns the AT ports for 4G, so read the modem's
    # raw NMEA stream directly (and let MM power the GNSS in unmanaged mode).
    modem_worker = None
    gps_service = None
    if getattr(config, "GPS_ENABLED", True):
        gps_service = NmeaGPSService(
            bus,
            nmea_port=getattr(config, "GPS_NMEA_PORT", "/dev/ttyUSB1"),
            baudrate=config.GPS_BAUDRATE,
            quality_threshold=config.GPS_QUALITY_THRESHOLD,
            smooth_alpha=smooth_alpha,
        )
    else:
        print("[GPS] disabled (config.GPS_ENABLED=0) — skipping NmeaGPSService")

    lap_timing_svc = LapTimingService(
        bus, track_profile_svc,
        config.GPS_MIN_LAP_TIME,
        config.GPS_CROSSING_COOLDOWN,
        config.GPS_QUALITY_THRESHOLD,
        hdop_threshold,
    )
    if gps_service is not None:
        gps_service.start()
    lap_timing_svc.start()

    # ── External MQTT integration (Electra Racing) ─────────────────────────────
    mqtt_service = None
    if getattr(config, "MQTT_ENABLED", False):
        mqtt_service = MqttTelemetryService(
            bus, state_store, overlay_manager,
            host=config.MQTT_HOST,
            port=config.MQTT_PORT,
            user=config.MQTT_USER,
            password=config.MQTT_PASS,
            car_key=config.MQTT_CAR_KEY,
            qos=config.MQTT_QOS,
            publish_interval=config.MQTT_PUBLISH_INTERVAL,
            heartbeat_interval=config.MQTT_HEARTBEAT_INTERVAL,
            session_file=config.MQTT_SESSION_FILE,
            fallback_session_id=config.MQTT_SESSION_ID,
            buffer_max=config.MQTT_BUFFER_MAX,
            outbox_path=config.MQTT_OUTBOX_DB,
        )
        mqtt_service.start()

    # ── Acquisition (real hardware only) ───────────────────────────────────────
    can_service = CANService(bus, config.CAN_INTERFACE, config.CAN_BITRATE)
    can_service.start()
    tpms_service = TPMSService(bus, config.RTL433_ARGS, config.TPMS_ID_MAP)
    tpms_service.start()

    # OBD always runs on the real adapter (never simulated), even under --sim.
    # It reports its true status on the bus (connected / disconnected / unavailable).
    # OBD_MODE selects how we read the vLinker: passive CAN monitor (rich, default)
    # or classic PID polling.
    if getattr(config, "OBD_MODE", "monitor") == "monitor":
        from services.elm_can_sniffer import ElmCanSnifferService
        obd_service = ElmCanSnifferService(bus, config.OBD_PORT)
    else:
        obd_service = OBDService(bus, config.OBD_PORT)
    obd_service.start()

    # Optional: passive sniff of the NC's OBD-port CAN (high-rate engine/chassis).
    # Off unless a CAN interface is wired to the OBD port and IDs are verified.
    can_obd_service = None
    if getattr(config, "OBD_CAN_ENABLED", False):
        from services.can_obd_service import CanObdService
        can_obd_service = CanObdService(bus, config.OBD_CAN_INTERFACE, config.OBD_CAN_BITRATE)
        can_obd_service.start()

    # Local CSV logger: dumps every live channel (StateStore) to disk every 5 s.
    # Runs in-process so it shares the one OBD stream — no serial-port contention,
    # works alongside the dashboard. See obd_logs/obd_full_log.csv.
    from services.local_csv_logger import LocalCsvLoggerService
    csv_logger = LocalCsvLoggerService(
        state_store,
        os.path.join(os.path.dirname(os.path.abspath(__file__)), "obd_logs", "obd_full_log.csv"),
        period=getattr(config, "CSV_LOG_PERIOD", 5.0),
    )
    csv_logger.start()

    # ── QML engine ────────────────────────────────────────────────────────────
    engine = QQmlApplicationEngine()
    dashboard = Dashboard(bus, state_store, overlay_manager, driver_manager, chart_service)
    dashboard._appEngine = engine
    dashboard._track_profile_service = track_profile_svc
    dashboard._lap_timing_service    = lap_timing_svc
    dashboard._replay_service        = ReplayService(bus)
    admin_backend = AdminBackend(race_timer, stint_timer, bus, overlay_manager, dashboard, chart_service)
    admin_backend._lap_timing_service = lap_timing_svc
    # Seed the MQTT display-mirror with the current dash mode (mqtt subscribed at start()).
    bus.publish("event/admin_mode", {"mode": admin_backend._admin_mode})

    # Register context properties before loading any QML
    engine.rootContext().setContextProperty("dashboard", dashboard)
    engine.rootContext().setContextProperty("admin", admin_backend)

    # Load dash window (must be first — code paths use rootObjects()[0])
    dash_qml = os.path.abspath("car/DashWindow.qml")
    engine.load(dash_qml)
    if not engine.rootObjects():
        print("Error: car/DashWindow.qml not loaded.")
        sys.exit(-1)

    # Load admin window
    admin_qml = os.path.abspath("admin/AdminWindow.qml")
    engine.load(admin_qml)

    # NOTE: we intentionally do NOT open a second driver-dash window on the big
    # (admin) screen anymore — it was a full second racing-dashboard window that
    # looked like a duplicate app instance. rootObjects() now holds just
    # [0]=dash, [1]=admin. (The admin window's own embedded mirror is separate.)

    root_objs = engine.rootObjects()
    dash_win  = root_objs[0]
    admin_win = root_objs[1] if len(root_objs) > 1 else None

    # ── Screen assignment (bind each window to a SPECIFIC physical output) ──────
    # The car dashboard always shows on its panel; the admin app always shows on
    # its monitor. A window is shown only if its target screen is connected:
    #   • car panel only     → just the car dashboard
    #   • admin monitor only → just the admin app
    #   • both               → dashboard on panel, admin on monitor
    # Both QML windows always stay LOADED (rootObjects()[0]=dash, [1]=admin) — the
    # ones whose screen is absent are simply never shown.
    screens = app.screens()
    n_screens = len(screens)

    def _find_screen(name):
        """Match a QScreen by connector name / manufacturer / model (ci substring)."""
        if not name:
            return None
        want = name.lower()
        for s in screens:
            fields = (s.name(), s.manufacturer(), s.model())
            if any(want in (f or "").lower() for f in fields):
                return s
        return None

    dash_screen  = _find_screen(getattr(config, "DASH_SCREEN_NAME", None))
    admin_screen = _find_screen(getattr(config, "ADMIN_SCREEN_NAME", None))

    # Fallback to configured index only if the car panel can't be matched by name
    # (e.g. an unknown display) so the dashboard never ends up with no screen.
    if dash_screen is None and n_screens:
        idx = min(config.DASH_SCREEN_INDEX, n_screens - 1)
        # don't steal the admin monitor if that's the only screen present
        if admin_screen is None or screens[idx] is not admin_screen:
            dash_screen = screens[idx]

    if dash_screen is not None:
        dash_win.setScreen(dash_screen)
        dash_win.showFullScreen()

    if admin_win and admin_screen is not None:
        admin_win.setScreen(admin_screen)
        admin_win.show()

    print("[main] screens=%d | dash=%s | admin=%s" % (
        n_screens,
        ("hidden" if dash_screen is None else "→ %s" % dash_screen.name()),
        ("hidden" if (admin_win is None or admin_screen is None)
         else "→ %s" % admin_screen.name()),
    ), flush=True)

    dashboard._apply_profile()

    threading.Thread(target=button_listener, args=(dashboard,), daemon=True).start()

    # Single cleanup path for every service, used on normal quit AND on restartApp
    # (os.execv). Guarded so it runs once even if both fire. Each stop is isolated
    # so one failing service can't leave the rest running.
    _cleaned = {"done": False}

    def _cleanup_services():
        if _cleaned["done"]:
            return
        _cleaned["done"] = True
        for name, svc in (
            ("mqtt", mqtt_service), ("gps", gps_service), ("obd", obd_service),
            ("can_obd", can_obd_service), ("can", can_service),
            ("tpms", tpms_service), ("lap_timing", lap_timing_svc),
            ("csv_logger", csv_logger),
        ):
            if svc is None:
                continue
            try:
                svc.stop()
            except Exception as e:
                print(f"[shutdown] {name}.stop() failed: {e}")

    global _service_cleanup
    _service_cleanup = _cleanup_services
    app.aboutToQuit.connect(_cleanup_services)

    ret = app.exec()
    _cleanup_services()
    sys.exit(ret)


if __name__ == "__main__":
    main()
