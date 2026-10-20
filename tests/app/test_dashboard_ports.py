"""
The menu's ports over the real DashViewModel (offscreen, no QML window): a mode
only switches layouts, the layout editor may edit, alarms still get their
OK, and layouts/profiles/limits/messages go through the same code the old
screens used.
"""
import json
import pathlib

import pytest

from backend.app.dashboard_ports import (DashboardDashPort, DashboardMessagesPort, DriverLayoutsPort,
                                        DriverProfilesPort, RegistryLimitsPort)
from backend.app.status import AppStatus
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.controls.controls import build_control_center
from backend.dash.chart_service import ChartDataService
from backend.dash.driver_manager import MAX_CONFIGS, DriverManager
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.gps.sample import GpsSample
from backend.viewmodels.alerts import AlertsViewModel
from backend.viewmodels.dash import DashViewModel
from backend.viewmodels.levels import LEVEL_NORMAL


@pytest.fixture
def app(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(pathlib.Path(__file__).resolve().parents[2]),
                       limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay = OverlayManager(bus, registry.thresholds())
    dm = DriverManager(bus)
    dm.add_config(None, "Silnik", dm.get_slot_configs())
    dm.set_active_config(None, 0)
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
    return {"bus": bus, "d": d, "alerts": alerts, "dm": dm, "registry": registry, "controls": controls,
            "overlay": overlay, "dir": tmp_repo}


def test_mode_dash_only_switches_layouts(app):
    d = app["d"]
    port = DashboardDashPort(d, app["alerts"])
    port.set_editable(False)
    port.send("OK")                                  # no slot selection in a drive
    assert port.level() == "rest" and d.dashboardLevel == LEVEL_NORMAL
    port.send("Down")
    assert d.activeConfigIndex == 1
    port.send("config:0")
    assert d.activeConfigIndex == 0
    port.send("Menu")                                # the old settings overlay never opens
    assert d.dashboardLevel == LEVEL_NORMAL


def test_layout_editor_may_edit_and_leaving_resets(app):
    d = app["d"]
    port = DashboardDashPort(d, app["alerts"])
    port.set_editable(True)
    port.send("OK")
    assert port.level() == "section"
    port.set_editable(False)                         # e.g. editor left without Cancel
    assert port.level() == "rest" and d.selectedSection == -1


def test_remote_buttons_go_through_the_router(app):
    d = app["d"]
    routed = []
    d.set_remote_router(routed.append)
    d.handle_remote_button("Down", "")
    assert routed == ["Down"]


def test_layouts_port_add_rename_delete(app):
    d, dm = app["d"], app["dm"]
    layouts = DriverLayoutsPort(d, dm)
    assert [l.name for l in layouts.layouts()] == ["Default", "Silnik"]
    assert all(len(l.modules) == 3 for l in layouts.layouts())
    assert layouts.add("Silnik") == "Układ o tej nazwie już istnieje"
    assert layouts.add("Tor") is None
    assert layouts.active_index() == 2 and d.activeConfigIndex == 2
    assert layouts.rename(2, "default") == "Układ o tej nazwie już istnieje"
    assert layouts.rename(2, "Wyścig") is None
    saved = json.loads((app["dir"] / "driver_profiles.json").read_text())
    names = [c["name"] for c in saved["profiles"][dm.active_driver]["configs"]]
    assert names == ["Default", "Silnik", "Wyścig"]
    assert layouts.delete(0) is None
    assert layouts.delete(0) is None
    assert layouts.delete(0) == "To jedyny układ — nie można go usunąć"


def test_layouts_port_respects_the_maximum(app):
    layouts = DriverLayoutsPort(app["d"], app["dm"])
    for i in range(MAX_CONFIGS - 2):
        assert layouts.add(f"U{i}") is None
    assert "Najwyżej" in layouts.add("jeszcze jeden")


def test_profiles_port(app):
    d, dm = app["d"], app["dm"]
    profiles = DriverProfilesPort(d, dm)
    active = profiles.active()
    assert profiles.create(active) == "Profil o tej nazwie już istnieje"
    assert profiles.create("Ola") is None and "Ola" in profiles.profiles()
    assert profiles.delete(active) == "Nie można usunąć aktywnego profilu"
    profiles.activate("Ola")
    assert profiles.active() == "Ola"
    assert profiles.delete(active) in (None, "Profilu Default nie można usunąć")


def test_limits_port_goes_through_the_limit_control(app):
    port = RegistryLimitsPort(app["registry"], app["controls"])
    coolant = next(c for c in port.channels() if c.key == "coolant_temp")
    assert (coolant.warning, coolant.alarm, coolant.direction) == (105, 113, "high")
    assert port.apply("coolant_temp", 110.0, 108.0) == "Ostrzeżenie musi być niżej niż alarm"
    applied = []
    app["bus"].subscribe("control/applied", lambda t, data: applied.append(data))
    assert port.apply("coolant_temp", 100.0, None) is None
    assert applied and applied[-1]["name"] == "limit"
    assert port.apply("nope", 1.0, 2.0) == "Nieznany kanał"


def test_messages_port_posts_without_touching_levels(app):
    d, bus = app["d"], app["bus"]
    sent = []
    bus.subscribe("event/driver_message", lambda t, data: sent.append(data["message"]))
    port = DashboardMessagesPort(app["alerts"])
    port.send(port.presets()[0])
    assert sent == ["Fuel low box soon"] and d.dashboardLevel == LEVEL_NORMAL


def test_app_status():
    now = [1000.0]
    sample = GpsSample(1.0, 52.4, 16.8, True, sats=14)
    owners = {"rpm": "toyota_poll", "speed": "toyota_poll", "gps_sats": "racebox"}
    stamps = {"rpm": 998.0, "gps_sats": 999.0}
    status = AppStatus("Toyota Corolla", lambda: sample, lambda: stamps, owners,
                       lambda: [{"name": "Temp. płynu", "value": 114.0}], clock=lambda: now[0])
    assert status.status() == {"car": "Toyota Corolla", "gpsFix": True, "gpsSats": 14, "obd": True,
                               "sources": {"toyota_poll": True, "racebox": True},
                               "alarm": "Temp. płynu: 114"}
    now[0] = 1004.5                                  # rpm 6.5 s old, GPS 5.5 s
    assert status.status()["sources"] == {"toyota_poll": False, "racebox": False}
    assert status.status()["obd"] is False and status.status()["gpsFix"] is False


def test_a_gps_that_went_quiet_shows_no_fix():
    """The RaceBox link dropped: its last sample still says 'fix, 14 sat.',
    but nothing has come for longer than FRESH_SECS."""
    sample = GpsSample(1.0, 52.4, 16.8, True, sats=14)
    status = AppStatus("C", lambda: sample, lambda: {"gps_sats": 990.0, "rpm": 999.0},
                       {"gps_sats": "racebox", "rpm": "toyota_poll"}, lambda: [], clock=lambda: 1000.0)
    assert (status.status()["gpsFix"], status.status()["gpsSats"]) == (False, 0)
    assert status.status()["obd"] is True


def test_with_several_car_sources_each_answers_for_itself():
    status = AppStatus("MX-5", lambda: None, lambda: {"rpm": 999.0},
                       {"rpm": "mx5_can_sniff", "oil_pressure": "analog_addons", "tire_fl": "tpms_rtl433"},
                       lambda: [], clock=lambda: 1000.0)
    assert status.status()["sources"] == {"mx5_can_sniff": True, "analog_addons": False, "tpms_rtl433": False}


def test_server_dot_follows_the_kafka_producer(app):
    """The dash's serverConnected dot comes from KafkaTelemetryService.link_state();
    with no producer it is off."""
    d = app["d"]
    d.set_kafka_service(None)
    d._refresh_link()
    assert d.serverConnected is False

    class Kafka:
        def __init__(self): self.state = {"running": True, "healthy": True, "batches": 7, "readings": 50,
                                          "skipped": 0, "dropped": 0, "delivery_errors": 0}
        def link_state(self): return dict(self.state)

    k = Kafka()
    d.set_kafka_service(k)
    d._refresh_link()
    assert d.serverConnected is True
    k.state.update(healthy=False, delivery_errors=2)
    d._refresh_link()
    assert d.serverConnected is False
