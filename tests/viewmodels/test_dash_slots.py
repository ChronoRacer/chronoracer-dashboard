"""The dash owns the state of its three slots (which module, which channels):
modules report their configuration with set_slot_config(), the dash saves
and loads it, and nothing reaches into the QML tree. No QML engine here."""
import pathlib

import pytest

from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.dash.chart_service import ChartDataService
from backend.dash.driver_manager import DriverManager
from backend.dash.modules import CYCLE_ORDER
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.viewmodels.dash import DashViewModel
from backend.viewmodels.levels import LEVEL_SECTION

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture
def dash(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    clock = [1000.0]
    store = StateStore(bus, clock=lambda: clock[0])
    dm = DriverManager(bus)
    d = DashViewModel(bus, store, OverlayManager(bus, registry.thresholds()), dm, ChartDataService(bus),
                      registry=registry)
    return d, dm, bus, clock


def test_values_holds_only_fresh_readings(dash, monkeypatch):
    d, _, bus, clock = dash
    import backend.viewmodels.dash as mod
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    bus.publish("sensor/rpm", 1500.0)
    clock[0] += 40.0                               # rpm stops updating for 40 s
    bus.publish("sensor/speed", 42.0)
    d.update_data()
    assert d.values == {"speed": 42.0}


def test_slot_config_reported_by_module_replaces_the_slots_config(dash):
    d, _, _, _ = dash
    d.set_slot_config(1, 7, {"sensorKey": "rpm"})
    assert d.slotConfigs[1]["config"] == {"sensorKey": "rpm"}
    assert d.slotConfigs[0]["config"] == {"sensorKey": "coolant_temp", "style": 1}   # untouched


def test_a_push_from_a_module_that_is_not_in_the_slot_is_ignored(dash):
    # A layout switch announces the new slot configs while the old module is
    # still loaded; its push must not clobber the new module's saved channels.
    d, _, _, _ = dash
    d.set_slot_config(1, 4, {"sensors": ["rpm", "speed", "oil_temp", "coolant_temp"]})
    assert d.slotConfigs[1]["config"] == {}                          # slot 1 holds module 7
    d.set_slot_config(0, -1, {"sensorKey": "speed"})                 # no identity yet: ignored too
    assert d.slotConfigs[0]["config"] == {"sensorKey": "coolant_temp", "style": 1}


def test_save_current_config_persists_what_the_modules_reported(dash):
    d, dm, _, _ = dash
    d.set_slot_config(2, 4, {"sensors": ["rpm", "speed", "oil_temp", "coolant_temp"]})
    d.saveCurrentConfig()
    assert dm.get_slot_configs()[2]["config"]["sensors"] == ["rpm", "speed", "oil_temp", "coolant_temp"]


def test_load_config_announces_slots_and_modules(dash):
    d, dm, _, _ = dash
    dm.add_config(None, "Dynamika", [{"module": 2, "config": {"sensorKey": "speed"}},
                                     {"module": 5, "config": {}}, {"module": 6, "config": {}}])
    dm.set_active_config(None, 0)
    got = []
    d.slotConfigsChanged.connect(lambda: got.append("slots"))
    d.selectionChanged.connect(lambda: got.append("selection"))
    d.loadConfig(1)
    assert "slots" in got and "selection" in got
    assert d.sectionModuleIds == [2, 5, 6]
    assert d.slotConfigs[0]["config"] == {"sensorKey": "speed"}


def test_cycling_a_slot_carries_its_config_and_cycling_back_restores_it(dash):
    d, _, _, _ = dash
    d._dashboardLevel = LEVEL_SECTION
    d.selectedSection = 0
    before = dict(d.slotConfigs[0])
    nxt = CYCLE_ORDER[(CYCLE_ORDER.index(before["module"]) + 1) % len(CYCLE_ORDER)]
    d.handle_button("Down")
    # the next module starts from the slot's config (it applies the keys it knows)
    assert d.slotConfigs[0] == {"module": nxt, "config": before["config"]}
    d.set_slot_config(0, nxt, {"sensorKey": "speed"})                # it reports its own
    d.handle_button("Up")
    assert d.slotConfigs[0] == before                                # an overshoot costs nothing
    d.handle_button("Down")
    assert d.slotConfigs[0] == {"module": nxt, "config": {"sensorKey": "speed"}}


def test_display_state_reads_the_slots_without_a_qml_engine(dash):
    d, _, _, _ = dash
    d.set_slot_config(1, 7, {"sensorKey": "rpm"})
    state = d._build_display_state()
    assert state["panels"] == d.sectionModuleIds
    assert state["panelSensors"][1] == "rpm"


def test_values_changed_is_emitted_only_when_a_value_changes(dash, monkeypatch):
    d, _, bus, clock = dash
    import backend.viewmodels.dash as mod
    monkeypatch.setattr(mod.time, "monotonic", lambda: clock[0])
    got = []
    d.valuesChanged.connect(lambda: got.append(1))
    bus.publish("sensor/rpm", 1500.0)
    d.update_data()
    d.update_data()
    assert len(got) == 1


def test_saved_slots_the_registry_cannot_name_fall_back_to_module_one(qapp, tmp_repo):
    bus = TelemetryBus()
    dm = DriverManager(bus)
    dm.add_config(None, "Stare", [{"module": 99, "config": {}}, {"module": "x"}, {}])
    d = DashViewModel(bus, StateStore(bus), OverlayManager(bus, {}), dm, ChartDataService(bus))
    assert d.sectionModuleIds == [1, 1, 1]
    assert all(s["config"] == {} for s in d.slotConfigs)


def test_the_dash_has_no_index_addressed_value_api(dash):
    d, _, _, _ = dash
    for name in ("getSensorValues", "getSensorAvailable", "sensorValuesByKey", "sensorValues",
                 "sectionSensorSelection", "sensorList", "set_app_engine", "_apply_profile"):
        assert not hasattr(d, name), name
