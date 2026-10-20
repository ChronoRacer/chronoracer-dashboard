"""
The real DashViewModel wired to the real ControlCenter, offscreen: keyboard layout
keys, pit-wall layout commands from another thread, the guards, and the
overlay handler main() registers. No hardware, no QML window.
"""
import threading

import pytest

from backend.controls.controls import build_control_center
import pathlib

from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.data_sources.toyota_poll_service import poll_channels
from backend.dash.chart_service import ChartDataService
from backend.dash.driver_manager import DriverManager
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.viewmodels.alerts import AlertsViewModel
from backend.viewmodels.dash import DashViewModel
from backend.viewmodels.levels import LEVEL_SECTION

REPO = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture
def wired(qapp, tmp_repo):
    """The dash and its alerts, wired to each other the way main() does it."""
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO),
                       limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay = OverlayManager(bus, registry.thresholds())
    dm = DriverManager(bus)
    slots = dm.get_slot_configs()
    dm.add_config(None, "Silnik", slots)
    dm.add_config(None, "Dynamika", slots)
    dm.set_active_config(None, 0)                # add_config makes the new one active
    store, charts = StateStore(bus), ChartDataService(bus)
    alerts = AlertsViewModel(bus, store, overlay, charts, registry,
                             dashboard_level=lambda: d.dashboardLevel,
                             active_profile=lambda: d.activeProfileName,
                             request_display_publish=lambda: d._schedule_display_publish())
    d = DashViewModel(bus, store, overlay, dm, charts, registry=registry,
                      consume_button=alerts.consume_button,
                      recall_warning_pending=alerts.recall_warning_pending,
                      recall_warning=alerts.recall_warning,
                      alerts_snapshot=alerts.snapshot,
                      on_stop_entered=alerts.stop_entered)
    controls = build_control_center(bus, overlay.push_flag)
    d.set_controls(controls)
    applied = []
    bus.subscribe("control/applied", lambda t, data: applied.append(data))
    return d, controls, overlay, applied, qapp, alerts, bus


@pytest.fixture
def dash(wired):
    return wired[:5]


@pytest.fixture
def alerts(wired):
    return wired[5]


@pytest.fixture
def dash_alerts(wired):
    """(DashViewModel, AlertsViewModel, bus, qapp) for the end-to-end seam test."""
    d, _, _, _, qapp, alerts, bus = wired
    return d, alerts, bus, qapp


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
    d._dashboardLevel = LEVEL_SECTION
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


def test_down_still_recalls_an_acknowledged_warning(dash, alerts):
    d, _, _, _, _ = dash
    alerts._warningAcknowledged = True
    alerts._activeWarnings = [{"key": "coolant_temp"}]
    d.input_action("Down")
    assert d.activeConfigIndex == 0                  # layout untouched
    assert alerts._warningAcknowledged is False      # warning shown again


def test_arrow_keys_in_a_menu_are_menu_keys(dash):
    d, _, _, _, _ = dash
    d._dashboardLevel = LEVEL_SECTION
    d.input_action("Down")
    assert d.activeConfigIndex == 0


def test_left_right_and_the_view_control_do_nothing_without_the_console(dash):
    # Views belong to the archived console UI (archive/console/); nothing on
    # screen would show one, so the dash ignores ← → and refuses `view`.
    d, controls, _, _, _ = dash
    d.input_action("Left")
    d.input_action("Right")
    assert d.currentView == "overview"               # OK still opens the slot menu
    r = controls.apply("view", "pit", source="remote")
    assert (r.ok, r.reason) == (False, "unavailable")



def test_limit_for_an_unknown_channel_is_invalid(dash):
    _, controls, _, _, _ = dash
    r = controls.apply("limit", {"key": "nope", "warning": 1, "alarm": 2}, source="remote")
    assert (r.ok, r.reason) == (False, "invalid")


def test_remote_limit_reaches_the_dash_on_the_gui_thread(dash):
    d, controls, _, _, app = dash
    t = threading.Thread(target=lambda: controls.apply(
        "limit", {"key": "coolant_temp", "warning": 100, "alarm": 110}, source="remote"))
    t.start(); t.join()
    app.processEvents()
    assert d.thresholdFor("coolant_temp")["alarm"] == 110


def test_corolla_coolant_over_its_limit_raises_an_alarm(dash):
    d, _, overlay, _, _ = dash
    d._bus.publish("sensor/coolant_temp", 114.0)
    assert any(o["type"] == "CRITICAL_ALARM" and o.get("sensor_key") == "coolant_temp"
               for o in overlay.get_active_overlays())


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


def test_remote_button_acks_an_alarm_and_reports_done(dash_alerts):
    d, alerts, bus, qapp = dash_alerts      # fixtura zwraca (DashViewModel, AlertsViewModel, bus, qapp)
    done = []
    bus.subscribe("event/button_done", lambda t, data: done.append(data))
    bus.publish("sensor/coolant_temp", 118.0)
    alerts.tick()
    assert alerts.ack_pending()
    d.handle_remote_button("OK", "c1")
    assert not alerts.ack_pending()
    assert done and done[0]["id"] == "c1" and "seqBefore" in done[0] and "seq" in done[0]


# Important 1 (review of the car-channels branch, 2026-10-06) — the settings
# screen gets real (null) limits, not the gauge sentinel
def test_settings_list_has_no_sentinel(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "l.json"))
    reg = ChannelRegistry(car, poll_channels())
    d = DashViewModel(bus, StateStore(bus), OverlayManager(bus, reg.thresholds()), DriverManager(bus),
                      ChartDataService(bus), registry=reg)
    rpm = next(c for c in d.limitChannels() if c["key"] == "rpm")
    assert rpm["warning"] is None and rpm["alarm"] is None
