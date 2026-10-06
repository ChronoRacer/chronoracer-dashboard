"""
The real Dashboard wired to the real ControlCenter, offscreen: keyboard layout
keys, pit-wall layout commands from another thread, the guards, and the
overlay handler main() registers. No hardware, no QML window.
"""
import threading

import pytest

import main
from backend.controls.controls import build_control_center
from backend.sensors.sensor_profiles import load_sensor_profiles
from backend.dash.chart_service import ChartDataService
from backend.dash.driver_manager import DriverManager
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus


@pytest.fixture
def dash(qapp, tmp_repo):
    bus = TelemetryBus()
    overlay = OverlayManager(bus, load_sensor_profiles())
    dm = DriverManager(bus)
    slots = dm.get_slot_configs()
    dm.add_config(None, "Silnik", slots)
    dm.add_config(None, "Dynamika", slots)
    dm.set_active_config(None, 0)                # add_config makes the new one active
    d = main.Dashboard(bus, StateStore(bus), overlay, dm, ChartDataService(bus))
    controls = build_control_center(bus, overlay.push_flag)
    d.set_controls(controls)
    applied = []
    bus.subscribe("control/applied", lambda t, data: applied.append(data))
    return d, controls, overlay, applied, qapp


def test_keyboard_layout_key_applies_at_once_and_reports_the_real_layout(dash):
    d, controls, _, applied, _ = dash
    assert d.activeConfigIndex == 0 and len(d.driverConfigs) == 3
    d.input_action("config:+1")
    # applied synchronously on the GUI thread: a key queued right after it can't overtake it
    assert d.activeConfigIndex == 1
    assert applied[-1]["name"] == "layout" and applied[-1]["source"] == "local"
    assert applied[-1]["value"] == {"index": 1, "name": "Silnik"}
    d.input_action("config:-1")
    d.input_action("config:-1")                      # wraps to the last layout
    assert d.activeConfigIndex == 2


def test_direct_layout_key_beyond_the_profile_is_ignored(dash):
    d, _, _, applied, _ = dash
    d.input_action("config:4")                       # only 3 layouts
    assert d.activeConfigIndex == 0
    assert not [a for a in applied if a["name"] == "layout"]


def test_remote_layout_from_the_network_thread_is_queued_to_the_gui(dash):
    d, controls, _, applied, app = dash
    results = []
    t = threading.Thread(target=lambda: results.append(controls.apply("layout", 2, source="remote")))
    t.start()
    t.join()
    assert results[0].ok
    assert d.activeConfigIndex == 0                  # not yet: queued for the GUI thread
    app.processEvents()
    assert d.activeConfigIndex == 2
    assert applied[-1] == {**applied[-1], "name": "layout", "source": "remote",
                           "value": {"index": 2, "name": "Dynamika"}}


def test_layout_refused_while_a_menu_is_open(dash):
    d, controls, _, applied, app = dash
    d._dashboardLevel = main.LEVEL_SECTION
    r = controls.apply("layout", 1, source="remote")
    assert (r.ok, r.reason) == (False, "busy")
    d.input_action("config:+1")                      # the keyboard path refuses too
    app.processEvents()
    assert d.activeConfigIndex == 0 and applied == []


def test_layout_index_past_the_profile_is_invalid(dash):
    d, controls, _, _, _ = dash
    assert controls.apply("layout", 3, source="remote").reason == "invalid"


def test_driver_profile_must_exist(dash):
    d, controls, _, _, _ = dash
    assert controls.apply("driver_profile", "Nobody", source="remote").reason == "invalid"
    assert controls.apply("profile", "Default", source="remote").ok


def test_overlay_handler_shows_driver_messages(dash):
    _, controls, overlay, _, _ = dash
    assert controls.apply("flag", "red", source="remote").ok
    top = overlay.get_top_flag()
    assert top and top["flag_type"] == "red"


def test_arrow_keys_step_layouts_on_the_plain_dash(dash):
    d, _, _, applied, _ = dash
    d.input_action("Down")
    assert d.activeConfigIndex == 1
    d.input_action("Up")
    d.input_action("Up")                             # wraps to the last layout
    assert d.activeConfigIndex == 2


def test_down_still_recalls_an_acknowledged_warning(dash):
    d, _, _, _, _ = dash
    d._warningAcknowledged = True
    d._activeWarnings = [{"key": "obd_coolant_temp"}]
    d.input_action("Down")
    assert d.activeConfigIndex == 0                  # layout untouched
    assert d._warningAcknowledged is False           # warning shown again


def test_arrow_keys_in_a_menu_are_menu_keys(dash):
    d, _, _, _, _ = dash
    d._dashboardLevel = main.LEVEL_SECTION
    d.input_action("Down")
    assert d.activeConfigIndex == 0


def test_left_right_do_nothing_without_the_console(dash, monkeypatch):
    d, controls, _, _, _ = dash
    monkeypatch.setattr(main.config, "CONSOLE_UI", False)
    d.input_action("Left")
    d.input_action("Right")
    assert d.currentView == "overview"               # OK still opens the slot menu
    r = controls.apply("view", "pit", source="remote")
    assert (r.ok, r.reason) == (False, "unavailable")


def test_left_right_switch_views_with_the_console(dash, monkeypatch):
    d, controls, _, _, _ = dash
    monkeypatch.setattr(main.config, "CONSOLE_UI", True)
    d.input_action("Right")
    assert d.currentView != "overview"
    assert controls.apply("view", "pit", source="remote").ok

