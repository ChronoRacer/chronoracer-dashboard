"""Fake `dashboard` / `admin` QML context objects, driven by a JSON scenario
file (see docs/design/scenarios/*.json).

Lets any car/**/*.qml be rendered offscreen (tools/render_console.py) without
real hardware, OBD data or MQTT. `DASHBOARD_API` / `ADMIN_API` list every
name QML is allowed to call on `dashboard` / `admin`; the contract test
(tests/test_fake_backend_contract.py) keeps them honest against the real
main.Dashboard / main.AdminBackend classes — a name only belongs here once it
exists on the real class.
"""
import json

from PySide6.QtCore import Property, QObject, Signal, Slot

from backend.commands import menu_action, menu_payload

# name -> "prop" | "slot" | "signal" — full surface QML in car/ may call on
# `dashboard`.
DASHBOARD_API = {
    "dashboardLevel": "prop", "selectedSection": "prop", "sectionModuleIds": "prop", "moduleRegistry": "prop", "cycleOrder": "prop",
    "slotConfigs": "prop", "sensorList": "prop", "activeWarnings": "prop", "hasAlarms": "prop", "isWarningActive": "prop",
    "hasFlagOverlay": "prop", "activeFlagOverlay": "prop", "serverConnected": "prop", "signalStrength": "prop", "networkName": "prop",
    "activeProfileName": "prop", "gaugeMenuActive": "prop", "verdictLevel": "prop", "verdictText": "prop", "verdictKey": "prop",
    "currentView": "prop", "nightMode": "prop", "inbox": "prop", "takeoverState": "prop", "takeoverAckFlash": "prop", "diagRows": "prop", "fuelMain": "prop",
    "lapCount": "prop", "lastLapTime": "prop", "bestLapTime": "prop", "gpsLapTimes": "prop", "sectionSensorSelection": "prop",
    "gaugeMenuLevel": "prop", "gaugeMenuFirstLevel": "prop",
    "gaugeMenuCursorCycles": "prop", "selectedModuleHasMenu": "prop",
    "pitStopSecs": "prop", "stopChecklist": "prop",
    "getSensorValues": "slot", "getSensorAvailable": "slot", "sensorValuesByKey": "slot", "obdGaugeProfiles": "slot",
    "thresholdFor": "slot", "channelStats": "slot", "getChartDataWindowed": "slot", "etaMinutes": "slot", "report_ui": "slot", "layout_changed": "slot",
    "acknowledge_flag": "slot", "acknowledge_warning": "slot", "inbox_mark_done": "slot", "set_view": "slot", "set_night": "slot",
    "open_settings_menu": "slot", "close_settings_menu": "slot", "send_driver_message": "slot", "open_sensor_list": "slot",
    "set_gauge_menu_level": "slot", "menu_action": "slot", "report_menu": "slot",
    "buttonPressed": "signal", "sensorValuesChanged": "signal", "selectionChanged": "signal", "slotConfigsChanged": "signal",
    "warningStatusChanged": "signal", "flagOverlayChanged": "signal", "verdictChanged": "signal", "viewChanged": "signal",
    "inboxChanged": "signal", "nightChanged": "signal", "diagChanged": "signal", "sensorListChanged": "signal", "lapTimingChanged": "signal",
}

# props only; the real class also has a signal "adminStateChanged" (not
# name-checked here — QML never calls it directly, it only drives bindings).
ADMIN_API = {"raceRemaining", "raceCountdownStarted", "targetLapTime", "bestLapTime", "positionInClass", "lastPositionUpdateTs", "now",
             "positionDecayDuration", "gapAhead", "stintStarted", "stintElapsedWall", "tireTargets", "fuelPerLapPct", "pitTargetSecs",
             "lapsToFlag", "fuelLapsLeft"}


def _make_getter(name):
    def getter(self):
        return self._data.get(name)
    return getter


def _make_setter(name):
    def setter(self, value):
        self._data[name] = value
        self.changed.emit()
    return setter


# Every declared "signal" gets a generic no-arg Signal() below, which is
# correct for every property-changed notify signal (sensorValuesChanged,
# selectionChanged, ...) — the real Dashboard's own equivalents take no
# arguments either. `buttonPressed` is the one exception: the real
# `buttonPressed = Signal(str)` (main.py) carries the button name, and QML
# dev harnesses that drive a module's `Connections{onButtonPressed}` handler
# directly (e.g. car/console/dev/NadzorOknoHarness.qml, task-8 fix round 3)
# call `dashboard.buttonPressed("OK")` — a no-arg fake signal silently drops
# that argument ("Too many arguments, ignoring 1"), delivering `btn ===
# undefined` to every listener instead.
_SIGNAL_ARG_TYPES = {"buttonPressed": str}


def _build_backend_class(class_name, api, section, slot_specs=None):
    """Build a QObject subclass serving `api` (name -> "prop"/"slot"/"signal")
    from a scenario dict's `scenario[section]` sub-tree.

    `slot_specs`: name -> already-@Slot()-decorated function, one per "slot"
    name in `api` — PySide6 needs each slot's exact arg/result Qt signature,
    so these are built individually (see the module-level functions below)
    rather than through a generic per-name closure like the props are.
    """
    slot_specs = slot_specs or {}
    assert set(n for n, k in api.items() if k == "slot") == set(slot_specs), \
        f"{class_name}: slot_specs must cover exactly the 'slot' names in api"

    attrs = {"changed": Signal()}
    for name, kind in api.items():
        if kind == "prop":
            attrs[name] = Property("QVariant", _make_getter(name), _make_setter(name), notify=attrs["changed"])
        elif kind == "signal":
            arg_type = _SIGNAL_ARG_TYPES.get(name)
            attrs[name] = Signal(arg_type) if arg_type else Signal()
    attrs.update(slot_specs)

    def _init(self, scenario=None, parent=None):
        QObject.__init__(self, parent)
        self._scenario = scenario or {}
        self._data = dict(self._scenario.get(section, {}))
        self.calls = []
    attrs["__init__"] = _init

    return type(class_name, (QObject,), attrs)


# ---------- FakeDashboard slots ----------

def _get_sensor_values(self):
    self.calls.append(("getSensorValues", ()))
    return self._scenario.get("sensorValues", [])


def _get_sensor_available(self):
    self.calls.append(("getSensorAvailable", ()))
    return self._scenario.get("sensorAvailable", [])


def _sensor_values_by_key(self):
    self.calls.append(("sensorValuesByKey", ()))
    return self._scenario.get("values", {})


def _obd_gauge_profiles(self):
    self.calls.append(("obdGaugeProfiles", ()))
    return self._scenario.get("obdGaugeProfiles", [])


def _threshold_for(self, key):
    self.calls.append(("thresholdFor", (key,)))
    return self._scenario.get("thresholds", {}).get(key, {})


def _channel_stats(self, key, window_secs):
    self.calls.append(("channelStats", (key, window_secs)))
    return self._scenario.get("stats", {}).get(key, {})


def _chart_data_windowed(self, key, window_secs, n_points):
    self.calls.append(("getChartDataWindowed", (key, window_secs, n_points)))
    return self._scenario.get("series", {}).get(key, [])


def _eta_minutes(self, key):
    # Unlike the real Dashboard.etaMinutes (which computes via
    # backend.projection.eta_for_channel from channelStats+thresholdFor —
    # see main.py), the fake reads a plain scenario["eta"][key] lookup:
    # scenarios already carry independent "stats"/"thresholds" blobs for
    # other slots (channelStats/thresholdFor), and this task's brief
    # specifies the Nadzór scenarios' ETA value directly (e.g. "eta 3.1" for
    # mod_nadzor_drift.json) rather than asking the fake to reproduce the
    # real slot's arithmetic. -1.0 (not None) matches the real slot's
    # result=float "no ETA" sentinel.
    self.calls.append(("etaMinutes", (key,)))
    return self._scenario.get("eta", {}).get(key, -1.0)


def _report_ui(self, name, state):
    self.calls.append(("report_ui", (name, state)))


def _layout_changed(self):
    self.calls.append(("layout_changed", ()))


def _acknowledge_flag(self, overlay_id):
    self.calls.append(("acknowledge_flag", (overlay_id,)))


def _acknowledge_warning(self):
    self.calls.append(("acknowledge_warning", ()))


def _inbox_mark_done(self, id_):
    self.calls.append(("inbox_mark_done", (id_,)))


def _set_view(self, view):
    self.calls.append(("set_view", (view,)))


def _set_night(self, night):
    self.calls.append(("set_night", (night,)))


def _open_settings_menu(self):
    self.calls.append(("open_settings_menu", ()))


def _close_settings_menu(self):
    self.calls.append(("close_settings_menu", ()))


def _set_gauge_menu_level(self, level, first_level, has_positions, cursor_cycles):
    self.calls.append(("set_gauge_menu_level", (level, first_level, has_positions, cursor_cycles)))
    self._data["gaugeMenuLevel"] = level
    self._data["gaugeMenuFirstLevel"] = first_level
    self._data["gaugeMenuCursorCycles"] = cursor_cycles
    self.changed.emit()


def _menu_action(self, level, button, style_count, position_count, cursor_cycles):
    # Not a fake at all — the real state machine (backend.commands is pure
    # Python, no Qt), so a render exercises exactly the transitions the car
    # does. Only the *plumbing* around it is faked here.
    self.calls.append(("menu_action", (level, button, style_count, position_count, cursor_cycles)))
    return menu_action(level, button, style_count, position_count, cursor_cycles)


def _report_menu(self, section_index, mode, title, items, index, style, style_count, cell):
    # Same: the payload contract itself (backend.commands.menu_payload) is
    # the real one, so a scenario render also proves the payload builds.
    payload = menu_payload(mode, title, items, index, style, style_count, cell)
    self.calls.append(("report_menu", (section_index, payload)))
    self.calls.append(("report_ui", ("slot%d" % section_index, payload)))


def _send_driver_message(self, message):
    self.calls.append(("send_driver_message", (message,)))


def _open_sensor_list(self):
    self.calls.append(("open_sensor_list", ()))


def _named(public_name, func):
    """Rebind `func.__name__` to `public_name` before it's wrapped in `Slot()`.

    PySide6 registers a `@Slot`-wrapped callable in the QObject's Qt
    meta-object under the *function's own* `__name__` — not under whatever
    key it ends up assigned to in the class's attrs dict (verified with a
    minimal repro: a Slot named `_impl` but assigned to the class as
    `publicName` still shows up in `metaObject()` as `_impl()`). Every
    function below is named `_get_sensor_values`-style (a private helper,
    shared implementation detail) while its DASHBOARD_API name is
    `getSensorValues`-style; without this rename, QML's `dashboard.X(...)`
    calls fail with "Property 'X' ... is not a function" for every slot,
    since Qt's meta-object never has an `X` to find — Python-level
    `instance.X()` access still works (plain attribute lookup on the class
    dict), which is why tests calling the fake backend directly in Python
    (e.g. test_fake_backend_contract.py) never caught this. See
    task-1-report.md for how this was found (render_console.py --strict on
    car/console/dev/BandGallery.qml, then reproduced on the pre-existing
    car/four_gauges.qml too — this bug predates and is independent of Task 1).
    """
    func.__name__ = public_name
    return func


_DASHBOARD_SLOT_SPECS = {
    "getSensorValues": Slot(result="QVariantList")(_named("getSensorValues", _get_sensor_values)),
    "getSensorAvailable": Slot(result="QVariantList")(_named("getSensorAvailable", _get_sensor_available)),
    "sensorValuesByKey": Slot(result="QVariantMap")(_named("sensorValuesByKey", _sensor_values_by_key)),
    "obdGaugeProfiles": Slot(result="QVariantList")(_named("obdGaugeProfiles", _obd_gauge_profiles)),
    "thresholdFor": Slot(str, result="QVariantMap")(_named("thresholdFor", _threshold_for)),
    "channelStats": Slot(str, float, result="QVariantMap")(_named("channelStats", _channel_stats)),
    "getChartDataWindowed": Slot(str, float, int, result="QVariantList")(_named("getChartDataWindowed", _chart_data_windowed)),
    "etaMinutes": Slot(str, result=float)(_named("etaMinutes", _eta_minutes)),
    "report_ui": Slot(str, "QVariant")(_named("report_ui", _report_ui)),
    "layout_changed": Slot()(_named("layout_changed", _layout_changed)),
    "acknowledge_flag": Slot(str)(_named("acknowledge_flag", _acknowledge_flag)),
    "acknowledge_warning": Slot()(_named("acknowledge_warning", _acknowledge_warning)),
    "inbox_mark_done": Slot(str)(_named("inbox_mark_done", _inbox_mark_done)),
    "set_view": Slot(str)(_named("set_view", _set_view)),
    "set_night": Slot(bool)(_named("set_night", _set_night)),
    "open_settings_menu": Slot()(_named("open_settings_menu", _open_settings_menu)),
    "close_settings_menu": Slot()(_named("close_settings_menu", _close_settings_menu)),
    "open_sensor_list": Slot()(_named("open_sensor_list", _open_sensor_list)),
    "send_driver_message": Slot(str)(_named("send_driver_message", _send_driver_message)),
    "set_gauge_menu_level": Slot(int, int, bool, bool)(_named("set_gauge_menu_level", _set_gauge_menu_level)),
    "menu_action": Slot(int, str, int, int, bool, result=str)(_named("menu_action", _menu_action)),
    "report_menu": Slot(int, str, str, "QVariantList", int, int, int, int)(_named("report_menu", _report_menu)),
}


FakeDashboard = _build_backend_class("FakeDashboard", DASHBOARD_API, "dashboard", _DASHBOARD_SLOT_SPECS)
FakeAdmin = _build_backend_class("FakeAdmin", {n: "prop" for n in ADMIN_API}, "admin")


def load_scenario(path):
    """Load a scenario JSON file, returning (FakeDashboard, FakeAdmin) seeded
    from it — `scenario["dashboard"]`/`scenario["admin"]` for property values,
    `scenario["values"]`/`["thresholds"]`/`["stats"]`/`["series"]` for the
    sensor-data slots."""
    with open(path) as f:
        scenario = json.load(f)
    return FakeDashboard(scenario), FakeAdmin(scenario)
