"""
Issue #2: after start a slot showed another slot's channel (middle gauge set to
Fuel came up as RPM). Each real frontend/dash/modules/*.qml module is loaded the way
DashView.qml loads it — Loader first, sectionIndex assigned in onLoaded,
i.e. after the module's Component.onCompleted — against the real DashViewModel.
Offscreen, no window.
"""
import pathlib

import pytest
from PySide6.QtCore import QObject, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

from backend.viewmodels.dash import DashViewModel
from backend.viewmodels.gps import GpsViewModel
from backend.dash.chart_service import ChartDataService
from backend.dash.driver_manager import DriverManager
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.data_sources.toyota_poll_service import poll_channels
from backend.dash.modules import module_id_for_file

FRONTEND = pathlib.Path(__file__).resolve().parents[2] / "frontend"
DASH = FRONTEND / "dash"

# Slot i loads the module, then gives it its index and identity — as GaugeSlot does.
HARNESS = """
import QtQuick 6.8
Item {
    width: 1200; height: 400
    Loader { objectName: "l0"; width: 400; height: 400; source: "%(src)s"; onLoaded: { item.moduleId = %(mid)d; item.sectionIndex = 0 } }
    Loader { objectName: "l1"; width: 400; height: 400; source: "%(src)s"; onLoaded: { item.moduleId = %(mid)d; item.sectionIndex = 1 } }
    Loader { objectName: "l2"; width: 400; height: 400; source: "%(src)s"; onLoaded: { item.moduleId = %(mid)d; item.sectionIndex = 2 } }
}
"""


def _js(v):
    return v.toVariant() if hasattr(v, "toVariant") else v


def _single(g):
    return _js(g.property("sensorProfiles"))[g.property("selectedProfileIndex")]["key"]


FOUR = [["rpm", "coolant_temp", "oil_temp", "hv_battery_soc"],
        ["fuel_litres", "intake_temp", "rpm", "coolant_temp"],
        ["accel_lat", "accel_long", "rpm", "fuel_litres"]]

SIX = [["rpm", "coolant_temp", "oil_temp", "fuel_litres", "hv_battery_soc", "speed"],
       ["speed", "rpm", "throttle", "accel_pedal", "steering_angle", "brake_pressure_raw"],
       ["intake_temp", "ambient_temp", "engine_load", "air_flow", "lambda", "battery_voltage"]]

CASES = {
    # module file: (config per slot, what the slot shows, expected per slot)
    "modules/SingleGauge.qml": ([{"sensorKey": k} for k in ("rpm", "fuel_litres", "coolant_temp")],
                         _single, ["rpm", "fuel_litres", "coolant_temp"]),
    "modules/SingleGaugeV2.qml": ([{"sensorKey": k} for k in ("oil_temp", "coolant_temp", "fuel_litres")],
                            lambda g: _js(g.property("sensorProfiles"))[g.property("selectedProfileIndex")]["key"],
                            ["oil_temp", "coolant_temp", "fuel_litres"]),
    "modules/FourGauges.qml": ([{"sensors": s} for s in FOUR],
                        lambda g: list(_js(g.property("selectedSensors"))), FOUR),
    "modules/TwoSlot.qml": ([{"sensorKeyA": a, "sensorKeyB": b} for a, b in
                      (("rpm", "fuel_litres"), ("accel_lat", "accel_long"), ("oil_temp", "rpm"))],
                     lambda g: (g.property("_keyA"), g.property("_keyB")),
                     [("rpm", "fuel_litres"), ("accel_lat", "accel_long"), ("oil_temp", "rpm")]),
    "modules/SixData.qml": ([{"sensors": s} for s in SIX], lambda g: list(_js(g.property("selectedSensors"))), SIX),
}


def _load(qapp, tmp_repo, module, configs):
    bus = TelemetryBus()
    dm = DriverManager(bus)
    mid = module_id_for_file(module)
    dm.add_config(None, "Test", [{"module": mid, "config": c} for c in configs])
    car = load_profile("corolla_hev", root=str(FRONTEND.parent), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay, store, charts = OverlayManager(bus, registry.thresholds()), StateStore(bus), ChartDataService(bus)
    d = DashViewModel(bus, store, overlay, dm, charts, registry=registry)
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("dash", d)
    d.gps = GpsViewModel(bus)   # MapSlot.qml reads the `gps` context property
    engine.rootContext().setContextProperty("gps", d.gps)
    comp = QQmlComponent(engine)
    comp.setData((HARNESS % {"src": QUrl.fromLocalFile(str(DASH / module)).toString(), "mid": mid}).encode(),
                 QUrl.fromLocalFile(str(DASH / "harness.qml")))
    root = comp.create()
    assert root is not None, comp.errors()
    qapp.processEvents()
    gauges = [root.findChild(QObject, f"l{i}").property("item") for i in range(3)]
    assert all(gauges), "a module failed to load"
    _KEEP.append((engine, root, d))          # keep QML alive for the test
    return gauges, d


_KEEP = []


def _call(obj, name, arg):
    """Call a QML JS function from Python (QML functions are invokable methods)."""
    from PySide6.QtCore import QMetaObject, Q_ARG, Q_RETURN_ARG
    return QMetaObject.invokeMethod(obj, name, Q_RETURN_ARG("QVariant"), Q_ARG("QVariant", arg))


@pytest.mark.parametrize("module", list(CASES))
def test_each_slot_shows_its_own_channels_after_start(qapp, tmp_repo, module):
    configs, shown, expected = CASES[module]
    gauges, _ = _load(qapp, tmp_repo, module, configs)
    assert [shown(g) for g in gauges] == expected


@pytest.mark.parametrize("module,prop", [("modules/SingleGauge.qml", "sensorProfiles"),
    ("modules/SingleGaugeV2.qml", "sensorProfiles"), ("modules/TwoSlot.qml", "sensorProfiles"),
    ("modules/FourGauges.qml", "sensorProfilesList")])
def test_menu_is_the_cars_channel_list(qapp, tmp_repo, module, prop):
    cfg = {"sensorKey": "rpm", "sensors": ["rpm", "coolant_temp", "oil_temp", "speed"],
           "sensorKeyA": "rpm", "sensorKeyB": "fuel_litres"}
    gauges, d = _load(qapp, tmp_repo, module, [cfg] * 3)
    assert [p["key"] for p in _js(gauges[0].property(prop))] == [c["key"] for c in d.gaugeChannelsWith([])]


@pytest.mark.parametrize("module,cfg,prop", [
    ("modules/SingleGauge.qml", {"sensorKey": "oil_pressure"}, "sensorProfiles"),
    ("modules/SingleGaugeV2.qml", {"sensorKey": "oil_pressure"}, "sensorProfiles"),
    ("modules/TwoSlot.qml", {"sensorKeyA": "oil_pressure", "sensorKeyB": "rpm"}, "sensorProfiles"),
    ("modules/FourGauges.qml", {"sensors": ["oil_pressure", "rpm", "speed", "oil_temp"]}, "sensorProfilesList")])
def test_saved_channel_the_car_lacks_shows_missing(qapp, tmp_repo, module, cfg, prop):
    gauges, _ = _load(qapp, tmp_repo, module, [cfg] * 3)
    prof = next(p for p in _js(gauges[0].property(prop)) if p["key"] == "oil_pressure")
    assert prof["available"] is False
    assert _call(gauges[0], "valueTextFor", prof) == "brak w tym aucie"


def test_six_data_old_index_config_becomes_keys(qapp, tmp_repo):
    gauges, _ = _load(qapp, tmp_repo, "modules/SixData.qml", [{"sensors": [0, 1, 2, 3, 4, 5]}] * 3)
    keys = list(_js(gauges[0].property("selectedSensors")))
    assert keys == ["oil_temp", "coolant_temp", "oil_pressure", "brake_temp_fl", "brake_temp_fr", "brake_temp_rl"]


def test_six_data_without_reading_shows_dash_and_missing_shows_text(qapp, tmp_repo):
    gauges, _ = _load(qapp, tmp_repo, "modules/SixData.qml", [{"sensors": ["oil_pressure"] + SIX[0][1:]}] * 3)
    assert _call(gauges[0], "valueTextFor", "rpm") == "—"
    assert _call(gauges[0], "valueTextFor", "oil_pressure") == "brak w tym aucie"


def test_six_data_menu_is_the_cars_channel_list(qapp, tmp_repo):
    gauges, d = _load(qapp, tmp_repo, "modules/SixData.qml", [{"sensors": SIX[0]}] * 3)
    assert [p["key"] for p in _js(gauges[0].property("channels"))] == [c["key"] for c in d.gaugeChannelsWith([])]


# ── The module reports its configuration; the dash owns it ──────────────────

def _no_timers(item):
    return [c for c in item.findChildren(QObject) if c.metaObject().className().startswith("QQmlTimer")]


@pytest.mark.parametrize("module", list(CASES))
def test_modules_have_no_timers(qapp, tmp_repo, module):
    # Values are pushed (dash.values); a module that polls would be a second clock.
    gauges, _ = _load(qapp, tmp_repo, module, CASES[module][0])
    assert _no_timers(gauges[0]) == []


def test_slot_config_reported_by_module_is_what_gets_saved(qapp, tmp_repo):
    configs = [{"sensorKey": k} for k in ("rpm", "fuel_litres", "coolant_temp")]
    gauges, d = _load(qapp, tmp_repo, "modules/SingleGauge.qml", configs)
    profiles = _js(gauges[1].property("sensorProfiles"))
    gauges[1].setProperty("selectedProfileIndex", next(i for i, p in enumerate(profiles) if p["key"] == "speed"))
    qapp.processEvents()
    assert d.slotConfigs[1]["config"] == {"sensorKey": "speed"}
    assert d.slotConfigs[0]["config"] == {"sensorKey": "rpm"}
    d.saveCurrentConfig()
    assert d._driver_manager.get_slot_configs()[1]["config"] == {"sensorKey": "speed"}


def test_load_config_with_same_module_reapplies_channel(qapp, tmp_repo):
    gauges, d = _load(qapp, tmp_repo, "modules/SingleGaugeV2.qml", [{"sensorKey": "rpm"}] * 3)
    dm = d._driver_manager
    dm.add_config(None, "Inny", [{"module": 2, "config": {"sensorKey": "speed"}}] * 3)
    d.loadConfig(dm.get_active_config_idx())          # add_config made it active
    qapp.processEvents()
    assert [_single(g) for g in gauges] == ["speed", "speed", "speed"]


def test_layout_switch_to_a_different_module_keeps_its_saved_channels(qapp, tmp_repo):
    # The new slot configs are announced while the old modules are still on
    # screen; what they push must not land in the new module's slot.
    gauges, d = _load(qapp, tmp_repo, "modules/SingleGauge.qml", [{"sensorKey": "rpm"}] * 3)
    dm = d._driver_manager
    sensors = ["coolant_temp", "oil_temp", "speed", "fuel_litres"]
    dm.add_config(None, "Cztery", [{"module": 4, "config": {"sensors": sensors}}] * 3)
    d.loadConfig(dm.get_active_config_idx())
    qapp.processEvents()
    assert d.slotConfigs[0] == {"module": 4, "config": {"sensors": sensors}}


def test_module_defaults_are_reported_for_empty_config(qapp, tmp_repo):
    gauges, d = _load(qapp, tmp_repo, "modules/FourGauges.qml", [{}] * 3)
    qapp.processEvents()
    assert d.slotConfigs[2]["config"] == {"sensors": list(_js(gauges[2].property("selectedSensors")))}
    assert len(d.slotConfigs[2]["config"]["sensors"]) == 4


def test_tire_pressure_reads_values_by_key(qapp, tmp_repo):
    gauges, d = _load(qapp, tmp_repo, "modules/TirePressure.qml", [{}] * 3)
    d._bus.publish("sensor/tire_pressure_fl", 2.35)
    d.update_data()
    qapp.processEvents()
    assert gauges[0].property("aFL") is True and abs(gauges[0].property("pFL") - 2.35) < 1e-9
    assert gauges[0].property("aRR") is False
