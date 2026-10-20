"""
Issue #2: after start a slot showed another slot's channel (middle gauge set to
Fuel came up as RPM). Each real frontend/dash/modules/*.qml module is loaded the way
DashView.qml loads it — Loader first, sectionIndex assigned in onLoaded,
i.e. after the module's Component.onCompleted — against the real Dashboard.
Offscreen, no window.
"""
import pathlib

import pytest
from PySide6.QtCore import QObject, QUrl
from PySide6.QtQml import QQmlComponent, QQmlEngine

import main
from backend.viewmodels.alerts import AlertsViewModel
from backend.viewmodels.gps import GpsViewModel
from backend.dash.chart_service import ChartDataService
from backend.dash.driver_manager import DriverManager
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.data_sources.toyota_poll_service import poll_channels

FRONTEND = pathlib.Path(__file__).resolve().parents[1] / "frontend"
DASH = FRONTEND / "dash"

# Slot i loads the module, then gets its index — as DashView's loaders do.
HARNESS = """
import QtQuick 6.8
Item {
    width: 1200; height: 400
    Loader { objectName: "l0"; width: 400; height: 400; source: "%(src)s"; onLoaded: item.sectionIndex = 0 }
    Loader { objectName: "l1"; width: 400; height: 400; source: "%(src)s"; onLoaded: item.sectionIndex = 1 }
    Loader { objectName: "l2"; width: 400; height: 400; source: "%(src)s"; onLoaded: item.sectionIndex = 2 }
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
    dm.add_config(None, "Test", [{"module": 1, "config": c} for c in configs])
    car = load_profile("corolla_hev", root=str(FRONTEND.parent), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay, store, charts = OverlayManager(bus, registry.thresholds()), StateStore(bus), ChartDataService(bus)
    d = main.Dashboard(bus, store, overlay, dm, charts, registry=registry)
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("dashboard", d)
    d.alerts = AlertsViewModel(bus, store, overlay, charts, registry)   # main() registers `alerts` beside it
    engine.rootContext().setContextProperty("alerts", d.alerts)
    d.gps = GpsViewModel(bus)   # MapSlot.qml reads the `gps` context property
    engine.rootContext().setContextProperty("gps", d.gps)
    comp = QQmlComponent(engine)
    comp.setData((HARNESS % {"src": QUrl.fromLocalFile(str(DASH / module)).toString()}).encode(),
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
