"""The driver dash: navigation, slots and their module menus, driver profiles
and layouts, channel limits, sensor values and night mode. The Wi-Fi
and the Chronoracer link dots are ConnectivityViewModel's (connectivity.py).

Exposed to QML as the `dash` context property. Alarms are AlertsViewModel's
(backend/viewmodels/alerts.py); what the dash needs of them is handed in as
callables, so view models never import each other.
"""
import os
import time

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

from backend.dash.modules import (MODULES, CYCLE_ORDER, module_by_id, module_has_menu,
                                  registry_for_qml)
from backend.dash.ui_settings import UI_SETTINGS_FILE, load_ui_settings, save_ui_settings
from backend.channels.stale import sensor_stale_after

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_bus.state_store import StateStore
from backend.dash.sensor_alarms import SensorAlarms
from backend.dash.driver_manager import DriverManager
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
    gaugeChannelsChanged = Signal()
    selectionChanged = Signal()
    gaugeMenuActiveChanged = Signal()
    levelChanged = Signal()
    buttonPressed = Signal(str)
    activeProfileChanged = Signal()
    slotConfigsChanged = Signal()
    configsChanged = Signal()
    nightChanged = Signal()

    def __init__(
        self,
        bus: TelemetryBus,
        state_store: StateStore,
        sensor_alarms: SensorAlarms,
        driver_manager: DriverManager,
        registry=None,
        *,
        consume_button=lambda b: False,
        recall_warning_pending=lambda: False,
        recall_warning=lambda: None,
        ui_settings_path: str = UI_SETTINGS_FILE,
    ):
        super().__init__()
        self._bus = bus
        if registry is None:   # tests that don't care about channels: an empty car
            from backend.cars.profile import CarProfile
            from backend.channels.registry import ChannelRegistry
            registry = ChannelRegistry(CarProfile("none", {}, os.devnull), set())
        # The channels this car has, their scales and limits — menus, alarms,
        # diagnostics (backend/channels/registry.py).
        self._registry = registry
        self._state_store = state_store
        self._sensor_alarms = sensor_alarms
        self._driver_manager = driver_manager
        # Alarms live in AlertsViewModel (backend/viewmodels/alerts.py);
        # main() hands in what the dash needs of them.
        self._consume_button = consume_button
        self._recall_warning_pending = recall_warning_pending
        self._recall_warning = recall_warning

        self._values: dict = {}          # fresh readings by key, rebuilt every update_data tick

        self._dashboardLevel = 1
        self._selectedSection = -1
        # The three slots: module id and the module's own configuration
        # (its channels). The one copy; modules report theirs with
        # set_slot_config() and read it back from slotConfigs.
        self._slotConfigs: list = _normalize_slots(driver_manager.get_slot_configs())
        # Per slot, the last configuration each module reported there: an
        # overshoot with ↑/↓ while editing a layout costs the driver nothing.
        self._slot_memory: list = [{} for _ in range(_N_SECTIONS)]
        self._remember_slots()
        # Slot editing (OK selects a slot, module menus, Menu) — only in the
        # menu's layout editor; in a drive or race the dash only switches
        # layouts (backend/app/dashboard_ports.py, set_editable()).
        self._editable = True

        self._gaugeMenuActive = [False, False, False]

        # ── Night mode (Ustawienia › Tryb nocny) ──
        self._ui_settings_path = ui_settings_path
        self._nightMode = bool(load_ui_settings(ui_settings_path).get("night", False))

        self.timer = QTimer()
        self.timer.timeout.connect(self.update_data)
        self.timer.start(42)

        self._registry.on_change(self._on_limits_changed)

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

    @Property("QVariantList", notify=gaugeMenuActiveChanged)
    def gaugeMenuActive(self):
        return self._gaugeMenuActive

    @Property(bool, notify=selectionChanged)
    def selectedModuleHasMenu(self):
        """Whether OK on the currently selected slot opens a module menu at
        all — False for a module with no channels to choose (Opony, Mapa)."""
        if not 0 <= self._selectedSection < _N_SECTIONS:
            return True
        try:
            return module_has_menu(self._slotConfigs[self._selectedSection]["module"])
        except KeyError:
            return True

    @Property(int, notify=levelChanged)
    def dashboardLevel(self):
        return self._dashboardLevel

    @dashboardLevel.setter
    def dashboardLevel(self, val):
        if val != self._dashboardLevel:
            self._dashboardLevel = val
            self.levelChanged.emit()

    # ---------- SENSOR PROFILES ----------
    def _on_limits_changed(self) -> None:
        self._sensor_alarms.update_profiles(self._registry.thresholds())
        self.gaugeChannelsChanged.emit()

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

    # ---------- SENSOR DATA ----------
    @Slot()
    def update_data(self):
        try:
            sensor_values = self._state_store.get_sensor_values()
            stamps = self._state_store.get_sensor_timestamps()
            now = time.monotonic()
            fresh = {k: v for k, v in sensor_values.items()
                     if now - stamps.get(k, 0.0) <= sensor_stale_after(k)}
            if fresh != self._values:          # a parked car does not repaint 24 times a second
                self._values = fresh
                self.valuesChanged.emit()
        except Exception as e:
            log.error("Error updating sensors: %s", e)

    # ---------- DRIVER PROFILES ----------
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
        shown again — that keeps its old meaning."""
        if self._dashboardLevel == LEVEL_NORMAL and action in ("Up", "Down"):
            warning_recall = action == "Down" and self._recall_warning_pending()
            if not warning_recall:
                action = "config:-1" if action == "Up" else "config:+1"
        if action.startswith("config:"):
            self.apply_layout_action(action)
            return
        self.handle_button(action)

    @Slot(str)
    def switch_profile(self, name):
        if self._driver_manager.switch_profile_immediate(name):
            self._take_slots_from_profile()
            self.activeProfileChanged.emit()
            self.configsChanged.emit()

    # ---------- KONSOLA VIEW / NIGHT MODE ----------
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

    @Slot(str)
    def apply_layout_action(self, action: str):
        """Switch the active driver profile's config ("config:+1", "config:-1",
        "config:3"). Only on the plain dash: swapping the layout under an open
        menu or overlay would leave that menu pointing at modules that are no
        longer there."""
        from backend.inputs import config_index
        if self._dashboardLevel != LEVEL_NORMAL:
            log.warning(f"[dash] layout change {action} ignored — a menu is open")
            return
        configs = self.driverConfigs
        idx = config_index(action, self.activeConfigIndex, len(configs))
        if idx is None:
            log.warning(f"[dash] layout change {action} ignored — no such layout")
            return
        if idx != self.activeConfigIndex:
            self.loadConfig(idx)

    @Slot(str)
    def create_profile(self, name):
        self._driver_manager.create_driver(name)

    @Slot(str)
    def delete_profile(self, name):
        if self._driver_manager.delete_driver(name):
            self._take_slots_from_profile()
            self.activeProfileChanged.emit()

    # ---------- SLOT STATE ----------
    @Slot(int, int, "QVariant")
    def set_slot_config(self, index: int, module_id: int, config) -> None:
        """A module reporting the configuration it shows (its channels)
        — the whole dict, on every change. Saved by saveCurrentConfig().
        Not announced back through
        slotConfigsChanged: the module already shows it.

        `module_id` is the reporting module's identity (GaugeSlot sets it
        when it loads the module): a push from a module that is not the
        slot's module any more — the old one, still on screen while a layout
        switch is announced — is dropped, or it would overwrite the new
        module's saved channels."""
        if config is not None and hasattr(config, "toVariant"):
            config = config.toVariant()
        if not 0 <= int(index) < _N_SECTIONS or not isinstance(config, dict):
            return
        slot = self._slotConfigs[int(index)]
        if int(module_id) != slot["module"]:
            return
        self._slot_memory[int(index)][slot["module"]] = dict(config)
        if slot["config"] != config:
            slot["config"] = dict(config)

    def _remember_slots(self) -> None:
        for i, slot in enumerate(self._slotConfigs):
            self._slot_memory[i] = {slot["module"]: dict(slot["config"])}

    def _take_slots_from_profile(self) -> None:
        """The active profile's active layout becomes the three slots: the
        modules (selectionChanged → the window loads them) and their
        configurations (slotConfigsChanged → a module that stays re-reads its)."""
        self._slotConfigs = _normalize_slots(self._driver_manager.get_slot_configs())
        self._remember_slots()
        self.slotConfigsChanged.emit()
        self.selectionChanged.emit()


    @Slot()
    def saveCurrentConfig(self):
        """Overwrite the currently active config with the three slots as the
        modules last reported them."""
        slots = [{"module": s["module"], "config": dict(s["config"])} for s in self._slotConfigs]
        self._driver_manager.save_slot_configs(None, slots)
        self.configsChanged.emit()

    @Slot(int)
    def loadConfig(self, idx: int):
        """Switch to config at index and show it."""
        if self._driver_manager.set_active_config(None, idx):
            self._take_slots_from_profile()
            self.configsChanged.emit()

    # ---------- BUTTON HANDLING ----------
    @Slot(str)
    def handle_button(self, button):
        # Priority: an active alarm (and then an operator's message) consumes
        # OK/Cancel and the press must NOT leak to the modules — so this runs
        # before buttonPressed (bootstrap's button_takers).
        if self._consume_button(button):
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
            if button == "OK" and self._editable:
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
                # A module with no channels to choose (Opony, Mapa) has nothing
                # to configure: opening a card over it would cost the driver
                # the live reading for a screen that only says so (ruling
                # 2026-09-12). The rail already tells them why nothing
                # happens — see selectedModuleHasMenu.
                if not self.selectedModuleHasMenu:
                    return
                self._gaugeMenuActive[self._selectedSection] = True
                self.gaugeMenuActiveChanged.emit()
                self.dashboardLevel = LEVEL_GAUGE_MENU
            elif button == "Cancel":
                self.saveCurrentConfig()
                self.selectedSection = -1
                self.dashboardLevel = LEVEL_NORMAL

        elif level == LEVEL_GAUGE_MENU:
            # The module moved its own cursor on this press (buttonPressed,
            # above); OK and Cancel close its menu.
            if button in ("OK", "Cancel"):
                self._gaugeMenuActive[self._selectedSection] = False
                self.gaugeMenuActiveChanged.emit()
                self.dashboardLevel = LEVEL_SECTION

    def _cycle_module(self, section: int, step: int) -> None:
        """The slot's next/previous module (CYCLE_ORDER). It starts from what
        it last showed in this slot, else from the slot's current config
        (a module applies the keys it knows — sensorKey carries from Nadzór
        to Jeden kanał), and reports its own once it is on screen."""
        slot = self._slotConfigs[section]
        i = CYCLE_ORDER.index(slot["module"]) if slot["module"] in CYCLE_ORDER else 0
        nxt = CYCLE_ORDER[(i + step) % _N_MODULES]
        config = self._slot_memory[section].get(nxt, slot["config"])
        self._slotConfigs[section] = {"module": nxt, "config": dict(config)}
        self.selectionChanged.emit()

    # ---------- APP MENU PORT (backend/app/dashboard_ports.py) ----------
    def set_editable(self, editable: bool) -> None:
        """Whether OK may select a slot and open module menus — the menu's
        layout editor only; in a drive or race the dash only switches layouts.
        Turning editing off puts the dash back at rest."""
        self._editable = bool(editable)
        if not self._editable and self._dashboardLevel in (LEVEL_SECTION, LEVEL_GAUGE_MENU):
            for i in range(_N_SECTIONS):
                self._gaugeMenuActive[i] = False
            self.gaugeMenuActiveChanged.emit()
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
