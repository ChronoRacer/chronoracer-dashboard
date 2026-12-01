"""
The real DashViewModel and its alarms, offscreen: the keyboard layout keys,
the channel lists and the car's limits. No hardware, no QML window.
"""
import pytest
import pathlib

from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.data_sources.toyota_poll_service import poll_channels
from backend.dash.driver_manager import DriverManager
from backend.dash.sensor_alarms import SensorAlarms
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.dash.viewmodels.alarms import AlarmsViewModel
from backend.dash.viewmodels.dash import DashViewModel
from backend.dash.viewmodels.levels import LEVEL_GAUGE_MENU, LEVEL_SECTION

REPO = pathlib.Path(__file__).resolve().parents[3]


@pytest.fixture
def wired(qapp, tmp_repo):
    """The dash and its alarms, wired to each other the way bootstrap.run() does it."""
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO),
                       limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    sensor_alarms = SensorAlarms(bus, registry.thresholds())
    dm = DriverManager()
    slots = dm.get_slot_configs()
    dm.add_config(None, "Silnik", slots)
    dm.add_config(None, "Dynamika", slots)
    dm.set_active_config(None, 0)                # add_config makes the new one active
    store = StateStore(bus)
    alarms = AlarmsViewModel(sensor_alarms)
    d = DashViewModel(bus, store, sensor_alarms, dm, registry=registry,
                      consume_button=alarms.consume_button,
                      can_recall_alarms=alarms.can_recall,
                      recall_alarms=alarms.recall)
    return d, None, sensor_alarms, None, qapp, alarms, bus


@pytest.fixture
def dash(wired):
    return wired[:5]


@pytest.fixture
def alarms(wired):
    return wired[5]


def test_keyboard_layout_key_applies_at_once(dash):
    d, _, _, _, _ = dash
    assert d.activeConfigIndex == 0 and len(d.driverConfigs) == 3
    d.input_action("config:+1")
    # applied synchronously on the GUI thread: a key queued right after it can't overtake it
    assert d.activeConfigIndex == 1
    d.input_action("config:-1")
    d.input_action("config:-1")                      # wraps to the last layout
    assert d.activeConfigIndex == 2


def test_direct_layout_key_beyond_the_profile_is_ignored(dash):
    d, _, _, applied, _ = dash
    d.input_action("config:4")                       # only 3 layouts
    assert d.activeConfigIndex == 0


def test_layout_refused_while_a_menu_is_open(dash):
    d, _, _, _, app = dash
    d._dashboardLevel = LEVEL_SECTION
    d.input_action("config:+1")
    app.processEvents()
    assert d.activeConfigIndex == 0


def test_arrow_keys_step_layouts_on_the_plain_dash(dash):
    d, _, _, applied, _ = dash
    d.input_action("Down")
    assert d.activeConfigIndex == 1
    d.input_action("Up")
    d.input_action("Up")                             # wraps to the last layout
    assert d.activeConfigIndex == 2


def test_down_recalls_an_acknowledged_alarm(wired):
    d, _, _, _, _, alarms, bus = wired
    bus.publish("sensor/coolant_temp", 118.0)        # Corolla alarm at 113 °C
    alarms.tick()
    d.input_action("OK")                             # the driver's OK
    assert alarms.hasAlarms and not alarms.hasWaitingAlarms
    d.input_action("Down")
    assert d.activeConfigIndex == 0                  # layout untouched
    assert alarms.hasWaitingAlarms                    # the alarm is on the bar again
    d.input_action("Down")                           # nothing left to recall: the next layout
    assert d.activeConfigIndex == 1


def test_arrow_keys_in_a_menu_are_menu_keys(dash):
    d, _, _, _, _ = dash
    d._dashboardLevel = LEVEL_SECTION
    d.input_action("Down")
    assert d.activeConfigIndex == 0


def test_left_right_do_nothing_on_the_plain_dash_and_there_is_no_view(dash):
    # ← → do nothing on the live dash: it has no view state.
    d, _, _, _, _ = dash
    d.input_action("Left")
    d.input_action("Right")
    assert d.dashboardLevel == 1
    for name in ("currentView", "set_view", "pitStopSecs", "_stop_detector", "viewChanged"):
        assert not hasattr(d, name), name



def test_corolla_coolant_over_its_limit_raises_an_alarm(dash):
    d, _, sensor_alarms, _, _ = dash
    d._bus.publish("sensor/coolant_temp", 114.0)
    assert any(o.get("sensor_key") == "coolant_temp" for o in sensor_alarms.active())


def test_menu_list_is_the_cars(dash):
    d, _, _, _, _ = dash
    assert len(d.gaugeChannelsWith([])) == 27
    assert d.gaugeChannelsWith(["oil_pressure"])[-1]["available"] is False


def test_qml_list_puts_missing_thresholds_beyond_the_scale(dash):
    d, _, _, _, _ = dash
    rpm = next(c for c in d.gaugeChannelsWith([]) if c["key"] == "rpm")
    assert rpm["warning"] >= 1e8 and rpm["alarm"] >= 1e8          # never trips, no marker
    cool = next(c for c in d.gaugeChannelsWith([]) if c["key"] == "coolant_temp")
    assert (cool["warning"], cool["alarm"]) == (105, 113)
    tyre = d.gaugeChannelsWith(["tire_pressure_fl"])[-1]           # low direction, no limits
    assert tyre["warning"] <= -1e8 and tyre["alarm"] <= -1e8


def test_unknown_saved_channel_is_listed_as_missing_not_dropped(dash):
    d, _, _, _, _ = dash
    e = d.gaugeChannelsWith(["obd_map"])[-1]          # a retired key no description knows
    assert (e["key"], e["name"], e["available"]) == ("obd_map", "obd_map", False)


def test_settings_list_has_no_sentinel(tmp_repo):
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "l.json"))
    reg = ChannelRegistry(car, poll_channels())
    rpm = next(c for c in reg.entries() if c["key"] == "rpm")
    assert rpm["warning"] is None and rpm["alarm"] is None


# ── a module's menu in the layout editor ────────────────────────────────────

def _select_slot(d, section, module):
    d._slotConfigs[section] = {"module": module, "config": {}}
    d._dashboardLevel = LEVEL_SECTION
    d.selectedSection = section


def test_ok_on_a_slot_opens_the_menu_of_a_module_with_channels(dash):
    d = dash[0]
    _select_slot(d, 0, 1)                                   # module 1
    d.handle_button("OK")
    assert d.dashboardLevel == LEVEL_GAUGE_MENU and d.gaugeMenuActive == [True, False, False]


@pytest.mark.parametrize("module", [6, 8])                  # Opony, Mapa
def test_ok_on_a_slot_with_nothing_to_choose_opens_nothing(dash, module):
    d = dash[0]
    _select_slot(d, 0, module)
    d.handle_button("OK")
    assert d.dashboardLevel == LEVEL_SECTION and d.gaugeMenuActive == [False, False, False]


@pytest.mark.parametrize("button, closes", [("OK", True), ("Cancel", True), ("Up", False),
                                            ("Down", False), ("Left", False), ("Right", False)])
def test_only_ok_and_cancel_close_a_module_menu(dash, button, closes):
    d = dash[0]
    _select_slot(d, 1, 3)                                   # Dwa kanały
    d.handle_button("OK")
    seen = []
    d.buttonPressed.connect(seen.append)
    d.handle_button(button)
    assert seen == [button]                                 # the module gets every press
    assert d.gaugeMenuActive[1] is (not closes)
    assert d.dashboardLevel == (LEVEL_SECTION if closes else LEVEL_GAUGE_MENU)

