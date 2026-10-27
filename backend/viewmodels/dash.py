"""The driver dash: navigation, slots and their module menus, driver profiles
and layouts, channel limits, sensor values, fuel, the view and night mode,
the link status and the event/display_state mirror for the pit wall.

Exposed to QML as the `dash` context property. Alarms, flags, the takeover,
the inbox and the verdict are AlertsViewModel's (backend/viewmodels/alerts.py);
what the dash needs of them is handed in as callables, so view models never
import each other.
"""
import os
import time
import subprocess
from typing import Callable

from PySide6.QtCore import (QObject, Property, Signal, Slot,
                            QTimer, QMetaObject, Qt, Q_ARG)

from backend.dash.modules import (MODULES, CYCLE_ORDER, module_by_id, module_position_count,
                                  registry_for_qml)
from backend.dash.verdict import CALM
from backend.controls.commands import (VIEWS, gauge_menu_should_close,
                                       menu_payload, module_menu_available, MENU_LEVEL_POSITION)
# Aliased: the DashViewModel slot below is also called menu_action (QML calls
# it by that name), and the alias keeps the two visibly distinct.
from backend.controls.commands import menu_action as menu_action_rule
from backend.dash.ui_settings import UI_SETTINGS_FILE, load_ui_settings, save_ui_settings
from backend.dash.display_state import build_display_state
from backend.stint.stopdetect import StopDetector, fresh_speed
from backend.channels.stale import sensor_stale_after

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_bus.state_store import StateStore
from backend.dash.overlay_manager import OverlayManager
from backend.dash.driver_manager import DriverManager
from backend.dash.chart_service import ChartDataService
from backend.viewmodels.levels import LEVEL_NORMAL, LEVEL_SECTION, LEVEL_GAUGE_MENU
import logging

log = logging.getLogger(__name__)

# Channel keys by position in the retired index-addressed value array: old
# SixData saves stored indices into it (keyForIndex).
_LEGACY_INDEX_KEYS = ("oil_temp", "coolant_temp", "oil_pressure", "brake_temp_fl", "brake_temp_fr",
                      "brake_temp_rl", "brake_temp_rr", "tire_pressure_fl", "tire_pressure_fr",
                      "tire_pressure_rl", "tire_pressure_rr", "ambient_temp")

# QML modules compare values against warning/alarm directly; "no threshold"
# goes past the end of the scale in the alarm's direction, so it never trips
# and draws no marker.
_NO_LIMIT = 10 ** 9


def _qml_thresholds(entry: dict) -> dict:
    far = -_NO_LIMIT if entry.get("alarmDirection") == "low" else _NO_LIMIT
    return {**entry, **{f: (far if entry.get(f) is None else entry[f]) for f in ("warning", "alarm")}}

# Layout dimensions (avoid hard-coded magic numbers in button navigation).
_N_SECTIONS = 3                 # left / middle / right slots
_N_MODULES  = len(MODULES)      # selectable widgets when cycling a slot



def _normalize_slots(slots) -> list:
    """Three {"module": id, "config": {...}} entries whatever the profile
    holds: an unknown module id or a malformed entry becomes module 1 with
    no configuration."""
    out = []
    for i in range(_N_SECTIONS):
        entry = slots[i] if isinstance(slots, (list, tuple)) and i < len(slots) and isinstance(slots[i], dict) else {}
        try:
            module_id = module_by_id(entry.get("module", 1))["id"]
        except (KeyError, TypeError, ValueError):
            module_id = 1
        cfg = entry.get("config")
        out.append({"module": module_id, "config": dict(cfg) if isinstance(cfg, dict) else {}})
    return out


class DashViewModel(QObject):
    """
    Navigation levels (see LEVEL_* constants):
      NORMAL     => no section selected
      SECTION    => section selected
      GAUGE_MENU => module main menu open
    """
    valuesChanged = Signal()
    fuelChanged = Signal()
    sensorProfilesChanged = Signal()
    gaugeChannelsChanged = Signal()
    _limitRequested = Signal(dict)
    selectionChanged = Signal()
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
    viewChanged = Signal()
    nightChanged = Signal()

    def __init__(
        self,
        bus: TelemetryBus,
        state_store: StateStore,
        overlay_manager: OverlayManager,
        driver_manager: DriverManager,
        chart_service: ChartDataService,
        registry=None,
        *,
        consume_button=lambda b: False,
        recall_warning_pending=lambda: False,
        recall_warning=lambda: None,
        alerts_snapshot=lambda: {"verdict": {"level": "calm", "text": CALM, "key": None}, "takeover": None},
        stint_started: Callable[[], bool] = lambda: False,
        on_stop_entered=lambda: None,
        ui_settings_path: str = UI_SETTINGS_FILE,
    ):
        super().__init__()
        self._bus = bus
        if registry is None:   # tests that don't care about channels: an empty car
            from backend.cars.profile import CarProfile
            from backend.channels.registry import ChannelRegistry
            registry = ChannelRegistry(CarProfile("none", {}, os.devnull), set())
        # The channels this car has, their scales and limits — menus, alarms,
        # verdict, diagnostics (backend/channels/registry.py).
        self._registry = registry
        self._state_store = state_store
        self._overlay_manager = overlay_manager
        self._driver_manager = driver_manager
        self._chart_service = chart_service
        # Alarms, flags, the takeover, the inbox and the verdict live in
        # AlertsViewModel (backend/viewmodels/alerts.py); main() hands in what
        # the dash needs of them.
        self._consume_button = consume_button
        self._recall_warning_pending = recall_warning_pending
        self._recall_warning = recall_warning
        self._alerts_snapshot = alerts_snapshot
        self._on_stop_entered = on_stop_entered

        self._values: dict = {}          # fresh readings by key, rebuilt every update_data tick
        # Driver-UI mirror: module menus report their cursor + mode here
        # (via report_ui) so the pit wall can draw exactly what the driver sees.
        self._ui_state: dict = {}
        self._display_seq = 0            # bumps on every display_state publish
        self._uiPublishTimer = QTimer()
        self._uiPublishTimer.setSingleShot(True)
        self._uiPublishTimer.setInterval(40)   # coalesce bursts of cursor moves
        self._uiPublishTimer.timeout.connect(self._publish_display_state)

        self._dashboardLevel = 1
        self._selectedSection = -1
        # The three slots: module id and the module's own configuration
        # (channels, style). The one copy; modules report theirs with
        # set_slot_config() and read it back from slotConfigs.
        self._slotConfigs: list = _normalize_slots(driver_manager.get_slot_configs())
        # Slot editing (OK selects a slot, module menus, Menu) — only in the
        # menu's layout editor; in a drive or race the dash only switches
        # layouts (backend/app/dashboard_ports.py, set_editable()).
        self._editable = True
        # Pit-wall button presses go through the app menu like the car's own
        # keys once main() hands it in (set_remote_router()).
        self._remote_router = None

        self._gaugeMenuActive = [False, False, False]
        self._gaugeAdjusting = [False, False, False]
        # Where the open module menu currently is (backend.controls.commands'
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

        # ── Konsola view / night mode (pit-wall-driven, see backend/controls/commands.py) ──
        self._currentView = "overview"
        self._ui_settings_path = ui_settings_path
        self._nightMode = bool(load_ui_settings(ui_settings_path).get("night", False))

        # ── Konsola Zjazd auto-enter (task-11, spec R38) ──────────────────────
        # Whether a stint is running is RaceInfoViewModel's (raceInfo.stintStarted);
        # main() hands it in as a callable, the same way it hands RaceInfoViewModel
        # the dash's fuel.
        self._stint_started = stint_started
        self._stop_detector = StopDetector()

        # ── Chronoracer link state (the serverConnected dot), refreshed every 2 s ──
        self._kafka = None  # injected after construction, see set_kafka_service()
        self.linkTimer = QTimer()
        self.linkTimer.timeout.connect(self._refresh_link)
        self.linkTimer.start(2000)
        self._refresh_link()

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_data)
        self.timer.start(42)

        # Poll the connected Wi-Fi network name + signal strength every 5 s
        self.networkTimer = QTimer()
        self.networkTimer.timeout.connect(self.update_network_status)
        self.networkTimer.start(5000)
        self.update_network_status()


        self._limitRequested.connect(self._apply_limit)
        self._registry.on_change(self._on_limits_changed)


        # ── Fuel state ────────────────────────────────────────────────────────
        self._fuelMain = 0.0
        self._fuelAux  = 0.0

        # ── Fuel bus subscriptions ────────────────────────────────────────────
        bus.subscribe("sensor/fuel_level", self._on_fuel_main)
        bus.subscribe("sensor/fuel_aux",   self._on_fuel_aux)

        # Server-driven profile switch (delivered as a pit-wall command, same inbound
        # path as flags/position). Marshalled onto the GUI thread.
        bus.subscribe("event/set_profile",        self._on_set_profile)
        # Server-driven remote control: a pit-wall button press injected as an
        # pit-wall command. Marshalled onto the GUI thread → handle_button (same as a
        # physical Zigbee/keyboard press).
        bus.subscribe("event/remote_button",      self._on_remote_button)
        bus.subscribe("event/save_layout",        self._on_save_layout)
        # Pit-wall Konsola commands (see backend/controls/commands.py: view, night).
        bus.subscribe("event/set_view",           self._on_set_view)
        bus.subscribe("event/night",              self._on_night)
        # Layout (active driver-profile config) — from the car's own inputs or
        # the pit wall, both via backend/controls/controls.py ("layout").
        bus.subscribe("event/set_layout",         self._on_set_layout)
        # A channel's thresholds ("limit" control: settings screen or pit wall).
        bus.subscribe("event/set_limit",          self._on_set_limit)
        self._controls = None   # ControlCenter, injected from main()

    # ---------- PROPERTIES ----------
    @Property("QVariantMap", notify=valuesChanged)
    def values(self):
        """Live value for every bus key that is still fresh (backend/channels/
        stale.py) — a key that stopped updating (adapter unplugged) drops out,
        so modules show "—" instead of freezing on the last value. Rebuilt
        every update_data tick; modules bind to it, they never poll."""
        return self._values

    @Property("QVariantList", notify=selectionChanged)
    def sectionModuleIds(self):
        return [s["module"] for s in self._slotConfigs]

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
        shows it (the archived console's ModuleMenu `hintText`) and passed
        through report_menu. The console's rail rendered this verbatim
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
            mod = module_by_id(self._slotConfigs[self._selectedSection]["module"])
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

    @Property(int, notify=levelChanged)
    def dashboardLevel(self):
        return self._dashboardLevel

    @dashboardLevel.setter
    def dashboardLevel(self, val):
        if val != self._dashboardLevel:
            self._dashboardLevel = val
            self.levelChanged.emit()
            self._publish_display_state()

    # ---------- SENSOR PROFILES ----------
    def _on_limits_changed(self) -> None:
        self._overlay_manager.update_profiles(self._registry.thresholds())
        self.gaugeChannelsChanged.emit()
        # Push fresh sensor definitions (with new thresholds) to the server
        # immediately, instead of waiting for the next pit-wall reconnect.
        self._bus.publish("event/sensor_defs_changed", {})

    @Slot("QVariantList", result="QVariantList")
    def gaugeChannelsWith(self, saved_keys):
        """The channel list every gauge module offers (this car's channels,
        menu-group order, car limits), plus an available:false entry for each
        saved key the car can't give — shown "brak w tym aucie"."""
        chans = self._registry.entries()
        have = {c["key"] for c in chans}
        for k in saved_keys or []:
            if isinstance(k, str) and k and k not in have:
                # Undescribed (e.g. a retired channel) still gets a row, so the
                # slot says "brak w tym aucie" instead of falling back to RPM.
                chans.append(self._registry.entry(k) or {
                    "key": k, "name": k, "label": k, "unit": "", "min": 0, "max": 100,
                    "warning": None, "alarm": None, "warningHi": None, "alarmHi": None,
                    "alarmDirection": "high", "group": "", "byKey": True, "sensorIndex": -1,
                    "available": False})
                have.add(k)
        return [_qml_thresholds(c) for c in chans]

    @Slot(int, result=str)
    def keyForIndex(self, index: int) -> str:
        """Channel key at an index of the retired value array — for old saves
        that stored sensors as indices. "" when unknown."""
        return _LEGACY_INDEX_KEYS[index] if 0 <= index < len(_LEGACY_INDEX_KEYS) else ""

    @Slot(str, float, float)
    def applyLimit(self, key: str, warning: float, alarm: float):
        """Settings screen: a channel's new thresholds, through the "limit"
        control like the pit wall's (policy, guard, applied report)."""
        if self._controls is not None:
            self._controls.apply("limit", {"key": key, "warning": warning, "alarm": alarm}, source="local")

    def _on_set_limit(self, topic, data):
        if isinstance(data, dict):
            self._limitRequested.emit(dict(data))   # → GUI thread (AutoConnection)

    @Slot(dict)
    def _apply_limit(self, data):
        try:
            self._registry.set_limit(data["key"], {f: data[f] for f in ("warning", "alarm") if f in data})
        except OSError as e:
            log.warning(f"[channels] limit for {data.get('key')} not saved: {e}")

    @Slot(result="QVariantList")
    def limitChannels(self):
        """Settings screen: this car's channels with their real limits (null =
        none) — not the gauge list, whose missing limits are a ±1e9 stand-in."""
        return self._registry.entries()

    # ---------- SENSOR DATA ----------
    @Slot(str, result="QVariantMap")
    def thresholdFor(self, key: str):
        """Scale and limits of `key` for this car. Empty dict when unknown."""
        return self._registry.threshold(key) or {}

    @Slot()
    def update_data(self):
        try:
            sensor_values = self._state_store.get_sensor_values()
            stamps = self._state_store.get_sensor_timestamps()
            now = time.monotonic()
            self._values = {k: v for k, v in sensor_values.items()
                            if now - stamps.get(k, 0.0) <= sensor_stale_after(k)}
            self.valuesChanged.emit()

            # ── Konsola Zjazd auto-enter (task-11, spec R38) ──────────────────
            # One extra timestamp lookup on the `stamps` snapshot already
            # fetched above this tick (tick-budget ruling) — `fresh_speed`
            # applies the same staleness rule `avail` above already uses per
            # key, so a stuck/frozen OBD reading after a bus hiccup can't
            # masquerade as a real standstill (fix round 1).
            speed = fresh_speed(sensor_values, stamps, now, sensor_stale_after("speed"))
            stint_started = bool(self._stint_started())
            transition = self._stop_detector.update(speed, stint_started, now)
            if transition == "enter":
                self.set_view("stop")
                self._on_stop_entered()    # stopChecklist's window moves to this stop
            elif transition == "exit":
                self.set_view("overview")
        except Exception as e:
            log.error("Error updating sensors: %s", e)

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
    @Slot(str, float, int, result="QVariantList")
    def getChartDataWindowed(self, sensor_key: str, window_secs: float, n_points: int = 200):
        """Last `window_secs` of data as [[x_offset_secs, value], ...] where
        x_offset 0 = window start (now - window_secs) and ≈window_secs = newest."""
        return self._chart_service.get_chart_data_windowed(sensor_key, window_secs, n_points)

    @Slot(str, float, result="QVariantMap")
    def channelStats(self, key: str, window_secs: float):
        return self._chart_service.stats(key, window_secs) or {}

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
        """One action from a driver input (backend/inputs/). Layout
        actions switch the active driver profile's config — only on the plain
        dash, so a press can't swap the layout out from under an open menu;
        everything else is a normal dash button.

        On the plain dash the arrow keys ↑/↓ step through the layouts too
        (previous/next), except ↓ while an acknowledged warning is waiting to be
        shown again — that keeps its old meaning. Pit-wall button presses go
        straight to handle_button and are unaffected."""
        if self._dashboardLevel == LEVEL_NORMAL and action in ("Up", "Down"):
            warning_recall = action == "Down" and self._recall_warning_pending()
            if not warning_recall:
                action = "config:-1" if action == "Up" else "config:+1"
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
            self._take_slots_from_profile()
            self.activeProfileChanged.emit()
            self.configsChanged.emit()

    def _on_set_profile(self, topic, data):
        """Bus callback for a server-pushed profile switch (runs on the pit-wall
        link thread). Marshal to the GUI thread before touching QML state.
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
        """Bus callback for a pit-wall button press (runs on the pit-wall link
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
        """Bus callback (pit-wall link thread) for the pit wall's save-layout command:
        persist the current on-screen layout into the active profile's active
        config. Marshalled to the GUI thread (reads live QML slot state)."""
        QMetaObject.invokeMethod(self, "saveCurrentConfig", Qt.QueuedConnection)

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
        """Bus callback (pit-wall link thread) for the pit wall's view command (see
        backend/controls/commands.py: route_extra_command("view", ...)). Marshalled to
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
        `_refresh_link`'s existing 2 s timer re-emits `viewChanged` while
        `currentView == "stop"` so QML's binding actually re-evaluates
        without a dedicated timer of its own (see that method)."""
        if self._currentView == "stop" and self._stop_detector.stopped_since is not None:
            return max(0.0, time.time() - self._stop_detector.stopped_since)
        return 0.0

    @Property(bool, notify=nightChanged)
    def nightMode(self):
        return self._nightMode

    @Slot(bool)
    def set_night(self, night: bool) -> None:
        night = bool(night)
        if night == self._nightMode:
            return
        self._nightMode = night
        save_ui_settings({"night": night}, self._ui_settings_path)
        self.nightChanged.emit()
        self._schedule_display_publish()

    def _on_night(self, topic, data):
        """Bus callback (pit-wall link thread) for the pit wall's night command (see
        backend/controls/commands.py: route_extra_command("night", ...)). Marshalled to
        the GUI thread. data: {night: bool}."""
        night = data.get("night") if isinstance(data, dict) else data
        QMetaObject.invokeMethod(self, "set_night", Qt.QueuedConnection, Q_ARG(bool, bool(night)))

    def _on_set_layout(self, topic, data):
        """Bus callback for the "layout" control: {index: n} or {step: ±1},
        plus source. AutoConnection: runs at once when the car's own input
        applied it on the GUI thread (so it keeps its place before the next
        key), queued when it came from the pit-wall link thread."""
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
        from backend.inputs import config_index
        if self._dashboardLevel != LEVEL_NORMAL:
            log.warning(f"[controls] layout change {action} ignored — a menu is open")
            return
        configs = self.driverConfigs
        idx = config_index(action, self.activeConfigIndex, len(configs))
        if idx is None:
            log.warning(f"[controls] layout change {action} ignored — no such layout")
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
        """Injected from main(): the shared ControlCenter (backend/controls/controls.py)."""
        self._controls = controls
        controls.register_guard("layout", self._guard_layout)
        controls.register_guard("driver_profile", self._guard_profile)
        controls.register_guard("limit", lambda payload, source:
                                None if self._registry.entry(payload["key"]) else "invalid")
        # Views (Przegląd/Boks/Stint/Zjazd/Diagnostyka) belong to the console
        # UI, which is archived (archive/console/); nothing on screen would
        # show a chosen view, so the control is refused.
        controls.register_guard("view", lambda payload, source: "unavailable")

    # ---------- CHRONORACER LINK ----------
    def set_kafka_service(self, svc) -> None:
        """Injected from main() once the Kafka producer is constructed (None
        when KAFKA_ENABLED=0) so serverConnected can report the Chronoracer
        link without DashViewModel owning the service itself."""
        self._kafka = svc

    def _refresh_link(self) -> None:
        connected = bool(self._kafka) and self._kafka.link_state()["healthy"]
        if connected != self._serverConnected:
            self._serverConnected = connected
            self.serverConnectedChanged.emit()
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
        then report completion (→ pit-wall ack carrying seqBefore/seq)."""
        if self._uiPublishTimer.isActive():      # flush anything still coalescing
            self._publish_display_state()
        seq_before = self._display_seq
        (self._remote_router or self.handle_button)(key)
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
            self._take_slots_from_profile()
            self.activeProfileChanged.emit()
            self.driverProfilesChanged.emit()

    # ---------- SLOT STATE ----------
    @Slot(int, "QVariant")
    def set_slot_config(self, index: int, config) -> None:
        """A module reporting the configuration it shows (its channels, style)
        — the whole dict, on every change. Saved by saveCurrentConfig(),
        mirrored to the pit wall. Not announced back through
        slotConfigsChanged: the module already shows it."""
        if config is not None and hasattr(config, "toVariant"):
            config = config.toVariant()
        if not 0 <= int(index) < _N_SECTIONS or not isinstance(config, dict):
            return
        slot = self._slotConfigs[int(index)]
        if slot["config"] != config:
            slot["config"] = dict(config)
            self._schedule_display_publish()

    def _take_slots_from_profile(self) -> None:
        """The active profile's active layout becomes the three slots: the
        modules (selectionChanged → the window loads them) and their
        configurations (slotConfigsChanged → a module that stays re-reads its)."""
        self._slotConfigs = _normalize_slots(self._driver_manager.get_slot_configs())
        self.slotConfigsChanged.emit()
        self.selectionChanged.emit()
        self._publish_display_state()

    def _build_display_state(self) -> dict:
        """Full snapshot of what the driver dash is currently showing, so the
        server can reconstruct the layout exactly: active driver, active config,
        navigation level, and each slot's module + sensor selection. Assembly
        logic lives in backend/dash/display_state.py (unit tested without Qt)."""
        slots = [{"module": s["module"], "config": dict(s["config"])} for s in self._slotConfigs]
        configs = self._driver_manager.get_configs()
        cfg_idx = self._driver_manager.get_active_config_idx()
        cfg_name = configs[cfg_idx]["name"] if 0 <= cfg_idx < len(configs) else ""
        snap = self._alerts_snapshot()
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
            verdict=snap["verdict"],
            takeover=snap["takeover"],
            night=self._nightMode,
            module_registry=registry_for_qml(),
            cycle_order=CYCLE_ORDER,
        )

    def _publish_display_state(self) -> None:
        """Publish the current display snapshot on the bus (for a pit-wall mirror)."""
        self._uiPublishTimer.stop()
        self._display_seq += 1
        try:
            self._bus.publish("event/display_state", self._build_display_state())
        except Exception as e:
            log.warning(f"[DashViewModel] display_state publish error: {e}")

    def _schedule_display_publish(self) -> None:
        """Coalesced publish for high-rate cursor changes (one frame per burst)."""
        self._uiPublishTimer.start()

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
        state machine in backend.controls.commands.menu_action(), exposed to QML so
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
        itself assembled by backend.controls.commands.menu_payload() — the contract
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

    @Slot()
    def saveCurrentConfig(self):
        """Overwrite the currently active config with the three slots as the
        modules last reported them."""
        slots = [{"module": s["module"], "config": dict(s["config"])} for s in self._slotConfigs]
        self._driver_manager.save_slot_configs(None, slots)
        self.configsChanged.emit()
        self._publish_display_state()

    @Slot(int)
    def loadConfig(self, idx: int):
        """Switch to config at index and show it."""
        if self._driver_manager.set_active_config(None, idx):
            self._take_slots_from_profile()
            self.configsChanged.emit()

    # ---------- BUTTON HANDLING ----------
    @Slot(str)
    def handle_button(self, button):
        # Priority: an active alarm/flag/takeover consumes OK/Cancel and the
        # press must NOT leak to the modules — so this runs before buttonPressed
        # (AlertsViewModel.consume_button).
        if self._consume_button(button):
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
            # The app menu (backend/menu) owns the Menu key; the dash itself
            # has nothing to open.
            return

        if level == LEVEL_NORMAL:
            if button == "Down" and self._recall_warning_pending():
                self._recall_warning()
                return
            if button in ("Left", "Right"):
                # Views exist only in the archived console UI; a hidden view
                # change here would only stop OK from opening the slot menu.
                return
            # Zjazd (task-11, spec R38): Cancel manually ends the stop —
            # OK is handled entirely in StopView.qml (inbox_mark_done on the
            # cursor row) via buttonPressed, same as every other module.
            if button == "Cancel" and self._currentView == "stop":
                self.set_view("overview")
                return
            if button == "OK" and self._currentView == "overview" and self._editable:
                self.selectedSection = 1
                self.dashboardLevel = LEVEL_SECTION
            return

        elif level == LEVEL_SECTION:
            if button == "Left":
                self.selectedSection = (self._selectedSection - 1) % _N_SECTIONS
            elif button == "Right":
                self.selectedSection = (self._selectedSection + 1) % _N_SECTIONS
            elif button in ("Up", "Down"):
                self._cycle_module(self._selectedSection, -1 if button == "Up" else 1)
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

    def _cycle_module(self, section: int, step: int) -> None:
        """The slot's next/previous module (CYCLE_ORDER); it starts from its
        defaults and reports them once it is on screen."""
        cur = self._slotConfigs[section]["module"]
        i = CYCLE_ORDER.index(cur) if cur in CYCLE_ORDER else 0
        self._slotConfigs[section] = {"module": CYCLE_ORDER[(i + step) % _N_MODULES], "config": {}}
        self.selectionChanged.emit()
        self._schedule_display_publish()

    # ---------- APP MENU PORT (backend/app/dashboard_ports.py) ----------
    def set_editable(self, editable: bool) -> None:
        """Whether OK may select a slot and open module menus — the menu's
        layout editor only; in a drive or race the dash only switches layouts.
        Turning editing off puts the dash back at rest."""
        self._editable = bool(editable)
        if not self._editable and self._dashboardLevel in (LEVEL_SECTION, LEVEL_GAUGE_MENU):
            for i in range(_N_SECTIONS):
                self._gaugeMenuActive[i] = False
                self._gaugeAdjusting[i] = False
            self.gaugeMenuActiveChanged.emit()
            self.gaugeAdjustingChanged.emit()
            self.selectedSection = -1
            self.dashboardLevel = LEVEL_NORMAL

    @property
    def editable(self) -> bool:
        return self._editable

    def level_name(self) -> str:
        """"rest" (plain layout), "section" (a slot selected), "module" (a
        module's menu open)."""
        return {LEVEL_NORMAL: "rest", LEVEL_SECTION: "section",
                LEVEL_GAUGE_MENU: "module"}[self._dashboardLevel]

    def set_remote_router(self, route) -> None:
        """Pit-wall button presses go to `route(key)` (the app menu) instead
        of straight to handle_button, so the remote drives the same screens."""
        self._remote_router = route

    # ---------- FUEL PROPERTIES ----------
    @Property(float, notify=fuelChanged)
    def fuelMain(self):
        return self._fuelMain

    @Property(float, notify=fuelChanged)
    def fuelAux(self):
        return self._fuelAux

    def _on_fuel_main(self, topic: str, data) -> None:
        self._fuelMain = float(data)
        QMetaObject.invokeMethod(self, "_emit_fuel_changed", Qt.QueuedConnection)

    def _on_fuel_aux(self, topic: str, data) -> None:
        self._fuelAux = float(data)
        QMetaObject.invokeMethod(self, "_emit_fuel_changed", Qt.QueuedConnection)

    @Slot()
    def _emit_fuel_changed(self):
        self.fuelChanged.emit()
