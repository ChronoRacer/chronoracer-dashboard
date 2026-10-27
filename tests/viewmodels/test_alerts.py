import pathlib
import time
import pytest
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.dash.chart_service import ChartDataService
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.viewmodels.alerts import AlertsViewModel

REPO = pathlib.Path(__file__).resolve().parents[2]

@pytest.fixture
def alerts(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay = OverlayManager(bus, registry.thresholds())
    published = []
    vm = AlertsViewModel(bus, StateStore(bus), overlay, ChartDataService(bus), registry,
                         request_display_publish=lambda: published.append(1))
    return bus, vm, overlay, published, qapp

def test_ack_pending_with_an_alarm(alerts):
    bus, vm, _, _, _ = alerts
    assert not vm.ack_pending()
    bus.publish("sensor/coolant_temp", 118.0)        # Corolla alarm at 113 °C
    vm.tick()
    assert vm.ack_pending()
    assert vm.consume_button("OK") is True
    assert not vm.ack_pending()

def test_a_plain_button_is_not_consumed(alerts):
    _, vm, _, _, _ = alerts
    assert vm.consume_button("OK") is False and vm.consume_button("Left") is False

def test_expired_overlay_takeover_is_still_dismissed_by_ok(alerts):
    _, vm, _, _, _ = alerts
    vm._inbox.add_incoming("t1", "pit", "Box")       # inbox entry, no overlay (expired)
    assert vm.hasFlagOverlay is False and vm.takeoverState["state"] == "pending"
    assert vm.consume_button("OK") is True
    assert vm.takeoverState["state"] == "acked"

def test_race_clear_from_the_pit_wall_clears_the_inbox(alerts):
    bus, vm, _, _, qapp = alerts
    vm._inbox.add_incoming("t1", "pit", "Box")
    bus.publish("event/inbox_clear", {})
    for _ in range(3): qapp.processEvents()
    assert vm.inbox == []

def test_stop_checklist_lists_pit_messages_before_the_stop(alerts):
    _, vm, _, _, _ = alerts
    vm._inbox.add_incoming("t1", "pit", "Box")
    vm.post_driver_message("Problem")
    assert vm.stopChecklist == []
    vm.stop_entered()
    assert [e["text"] for e in vm.stopChecklist] == ["Box"]

def test_alert_changes_ask_the_dash_to_republish(alerts):
    _, vm, overlay, published, _ = alerts
    vm.tick()                                        # verdict settles at calm: nothing to republish
    assert published == []
    vm._verdict_last_ts = time.time()                # verdict "just ran": the tick below stays inside its 0.5 s
    overlay.push_flag("pit", "Box now", source="admin")
    vm.tick()                                        # the verdict waits out its 0.5 s
    assert published == [1]


def test_inbox_file_path_can_be_given(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    p = tmp_repo / "state" / "inbox.json"
    p.parent.mkdir()
    vm = AlertsViewModel(bus, StateStore(bus), OverlayManager(bus, registry.thresholds()),
                         ChartDataService(bus), registry, inbox_path=str(p))
    vm._inbox.add_incoming("f1", "pit", "Box", ts=1.0)
    assert p.is_file()
    assert not (tmp_repo / "inbox.json").exists()
