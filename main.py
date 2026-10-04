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
from PySide6.QtQml import QQmlApplicationEngine

from sensor_profiles import (load_sensor_profiles, save_sensor_profiles,
                             get_sensor_list_for_qml)
import config

from backend.modules import (MODULES, CYCLE_ORDER, module_by_id, module_position_count,
                             module_id_for_file, registry_for_qml)
from backend.verdict import CALM
from backend.inbox import Inbox
from backend.ackflash import AckFlash
from backend.commands import (VIEWS, next_view, gauge_menu_should_close, takeover_ok_consumes,
                              menu_payload, module_menu_available, MENU_LEVEL_POSITION)
# Aliased: the Dashboard slot below is also called menu_action (QML calls it
# by that name), and the alias keeps the two visibly distinct.
from backend.commands import menu_action as menu_action_rule
from backend.ui_settings import load_ui_settings, save_ui_settings
from backend.display_state import build_display_state
from backend.diag import diag_rows
from backend.stopdetect import StopDetector, fresh_speed
from backend.sensor_catalog import CATALOG as SENSOR_CATALOG

from services.telemetry_bus import TelemetryBus
from services.state_store import StateStore
from services.overlay_manager import OverlayManager
from services.driver_manager import DriverManager
from services.can_service import CANService
from services.obd_service import OBDService
from services.tpms_service import TPMSService
from services.chart_service import ChartDataService
from services.timers import RaceTimer, StintTimer
from services.gps_service import ModemSerialWorker, GPSService, NmeaGPSService
from services.racebox_service import RaceBoxService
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
    "simulated_temp":       12,   # synthetic channel (services/sim_sensor_service.py)
}
_N_SENSOR_SLOTS = 15  # keep room for future sensors

# A sensor counts as "no reading" (dash shows "—") until its bus key has been
# received, and again once it stops updating for this long. TPMS sensors only
# transmit every few minutes, so they get a much longer window.
_SENSOR_STALE_SECS      = 30.0
_SENSOR_STALE_SECS_TPMS = 600.0

def _sensor_stale_after(key: str) -> float:
    return _SENSOR_STALE_SECS_TPMS if key.startswith("tire_pressure") else _SENSOR_STALE_SECS

# Layout dimensions (avoid hard-coded magic numbers in button navigation).
_N_SECTIONS = 3                 # left / middle / right slots
_N_MODULES  = len(MODULES)      # selectable widgets when cycling a slot

# Legacy sectionSensorSelection indices (0-8) that DashContent.qml still reads,
# reverse-mapped from the new module ids (1-7) until Plan 2 rewrites the QML.
_ID_TO_LEGACY_INDEX = {1: 0, 2: 7, 3: 8, 4: 6, 5: 3, 6: 1, 7: 5}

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

# Levels where a still-pending takeover is NOT the visible top layer (task-9
# fix round 2) — every _OVERLAY_LEVELS (those Loaders paint above Takeover,
# fix round 1's z-order fix) plus LEVEL_SECTION/LEVEL_GAUGE_MENU (the driver
# is actively navigating a slot). Only outside all of these does
# takeover_ok_consumes() let OK/Cancel fall to _ack_expired_takeover()
# instead of whatever's actually focused.
_TAKEOVER_BLOCKING_LEVELS = _OVERLAY_LEVELS + (LEVEL_SECTION, LEVEL_GAUGE_MENU)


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
    inboxChanged = Signal()
    gaugeMenuActiveChanged = Signal()
    gaugeMenuHintChanged = Signal()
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
    verdictChanged = Signal()
    viewChanged = Signal()
    nightChanged = Signal()
    diagChanged = Signal()
    takeoverAckFlashChanged = Signal()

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
        self._sensorAvailable = [False] * _N_SENSOR_SLOTS   # per index: fresh reading present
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
        self._inbox = Inbox()
        self._last_ack_ts: float = 0.0
        # 1.2 s "POTWIERDZONE" takeover flash after acknowledge_flag (R31) —
        # the boolean transitions are polled from update_data()'s existing
        # timer (see there), not a new one.
        self._ack_flash = AckFlash()
        self._ack_flash_active = False

        self._dashboardLevel = 1
        self._selectedSection = -1
        self._sectionSensorSelection = [1, 1, 1]  # module ids (1-7), default "nadzor"

        self._gaugeMenuActive = [False, False, False]
        self._gaugeAdjusting = [False, False, False]
        # Where the open module menu currently is (backend.commands'
        # MENU_LEVEL_*): 1 style, 2 position, 3 channel. The level lives in
        # QML (the module owns its own cursor/lists) and is mirrored here by
        # set_gauge_menu_level() on every level change, because Python still
        # owns the one decision that ends the flow — see
        # gauge_menu_should_close() and handle_button's LEVEL_GAUGE_MENU
        # branch. None of it reaches QML: the slot only ever feeds that
        # decision. `_gauge_menu_first_level`/`_gauge_menu_has_positions` come
        # from the same call: they are the module's own shape (styleCount,
        # how many positions it has), which Python has no other way to know.
        # The defaults are the safe fallback for a module that never reports
        # (then OK/Cancel simply closes, as it did before this menu existed).
        self._gaugeMenuLevel = MENU_LEVEL_POSITION
        self._gauge_menu_first_level = MENU_LEVEL_POSITION
        self._gauge_menu_has_positions = False
        # Keymap line for the level on screen, as generated by the card
        # itself (ModuleMenu.hintText) and handed over in report_menu —
        # so the rail shows the very same string the slot does.
        self._gauge_menu_hint = ""

        self._signalStrength = 0
        self._serverConnected = False
        self._networkName = ""

        self._verdict = {"level": "calm", "text": CALM, "key": None}
        self._verdict_last_ts = 0.0

        # ── Konsola view / night mode (pit-wall-driven, see backend/commands.py) ──
        self._currentView = "overview"
        self._nightMode = bool(load_ui_settings().get("night", False))

        # ── Konsola Zjazd auto-enter (task-11, spec R38) ──────────────────────
        # `_stint_started_provider` is injected from main() once AdminBackend
        # exists (AdminBackend is built after Dashboard — see the fuel_provider/
        # lap_times_provider comment on AdminBackend.__init__ for the same
        # cross-object-injection pattern, just in the other direction here).
        self._stint_started_provider = None
        self._stop_detector = StopDetector()
        self._stop_entered_ts: float | None = None

        # ── Konsola diagnostics rows (backend/diag.py) ────────────────────────
        self._mqtt = None   # injected after construction, see set_mqtt_service()
        self._diagRows: list = []
        self.diagTimer = QTimer()
        self.diagTimer.timeout.connect(self._refresh_diag)
        self.diagTimer.start(2000)
        self._refresh_diag()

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
        bus.subscribe("event/save_layout",        self._on_save_layout)
        # AdminBackend has no direct reference to Dashboard, so a race_clear
        # command (see AdminBackend._on_race_cmd) reaches the inbox via the
        # bus instead — same marshal-to-GUI-thread pattern as _on_save_layout.
        bus.subscribe("event/inbox_clear",        self._on_inbox_clear)
        # Pit-wall Konsola commands (see backend/commands.py: view, night).
        bus.subscribe("event/set_view",           self._on_set_view)
        bus.subscribe("event/night",              self._on_night)
        # Layout (active driver-profile config) — from the car's own inputs or
        # the pit wall, both via backend/controls.py ("layout").
        bus.subscribe("event/set_layout",         self._on_set_layout)
        self._controls = None   # ControlCenter, injected from main()

    # ---------- PROPERTIES ----------
    @Property("QVariantList", notify=sensorValuesChanged)
    def sensorValues(self):
        return self._sensorValues

    @Property("QVariantList", notify=selectionChanged)
    def sectionSensorSelection(self):
        # DashContent.qml still indexes its own legacy 0-8 module list; translate
        # the new module ids (1-7) back until Plan 2 rewrites the QML.
        return [_ID_TO_LEGACY_INDEX.get(mid, 0) for mid in self._sectionSensorSelection]

    @Property("QVariantList", notify=selectionChanged)
    def sectionModuleIds(self):
        return self._sectionSensorSelection

    @Property("QVariantList", constant=True)
    def moduleRegistry(self):
        return registry_for_qml()

    @Property("QVariantList", constant=True)
    def cycleOrder(self):
        return CYCLE_ORDER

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

    @Property(str, notify=gaugeMenuHintChanged)
    def gaugeMenuHint(self):
        """The open menu's keymap line, generated once by the card that
        shows it (car/console/ModuleMenu.qml's `hintText`) and passed
        through report_menu. Console.qml's rail renders this verbatim
        instead of re-deriving it: the line depends on the row under the
        cursor and on whether the level is the first one shown, and every
        place that tried to recompute it from the level number alone has
        got it wrong at least once."""
        return self._gauge_menu_hint

    @Property(bool, notify=selectionChanged)
    def selectedModuleHasMenu(self):
        """Whether OK on the currently selected slot opens a module menu at
        all — False for a single-style module with no positions
        (Opony/Wyścig). The rail says so instead of the press doing nothing
        unexplained."""
        if not 0 <= self._selectedSection < _N_SECTIONS:
            return True
        try:
            mod = module_by_id(self._sectionSensorSelection[self._selectedSection])
        except KeyError:
            return True
        return module_menu_available(mod["styles"], module_position_count(mod["id"]) > 0)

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

    # ---------- VERDICT (top strip) ----------
    @Property(str, notify=verdictChanged)
    def verdictLevel(self):
        return self._verdict["level"]

    @Property(str, notify=verdictChanged)
    def verdictText(self):
        return self._verdict["text"]

    @Property(str, notify=verdictChanged)
    def verdictKey(self):
        return self._verdict["key"] or ""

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

    @staticmethod
    def _flag_kind_and_text(flag: dict) -> tuple[str, str]:
        """Shared by check_warnings (inbox logging) and takeoverState (QML
        summary) so both agree on how a raw OverlayManager flag dict maps to
        an inbox kind/headline."""
        flag_type = flag.get("flag_type", "")
        kind = "pit" if flag_type == "pit" else "info" if flag_type == "info" else "flag"
        text = flag.get("message") or f"{flag_type.upper()} FLAG"
        return kind, text

    @Property("QVariantMap", notify=inboxChanged)
    def takeoverState(self):
        """{id, kind, text, state} for the pit-wall takeover, derived solely
        from the inbox (`Inbox.takeover_state()`) — not the flag overlay,
        which is transient (auto-expires after 30 s) and cannot represent
        the "acked" state (`OverlayManager.acknowledge_flag` removes the
        overlay). The inbox is the single source of truth for takeover, so
        this notifies on `inboxChanged` (every mutation path already emits
        it: check_warnings, acknowledge_flag, inbox_mark_done, clear_inbox)."""
        return self._inbox.takeover_state()

    @Slot(str)
    def acknowledge_flag(self, overlay_id: str):
        self._overlay_manager.acknowledge_flag(overlay_id)
        self._inbox.ack(overlay_id)
        self._trigger_ack_flash()
        flag = self._overlay_manager.get_top_flag()
        self._activeFlagOverlay = flag if flag else {}
        self.flagOverlayChanged.emit()
        self.inboxChanged.emit()
        self._schedule_display_publish()

    def _trigger_ack_flash(self) -> None:
        """Common tail of acknowledge_flag() / _ack_expired_takeover(): starts
        the 1.2 s "POTWIERDZONE" AckFlash window and tells QML to re-read
        takeoverAckFlash right away (see there for the expiry side)."""
        self._last_ack_ts = time.time()
        self._ack_flash.trigger(self._last_ack_ts)
        self._ack_flash_active = True
        self.takeoverAckFlashChanged.emit()

    def _ack_expired_takeover(self, entry_id: str) -> None:
        """OK/Cancel dismissing a still-pending pit/info takeover whose
        OverlayManager entry already auto-expired (30 s) — fix round 1
        (Task 9 review): without this, `hasFlagOverlay` goes False on
        expiry but `takeoverState.state` (Inbox-derived, no timeout of its
        own — see Inbox.takeover_state()) stays "pending" forever, and
        handle_button's OK/Cancel only ever reached acknowledge_flag via
        `hasFlagOverlay` — an un-dismissable takeover. Same inbox-ack +
        AckFlash tail as acknowledge_flag, minus the OverlayManager /
        activeFlagOverlay bookkeeping (there's no overlay entry left to
        acknowledge)."""
        self._inbox.ack(entry_id)
        self._trigger_ack_flash()
        self.inboxChanged.emit()
        self._schedule_display_publish()

    @Property(bool, notify=takeoverAckFlashChanged)
    def takeoverAckFlash(self):
        """True for 1.2 s after acknowledge_flag (backend/ackflash.py) — the
        Takeover.qml "POTWIERDZONE" green screen. The property's own value
        transitions on its own timer-less clock (AckFlash.active(now)); the
        `takeoverAckFlashChanged` emit that tells QML to re-read it happens
        here on trigger, and from update_data() when the window lapses."""
        return self._ack_flash.active(time.time())

    # ---------- INBOX (pit-wall message log) ----------
    @Property("QVariantList", notify=inboxChanged)
    def inbox(self):
        return self._inbox.items()

    @Slot(str)
    def inbox_mark_done(self, id: str):
        if self._inbox.mark_done(id):
            self.inboxChanged.emit()
            self._schedule_display_publish()

    @Slot()
    def clear_inbox(self):
        self._inbox.clear()
        self.inboxChanged.emit()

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
            prev_id = self._activeFlagOverlay.get("id")
            if new_flag and new_flag.get("id") != prev_id:
                kind, text = self._flag_kind_and_text(new_flag)
                self._inbox.add_incoming(new_flag["id"], kind, text)
                self.inboxChanged.emit()
                self._schedule_display_publish()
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
    def getSensorAvailable(self):
        """Per registry index: True only while a fresh reading exists (see
        _SENSOR_STALE_SECS). Modules show "—" for False instead of a bogus 0."""
        return list(self._sensorAvailable)

    @Slot(result="QVariantList")
    def sensorCatalogBySource(self):
        """Full sensor catalog grouped by source (for the DiagTab)."""
        from sensor_catalog import grouped_by_source
        return grouped_by_source()

    @Slot(result="QVariantMap")
    def sensorValuesByKey(self):
        """Live value for every published bus key (catalog channels) that is
        still fresh — a key that stopped updating (adapter unplugged) drops out,
        so modules fall back to "—" instead of freezing on the last value."""
        values = self._state_store.get_sensor_values()
        stamps = self._state_store.get_sensor_timestamps()
        now = time.time()
        return {k: v for k, v in values.items()
                if now - stamps.get(k, 0.0) <= _sensor_stale_after(k)}

    @Slot(result="QVariantList")
    def obdGaugeProfiles(self):
        """Gauge profiles for OBD channels (RPM/throttle/etc.) so four_gauges
        can render them as dials. Value pulled by key from sensorValuesByKey()."""
        from sensor_catalog import obd_gauge_profiles
        return obd_gauge_profiles()

    @Slot(str, result="QVariantMap")
    def thresholdFor(self, key: str):
        """Unified threshold lookup for `key` — registry sensor_profiles first,
        falling back to the OBD gauge catalog. Empty dict when unknown."""
        from backend.thresholds import threshold_for
        from backend.sensor_catalog import obd_gauge_profiles
        return threshold_for(key, self._sensorProfiles, obd_gauge_profiles()) or {}

    @Slot()
    def update_data(self):
        try:
            self._overlay_manager.tick()
            sensor_values = self._state_store.get_sensor_values()
            stamps = self._state_store.get_sensor_timestamps()
            now = time.time()
            new_list = list(self._sensorValues)
            avail = [False] * _N_SENSOR_SLOTS
            for key, value in sensor_values.items():
                idx = _KEY_TO_INDEX.get(key)
                if idx is not None and idx < _N_SENSOR_SLOTS:
                    new_list[idx] = value
                    avail[idx] = (now - stamps.get(key, 0.0)) <= _sensor_stale_after(key)
            self._sensorValues = new_list
            self._sensorAvailable = avail
            self.sensorValuesChanged.emit()

            # ── Konsola Zjazd auto-enter (task-11, spec R38) ──────────────────
            # One extra timestamp lookup on the `stamps` snapshot already
            # fetched above this tick (tick-budget ruling) — `fresh_speed`
            # applies the same staleness rule `avail` above already uses per
            # key, so a stuck/frozen OBD reading after a bus hiccup can't
            # masquerade as a real standstill (fix round 1).
            speed = fresh_speed(sensor_values, stamps, now, _sensor_stale_after("obd_vehicle_speed"))
            stint_started = bool(self._stint_started_provider()) if self._stint_started_provider else False
            transition = self._stop_detector.update(speed, stint_started, now)
            if transition == "enter":
                self._stop_entered_ts = now
                self.set_view("stop")
                self.inboxChanged.emit()   # stopChecklist's window just moved
            elif transition == "exit":
                self.set_view("overview")

            self.check_warnings()
            # Update current lap time counter
            if self._lapStartTs is not None:
                # monotonic: immune to an NTP/GPS clock step on the RTC-less Pi
                self._currentLapTime = time.monotonic() - self._lapStartTs
            if now - self._verdict_last_ts >= 0.5:
                self._recompute_verdict()
            if self._ack_flash_active and not self._ack_flash.active(now):
                self._ack_flash_active = False
                self.takeoverAckFlashChanged.emit()
        except Exception as e:
            print("Error updating sensors:", e)

    def _takeover_summary(self):
        p = self._inbox.pending()
        if p is None:
            return None
        return {
            "text": p["text"],
            "state": "acked" if p["acked"] else "pending",
            "acked_ago_secs": (time.time() - p["ackedTs"]) if p["ackedTs"] else None,
        }

    def _recompute_verdict(self):
        """One-sentence verdict for the top strip, recomputed at most every
        500 ms from update_data(). Only emits + republishes display_state when
        the verdict actually changes."""
        from backend.verdict import compute_verdict
        from backend.thresholds import threshold_for
        from backend.sensor_catalog import obd_gauge_profiles
        values = self._state_store.get_sensor_values(); stamps = self._state_store.get_sensor_timestamps(); now = time.time()
        obd = obd_gauge_profiles(); channels = []
        for key in set(self._sensorProfiles) | {p["key"] for p in obd}:
            thr = threshold_for(key, self._sensorProfiles, obd)
            if not thr or (thr["warning"] is None and thr["alarm"] is None
                           and thr["warningHi"] is None and thr["alarmHi"] is None):
                continue
            fresh = key in values and now - stamps.get(key, 0.0) <= _sensor_stale_after(key)
            channels.append({"key": key, "label": thr["label"], "unit": thr["unit"], "value": values.get(key), "fresh": fresh, "threshold": thr, "stats": None})
        # C1: don't fetch stats() for every channel — it's a bounded-but-still-
        # not-free ring scan. Determine the verdict from value+threshold alone
        # first (compute_verdict already handles stats=None), then fetch stats
        # only for the single worst "watch" channel that _watch_text needs it
        # for (none at all for alarm/calm).
        v = compute_verdict(channels, self._takeover_summary())
        if v["level"] == "watch" and v["key"] is not None:
            st = self._chart_service.stats(v["key"], 1200)
            if st is not None:
                for c in channels:
                    if c["key"] == v["key"]:
                        c["stats"] = st
                        break
                v = compute_verdict(channels, self._takeover_summary())
        self._verdict_last_ts = now
        if v != self._verdict:
            self._verdict = v; self.verdictChanged.emit(); self._schedule_display_publish()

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

    @Slot(str, float, result="QVariantMap")
    def channelStats(self, key: str, window_secs: float):
        return self._chart_service.stats(key, window_secs) or {}

    @Slot(str, result=float)
    def etaMinutes(self, key: str):
        """Minutes until `key` crosses its warning threshold at the current
        20-min trend, or -1.0 when unknown/not trending toward it. Thin
        QML-facing wrapper: current value + channelStats(key, 1200) +
        thresholdFor(key) fed into backend.projection.eta_for_channel (see
        task-4-report.md, Task 4 of plan 2)."""
        from backend.projection import eta_for_channel
        from backend.thresholds import threshold_for
        from backend.sensor_catalog import obd_gauge_profiles
        value = self._state_store.get_sensor_values().get(key)
        stats = self._chart_service.stats(key, 1200)
        thr = threshold_for(key, self._sensorProfiles, obd_gauge_profiles())
        return eta_for_channel(value, stats, thr)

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
    def input_action(self, action: str):
        """One action from a driver input (services/input_source.py). Layout
        actions switch the active driver profile's config — only on the plain
        dash, so a press can't swap the layout out from under an open menu;
        everything else is a normal dash button."""
        if action.startswith("config:"):
            if self._dashboardLevel != LEVEL_NORMAL:
                return
            if self._controls is not None:
                self._controls.apply("layout", action, source="local")
            else:
                self.apply_layout_action(action, "local")
            return
        self.handle_button(action)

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

    def _on_save_layout(self, topic, data):
        """Bus callback (MQTT thread) for the pit wall's save-layout command:
        persist the current on-screen layout into the active profile's active
        config. Marshalled to the GUI thread (reads live QML slot state)."""
        QMetaObject.invokeMethod(self, "saveCurrentConfig", Qt.QueuedConnection)

    def _on_inbox_clear(self, topic, data):
        """Bus callback (MQTT thread) for the pit wall's race-clear command:
        wipe the driver message inbox. Marshalled to the GUI thread."""
        QMetaObject.invokeMethod(self, "clear_inbox", Qt.QueuedConnection)

    # ---------- KONSOLA VIEW / NIGHT MODE ----------
    @Property(str, notify=viewChanged)
    def currentView(self):
        return self._currentView

    @Slot(str)
    def set_view(self, view: str) -> None:
        view = str(view or "").strip().lower()
        if view not in VIEWS or view == self._currentView:
            return
        self._currentView = view
        self.viewChanged.emit()
        self._schedule_display_publish()

    def _on_set_view(self, topic, data):
        """Bus callback (MQTT thread) for the pit wall's view command (see
        backend/commands.py: route_extra_command("view", ...)). Marshalled to
        the GUI thread. data: {view: str}."""
        view = data.get("view") if isinstance(data, dict) else data
        if not view:
            return
        QMetaObject.invokeMethod(self, "set_view", Qt.QueuedConnection, Q_ARG(str, str(view)))

    # ---------- KONSOLA ZJAZD (pit-stop clock + checklist, task-11) ----------
    @Property(float, notify=viewChanged)
    def pitStopSecs(self):
        """Seconds since standstill — 0 outside the Zjazd view. Ticks live
        while in "stop": the reader always sees a fresh `time.time()`, and
        `_refresh_diag`'s existing 2 s timer re-emits `viewChanged` while
        `currentView == "stop"` so QML's binding actually re-evaluates
        without a dedicated timer of its own (see that method)."""
        if self._currentView == "stop" and self._stop_detector.stopped_since is not None:
            return max(0.0, time.time() - self._stop_detector.stopped_since)
        return 0.0

    @Property("QVariantList", notify=inboxChanged)
    def stopChecklist(self):
        """Inbox entries ("boks zamówił") from the 10 minutes before this
        stop began — pit/info messages only (an outgoing driver message has
        kind "message" and is excluded naturally)."""
        if self._stop_entered_ts is None:
            return []
        cutoff = self._stop_entered_ts - 600.0
        return [
            {"id": e["id"], "text": e["text"], "done": e["done"]}
            for e in self._inbox.items()
            if e.get("kind") in ("pit", "info") and e.get("ts", 0.0) >= cutoff
        ]

    @Property(bool, notify=nightChanged)
    def nightMode(self):
        return self._nightMode

    @Slot(bool)
    def set_night(self, night: bool) -> None:
        night = bool(night)
        if night == self._nightMode:
            return
        self._nightMode = night
        save_ui_settings({"night": night})
        self.nightChanged.emit()
        self._schedule_display_publish()

    def _on_night(self, topic, data):
        """Bus callback (MQTT thread) for the pit wall's night command (see
        backend/commands.py: route_extra_command("night", ...)). Marshalled to
        the GUI thread. data: {night: bool}."""
        night = data.get("night") if isinstance(data, dict) else data
        QMetaObject.invokeMethod(self, "set_night", Qt.QueuedConnection, Q_ARG(bool, bool(night)))

    def _on_set_layout(self, topic, data):
        """Bus callback for the "layout" control: {index: n} or {step: ±1},
        plus source. AutoConnection: runs at once when the car's own input
        applied it on the GUI thread (so it keeps its place before the next
        key), queued when it came from the MQTT thread."""
        if not isinstance(data, dict):
            return
        if data.get("step") in (1, -1) and not isinstance(data.get("step"), bool):
            action = "config:%+d" % data["step"]
        elif isinstance(data.get("index"), int) and not isinstance(data.get("index"), bool):
            action = "config:%d" % data["index"]
        else:
            return
        origin = "remote" if data.get("source") == "pitwall" else "local"
        QMetaObject.invokeMethod(self, "apply_layout_action", Qt.AutoConnection,
                                 Q_ARG(str, action), Q_ARG(str, origin))

    @Slot(str, str)
    def apply_layout_action(self, action: str, origin: str = "local"):
        """Switch the active driver profile's config, then report the layout
        that is actually shown. Only on the plain dash: swapping the layout
        under an open menu or overlay would leave that menu pointing at
        modules that are no longer there."""
        from services.keyboard_input import config_index
        if self._dashboardLevel != LEVEL_NORMAL:
            print(f"[controls] layout change {action} ignored — a menu is open")
            return
        configs = self.driverConfigs
        idx = config_index(action, self.activeConfigIndex, len(configs))
        if idx is None:
            print(f"[controls] layout change {action} ignored — no such layout")
            return
        if idx != self.activeConfigIndex:
            self.loadConfig(idx)
        if self._controls is not None:
            name = configs[idx].get("name", "") if idx < len(configs) else ""
            self._controls.report("layout", {"index": self.activeConfigIndex, "name": name},
                                  "remote" if origin == "remote" else "local")

    def _guard_layout(self, payload, source):
        """Refuse a layout change the screen can't take right now (runs on the
        caller's thread — reads only)."""
        if self._dashboardLevel != LEVEL_NORMAL:
            return "busy"
        count = len(self._driver_manager.get_configs())
        if count == 0 or ("index" in payload and payload["index"] >= count):
            return "invalid"
        return None

    def _guard_profile(self, payload, source):
        return None if payload.get("profile") in self._driver_manager.get_profiles() else "invalid"

    def set_controls(self, controls) -> None:
        """Injected from main(): the shared ControlCenter (backend/controls.py)."""
        self._controls = controls
        controls.register_guard("layout", self._guard_layout)
        controls.register_guard("driver_profile", self._guard_profile)

    # ---------- KONSOLA DIAGNOSTICS ----------
    def set_mqtt_service(self, svc) -> None:
        """Injected from main() once the MQTT service is constructed (it may
        be None when MQTT_ENABLED=False) so diagRows can report the pit-wall
        outbox backlog without Dashboard owning the service itself."""
        self._mqtt = svc

    @Property("QVariantList", notify=diagChanged)
    def diagRows(self):
        return self._diagRows

    def _refresh_diag(self) -> None:
        rows = diag_rows(
            values=self._state_store.get_sensor_values(),
            stamps=self._state_store.get_sensor_timestamps(),
            now=time.time(),
            catalog=SENSOR_CATALOG,
            gps_enabled=bool(config.GPS_ENABLED),
            network_name=self._networkName,
            signal_strength=self._signalStrength,
            server_connected=self._serverConnected,
            outbox_depth=self._mqtt.outbox_depth() if self._mqtt else 0,
        )
        if rows != self._diagRows:
            self._diagRows = rows
            self.diagChanged.emit()
        # Piggyback the Zjazd pit-stop clock's live tick on this existing 2 s
        # timer rather than adding a dedicated one (task-11 tick-budget
        # ruling): `pitStopSecs` reads `time.time()` fresh on every access but
        # its declared NOTIFY is `viewChanged` (see that property), so nothing
        # re-reads it in between unless something re-emits that signal.
        if self._currentView == "stop":
            self.viewChanged.emit()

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
        loader_names = ["loaderLeft", "loaderMiddle", "loaderRight"]

        for i, slot_cfg in enumerate(self._slotConfigs):
            if i >= 3:
                break
            module_id = slot_cfg.get("module", 1)
            try:
                # legacyFile, not file: these loaders are DashContent.qml's
                # (car/, legacy UI still live in production) — `file` now
                # points at the new car/console/modules/*.qml the Console
                # shell's own SlotHost resolves (Task 8 registry switch).
                module_file = module_by_id(module_id)["legacyFile"]
            except KeyError:
                module_id = 1
                module_file = module_by_id(1)["legacyFile"]
            self._sectionSensorSelection[i] = module_id
            # Update the named loader in every root window
            for root_obj in self._appEngine.rootObjects():
                loader = root_obj.findChild(QObject, loader_names[i])
                if loader:
                    loader.setProperty("source", module_file)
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
        loader_names = ["loaderLeft", "loaderMiddle", "loaderRight"]
        slots = []
        for ln in loader_names:
            loader = rootWin.findChild(QObject, ln)
            if not loader:
                slots.append({"module": 1, "config": {}})
                continue
            # QUrl.toString() gives the URL string; str() gives the Python repr
            src_prop = loader.property("source")
            source = src_prop.toString() if hasattr(src_prop, "toString") else str(src_prop)
            source_file = source.split("/")[-1] if "/" in source else source
            module_id = module_id_for_file(source_file) or 1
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
                style = item.property("style")
                if isinstance(style, int) and style >= 1:
                    config_dict["style"] = style
                # Nadzór's selectable trace window (task-4-brief.md), seconds.
                window = item.property("windowSecs")
                if isinstance(window, int) and window > 0:
                    config_dict["window"] = window
            slots.append({"module": module_id, "config": config_dict})
        return slots

    def _build_display_state(self) -> dict:
        """Full snapshot of what the driver dash is currently showing, so the
        server can reconstruct the layout exactly: active driver, active config,
        navigation level, and each slot's module + sensor selection. Assembly
        logic lives in backend/display_state.py (unit tested without Qt)."""
        slots = self._capture_current_slots()
        configs = self._driver_manager.get_configs()
        cfg_idx = self._driver_manager.get_active_config_idx()
        cfg_name = configs[cfg_idx]["name"] if 0 <= cfg_idx < len(configs) else ""
        takeover_state = self.takeoverState
        takeover = None if takeover_state.get("state") == "none" else takeover_state
        return build_display_state(
            driver=self.activeProfileName,
            config_index=cfg_idx,
            config_name=cfg_name,
            level=self._dashboardLevel,
            selected_section=self._selectedSection,
            seq=self._display_seq,   # monotonic; lets the pit wall tell "changed" from "same"
            ts=time.time(),
            gauge_menu=self._gaugeMenuActive,     # per-slot module-menu open flags
            ui=self._current_ui_state(),          # overlay / module-menu cursors (what the driver sees)
            slots=slots,
            available_profiles=self._driver_manager.get_profiles(),       # valid profile names the server may switch to
            available_configs=[c.get("name", "") for c in configs],       # active driver's layout config names
            view=self._currentView,
            verdict=self._verdict,
            takeover=takeover,
            night=self._nightMode,
            module_registry=registry_for_qml(),
            cycle_order=CYCLE_ORDER,
        )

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

    @Slot(int, int, bool)
    def set_gauge_menu_level(self, level: int, first_level: int, has_positions: bool) -> None:
        """The open module's menu telling Python which of the three levels
        it is now showing, plus its own shape (`first_level` — level 1 is
        skipped for a single-style module; `has_positions` — False for
        Opony/Wyścig, which have no channels). Called on every level change
        and on every fresh open, from the module's own render step, so
        handle_button's LEVEL_GAUGE_MENU branch can decide whether a press
        ends the flow (gauge_menu_should_close) without duplicating the
        module's list-building in Python."""
        self._gaugeMenuLevel = int(level)
        self._gauge_menu_first_level = int(first_level)
        self._gauge_menu_has_positions = bool(has_positions)
        # Nothing here is exposed to QML any more: the level, the first
        # level and the position count exist purely so
        # gauge_menu_should_close() below can judge a press, and the one
        # thing the rail needs — the hint line — comes from the card itself
        # via report_menu(). Which is why there is no change signal to
        # emit, and no "did anything change?" guard to get wrong (the old
        # one compared against fields handle_button's own open-the-menu
        # branch had already overwritten without emitting).

    @Slot(int, str, int, int, bool, result=str)
    def menu_action(self, level: int, button: str, style_count: int,
                    position_count: int, cursor_cycles: bool) -> str:
        """What one button press means inside the module menu — the pure
        state machine in backend.commands.menu_action(), exposed to QML so
        the seven modules share one copy of the rules and every transition
        stays unit testable without Qt (tests/test_navigation.py). The
        module passes its own counts and executes the returned action; it
        never decides a transition itself."""
        return menu_action_rule(int(level), button, int(style_count),
                                int(position_count), bool(cursor_cycles))

    @Slot(int, str, str, "QVariantList", int, int, int, int, str)
    def report_menu(self, section_index: int, mode: str, title: str, items,
                    index: int, style: int, style_count: int, cell: int,
                    hint: str) -> None:
        """`report_ui("slot" + i, …)` for a module menu, with the payload
        itself assembled by backend.commands.menu_payload() — the contract
        the pit-wall mirror renders (mode ∈ style|positions|pick) lives in
        Python, covered by pytest, rather than only inside QML/JS. QML still
        supplies `items` ({name, value}), since only QML can resolve a
        channel's live value/label."""
        if hint != self._gauge_menu_hint:
            self._gauge_menu_hint = hint
            self.gaugeMenuHintChanged.emit()
        self.report_ui("slot%d" % int(section_index),
                       menu_payload(mode, title, items, int(index), int(style),
                                    int(style_count), int(cell), hint))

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
            style = cfg.get("style")
            window = cfg.get("window")
            if not sensor_key and not sensors and not style and not window:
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
                if style:
                    # Old modules have no "style" property; setProperty then
                    # returns False, which we simply ignore.
                    item.setProperty("style", int(style))
                if window:
                    item.setProperty("windowSecs", int(window))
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

        # Fix round 1 (Task 9 review): the OverlayManager flag/message entry
        # auto-expires after 30 s (hasFlagOverlay -> False) but the Inbox
        # entry backing takeoverState doesn't expire on its own — so a
        # still-pending pit/info takeover must stay dismissable by OK/Cancel
        # even after the overlay's gone, or it becomes stuck on screen.
        # Fix round 2 (Task 9 re-review): only when the takeover is actually
        # the visible top layer — legacy overlay Loaders now paint above it
        # (fix round 1's z-order fix), and a driver navigating LEVEL_SECTION/
        # LEVEL_GAUGE_MENU has a real, visible thing under their cursor too.
        # Pure decision in backend.commands.takeover_ok_consumes (unit
        # tested without Qt, tests/test_navigation.py).
        takeover_state = self.takeoverState
        if button in ("OK", "Cancel") and takeover_ok_consumes(
            self._dashboardLevel, self.hasFlagOverlay,
            takeover_state.get("state") == "pending", _TAKEOVER_BLOCKING_LEVELS,
        ):
            self._ack_expired_takeover(takeover_state["id"])
            return

        # Not consumed by an overlay ACK → let the QML modules see it too.
        # Snapshot the level BEFORE the emit: QML overlays handle the press
        # synchronously and may already have changed the level (e.g. Cancel in
        # the driver-profile menu → back to Settings). Dispatching on the
        # post-emit level would then handle the same press a second time at the
        # new level (Cancel → Settings → closed to live dash).
        level = self._dashboardLevel
        # Same reason, one layer down: the module handles the press inside
        # this emit and will have already moved its menu to the *next*
        # level by the time we get back here, so the close decision below
        # has to be made against the level that was on screen when the
        # button was actually pressed (see set_gauge_menu_level()).
        menu_level = self._gaugeMenuLevel
        menu_first = self._gauge_menu_first_level
        menu_has_positions = self._gauge_menu_has_positions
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
            if button in ("Left", "Right"):
                self.set_view(next_view(self._currentView, button))
                return
            # Zjazd (task-11, spec R38): Cancel manually ends the stop —
            # OK is handled entirely in StopView.qml (inbox_mark_done on the
            # cursor row) via buttonPressed, same as every other module.
            if button == "Cancel" and self._currentView == "stop":
                self.set_view("overview")
                return
            if button == "OK" and self._currentView == "overview":
                self.selectedSection = 1
                self.dashboardLevel = LEVEL_SECTION
            return

        elif level == LEVEL_SECTION:
            if button == "Left":
                self.selectedSection = (self._selectedSection - 1) % _N_SECTIONS
            elif button == "Right":
                self.selectedSection = (self._selectedSection + 1) % _N_SECTIONS
            elif button == "Up":
                cur = self._sectionSensorSelection[self._selectedSection]
                i = CYCLE_ORDER.index(cur) if cur in CYCLE_ORDER else 0
                self._sectionSensorSelection[self._selectedSection] = (
                    CYCLE_ORDER[(i - 1) % _N_MODULES]
                )
                self.selectionChanged.emit()
                self._schedule_display_publish()
            elif button == "Down":
                cur = self._sectionSensorSelection[self._selectedSection]
                i = CYCLE_ORDER.index(cur) if cur in CYCLE_ORDER else 0
                self._sectionSensorSelection[self._selectedSection] = (
                    CYCLE_ORDER[(i + 1) % _N_MODULES]
                )
                self.selectionChanged.emit()
                self._schedule_display_publish()
            elif button == "OK":
                # A module with a single style and no positions has nothing
                # to configure: opening a card over it would cost the driver
                # the live reading for a screen that only says so (ruling
                # 2026-09-12). The rail already tells them why nothing
                # happens — see selectedModuleHasMenu.
                if not self.selectedModuleHasMenu:
                    return
                # Fresh open: reset to the safe fallback shape before the
                # module reports its own (it does so synchronously, from
                # the menuActive binding this emit triggers). Without the
                # reset a module that never reports would inherit the last
                # module's level/shape.
                self._gaugeMenuLevel = MENU_LEVEL_POSITION
                self._gauge_menu_first_level = MENU_LEVEL_POSITION
                self._gauge_menu_has_positions = False
                self._gauge_menu_hint = ""
                self._gaugeMenuActive[self._selectedSection] = True
                self.gaugeMenuActiveChanged.emit()
                self.dashboardLevel = LEVEL_GAUGE_MENU
            elif button == "Cancel":
                self.saveCurrentConfig()
                self.selectedSection = -1
                self.dashboardLevel = LEVEL_NORMAL

        elif level == LEVEL_GAUGE_MENU:
            # Every navigation step inside the three-level module menu
            # (style → pozycja → kanał) is handled by the module itself,
            # which asks menu_action() what the press means. Python owns
            # exactly one decision — whether this press ends the whole flow
            # — and makes it from the level that was on screen when the
            # button went down (snapshotted above, before the emit): Cancel
            # on the first shown level, or OK on a module with nothing
            # deeper than that level (Opony/Wyścig have no channels).
            if gauge_menu_should_close(button, menu_level, menu_first, menu_has_positions):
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
        """Set source + visible on a named overlay loader in every root window."""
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
        self._inbox.add_outgoing(message)
        self.inboxChanged.emit()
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
        # Official race start (pit wall's race_set for a NEW race — see
        # AdminBackend.setRaceRemaining): clear the dash lap display so laps
        # count from 1. Resends of the same race after a reconnect don't fire this.
        print("[Dashboard] race started → lap display reset", flush=True)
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
    Race/stint/pit timers, flags, position and lap tracking for the driver dash
    (race_info.qml) — driven by pit-wall commands over MQTT. Exposed to QML as
    the `admin` context property (historical name; the admin window is gone).

    A 100 ms QTimer drives adminStateChanged so timer displays refresh smoothly
    without the main Dashboard 42 ms tick.
    """
    adminStateChanged = Signal()

    def __init__(self, race_timer: RaceTimer, stint_timer: StintTimer, bus: TelemetryBus,
                 fuel_provider=None, lap_times_provider=None):
        super().__init__()
        self._race_timer  = race_timer
        self._stint_timer = stint_timer
        self._bus         = bus
        # Callbacks reading Dashboard state (fuelMain %, gpsLapTimes) — used by
        # fuelLapsLeft / lapsToFlag. Injected rather than a Dashboard reference
        # so AdminBackend stays independent of Dashboard's full interface.
        self._fuel_provider = fuel_provider
        self._lap_times_provider = lap_times_provider

        # Race position from the server (delivered as an MQTT command, same inbound
        # path as flags). Marshalled onto the GUI thread before touching QML state.
        bus.subscribe("event/race_position", self._on_race_position)

        # Car-settings commands (tire_targets / fuel_per_lap / pit_target) —
        # see backend/commands.py. Marshalled onto the GUI thread before
        # touching _race_cfg / emitting adminStateChanged.
        bus.subscribe("event/tire_targets", self._on_tire_targets)
        bus.subscribe("event/fuel_per_lap", self._on_fuel_per_lap)
        bus.subscribe("event/pit_target",   self._on_pit_target)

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
        self.adminStateChanged.emit()
        if new_race:
            self._bus.publish("event/race_started", {"source": "pitwall", "remaining_secs": secs})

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
            # AdminBackend has no reference to Dashboard, so hand the driver
            # inbox clear off over the bus instead (Dashboard subscribes to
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

    # ── Car settings (tire targets / fuel per lap / pit target) ────────────────
    # Pushed by the pit wall via MQTT (see backend/commands.py: tire_targets,
    # fuel_per_lap, pit_target) and persisted in race_config.json alongside the
    # other server-set values, same pattern as target/best lap above.
    _TIRE_CORNERS = ("fl", "fr", "rl", "rr")
    _DEFAULT_TIRE_TARGET = 2.1
    _DEFAULT_PIT_TARGET_SECS = 80.0

    @Property("QVariantMap", notify=adminStateChanged)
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
        self.adminStateChanged.emit()

    def _on_tire_targets(self, topic, data):
        """Bus callback (MQTT thread) for a pit-wall tire_targets command.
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

    @Property(float, notify=adminStateChanged)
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
        self.adminStateChanged.emit()

    def _on_fuel_per_lap(self, topic, data):
        """Bus callback (MQTT thread) for a pit-wall fuel_per_lap command.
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

    @Property(float, notify=adminStateChanged)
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
        self.adminStateChanged.emit()

    def _on_pit_target(self, topic, data):
        """Bus callback (MQTT thread) for a pit-wall pit_target command.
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
        callback, newest-first — see Dashboard.gpsLapTimes), falling back to
        targetLapTime, or 0 if neither is known."""
        laps = self._lap_times_provider() if self._lap_times_provider else None
        secs = []
        for entry in list(laps or [])[:5]:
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

    @Property(float, notify=adminStateChanged)
    def avgLapSecs(self):
        return self._avg_lap_secs()

    @Property(float, notify=adminStateChanged)
    def lapsToFlag(self):
        avg = self._avg_lap_secs()
        if avg > 0:
            return self.raceRemaining / avg
        return 0.0

    @Property(float, notify=adminStateChanged)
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

    # ── Stint elapsed (StintTimer-based; race_info.qml) ───────────────────────

    @Property(float, notify=adminStateChanged)
    def stintElapsed(self):
        return self._stint_timer.elapsed()

    # ── Lap number shown by race_info.qml ────────────────────────────────────

    @Property(int, notify=adminStateChanged)
    def lapNumber(self):
        return len(self._lap_times) + 1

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
    from backend.fonts import register_fonts
    print("[fonts]", register_fonts(os.path.dirname(os.path.abspath(__file__))))

    # ── Service layer ─────────────────────────────────────────────────────────
    bus = TelemetryBus()
    state_store = StateStore(bus)

    sensor_profiles = load_sensor_profiles()
    overlay_manager = OverlayManager(bus, sensor_profiles)

    # Every setting/action the car accepts, from its own inputs or the pit wall
    # (backend/controls.py). Who may change what: controls_policy.json.
    from backend.controls import build_control_center
    controls = build_control_center(bus, overlay_manager.push_flag, os.path.join(
        os.path.dirname(os.path.abspath(__file__)), getattr(config, "CONTROLS_POLICY_PATH", "controls_policy.json")))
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

    # RaceBox Mini over BLE: the car's actual GPS source (25 Hz), publishing the
    # same gps_* topics as gps_service above. Both can be enabled at once (e.g.
    # while validating the RaceBox against the modem's fix) — warn since they'd
    # then race to publish the same topics, but don't block either.
    racebox_service = None
    if getattr(config, "RACEBOX_ENABLED", True):
        if gps_service is not None:
            print("[racebox] WARNING: RACEBOX_ENABLED and GPS_ENABLED are both on "
                  "— two GPS sources publishing the same gps_* topics")
        racebox_service = RaceBoxService(
            bus,
            address=getattr(config, "RACEBOX_ADDRESS", None) or None,
            name_prefix=getattr(config, "RACEBOX_NAME_PREFIX", "RaceBox"),
            log_every=getattr(config, "RACEBOX_LOG_EVERY", 5.0),
        )
    else:
        print("[racebox] disabled (config.RACEBOX_ENABLED=0) — skipping RaceBoxService")

    lap_timing_svc = LapTimingService(
        bus, track_profile_svc,
        config.GPS_MIN_LAP_TIME,
        config.GPS_CROSSING_COOLDOWN,
        config.GPS_QUALITY_THRESHOLD,
        hdop_threshold,
    )
    if gps_service is not None:
        gps_service.start()
    if racebox_service is not None:
        racebox_service.start()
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
            controls=controls,
        )
        mqtt_service.start()

    # ── Acquisition (real hardware only) ───────────────────────────────────────
    can_service = CANService(bus, config.CAN_INTERFACE, config.CAN_BITRATE)
    can_service.start()
    tpms_service = TPMSService(bus, config.RTL433_ARGS, config.TPMS_ID_MAP)
    tpms_service.start()

    # OBD always runs on the real adapter (never simulated), even under --sim.
    # It reports its true status on the bus (connected / disconnected / unavailable).
    # CAR_PROFILE picks the car; for the MX-5, OBD_MODE selects how we read the
    # vLinker: passive CAN monitor (rich, default) or classic PID polling.
    if getattr(config, "CAR_PROFILE", "mx5_nc") == "corolla_hev":
        from services.toyota_poll_service import ToyotaPollService
        obd_service = ToyotaPollService(bus, config.OBD_PORT)
    elif getattr(config, "OBD_MODE", "monitor") == "monitor":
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

    # Full-rate drive record (SQLite): every sensor value + raw car reply.
    drive_store = None
    if getattr(config, "DRIVE_STORE_ENABLED", True):
        from services.drive_store import DriveStore
        from sensor_catalog import CATALOG
        drive_store = DriveStore(
            bus,
            os.path.join(os.path.dirname(os.path.abspath(__file__)), config.DRIVE_DB_PATH),
            car=getattr(config, "CAR_PROFILE", "unknown"), channels=CATALOG)
        drive_store.start()

    # Synthetic "Symulowany" temperature channel — exercises the dash, the
    # uplink and the pit-wall mirror without hardware attached.
    sim_sensor = None
    if getattr(config, "SIM_SENSOR_ENABLED", True):
        from services.sim_sensor_service import SimSensorService
        sim_sensor = SimSensorService(bus)
        sim_sensor.start()

    # ── QML engine ────────────────────────────────────────────────────────────
    engine = QQmlApplicationEngine()
    dashboard = Dashboard(bus, state_store, overlay_manager, driver_manager, chart_service)
    dashboard.set_controls(controls)
    dashboard.set_mqtt_service(mqtt_service)   # None when MQTT_ENABLED=False; diagRows falls back to 0
    dashboard._appEngine = engine
    dashboard._track_profile_service = track_profile_svc
    dashboard._lap_timing_service    = lap_timing_svc
    dashboard._replay_service        = ReplayService(bus)
    admin_backend = AdminBackend(race_timer, stint_timer, bus,
                                  fuel_provider=lambda: dashboard.fuelMain,
                                  lap_times_provider=lambda: dashboard.gpsLapTimes)
    # Zjazd auto-enter (task-11) needs admin.stintStarted; AdminBackend is
    # necessarily built after Dashboard (same reason Dashboard's own
    # fuel/lap-times providers are injected into AdminBackend above, just the
    # other direction), so wire it in now that both objects exist.
    dashboard._stint_started_provider = lambda: admin_backend.stintStarted
    # Register context properties before loading any QML
    engine.rootContext().setContextProperty("dashboard", dashboard)
    engine.rootContext().setContextProperty("admin", admin_backend)

    # Load the (only) window: the car dashboard.
    dash_qml = os.path.abspath("car/DashWindow.qml")
    engine.load(dash_qml)
    if not engine.rootObjects():
        print("Error: car/DashWindow.qml not loaded.")
        sys.exit(-1)
    dash_win = engine.rootObjects()[0]

    # ── Screen assignment: bind the dashboard to the car panel ────────────────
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

    dash_screen = _find_screen(getattr(config, "DASH_SCREEN_NAME", None))
    # Fallback to the configured index if the panel can't be matched by name
    # (e.g. an unknown display) so the dashboard never ends up with no screen.
    if dash_screen is None and n_screens:
        dash_screen = screens[min(config.DASH_SCREEN_INDEX, n_screens - 1)]

    if dash_screen is not None:
        dash_win.setScreen(dash_screen)
        dash_win.showFullScreen()

    print("[main] screens=%d | dash=%s" % (
        n_screens,
        ("hidden" if dash_screen is None else "→ %s" % dash_screen.name()),
    ), flush=True)

    dashboard._apply_profile()

    # Driver controls (services/input_source.py): each configured input emits
    # actions; they're marshalled to the GUI thread and handled there.
    from services.input_source import make_inputs
    inputs = make_inputs(getattr(config, "INPUTS", ["keyboard"]), lambda a: QMetaObject.invokeMethod(
        dashboard, "input_action", Qt.QueuedConnection, Q_ARG(str, a)))
    for inp in inputs:
        inp.start()

    # Single cleanup path for every service, used on normal quit AND on restartApp
    # (os.execv). Guarded so it runs once even if both fire. Each stop is isolated
    # so one failing service can't leave the rest running.
    _cleaned = {"done": False}

    def _cleanup_services():
        if _cleaned["done"]:
            return
        _cleaned["done"] = True
        for name, svc in (
            ("mqtt", mqtt_service), ("gps", gps_service), ("racebox", racebox_service),
            ("obd", obd_service),
            ("can_obd", can_obd_service), ("can", can_service),
            ("tpms", tpms_service), ("lap_timing", lap_timing_svc),
            ("csv_logger", csv_logger), ("drive_store", drive_store), ("sim_sensor", sim_sensor),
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

    # SIGTERM (the launcher, `kill`, systemd) quits the event loop cleanly, so
    # services stop in order: the drive store flushes and closes its drive, the
    # MQTT link says offline. Python runs the handler at the next Python call,
    # and the dash's own timers call into Python many times a second.
    import signal
    signal.signal(signal.SIGTERM, lambda signum, frame: app.quit())

    ret = app.exec()
    _cleanup_services()
    sys.exit(ret)


if __name__ == "__main__":
    main()
