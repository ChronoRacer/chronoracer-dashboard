"""ConnectivityViewModel: the Wi-Fi name and bars (probed off the GUI thread)
and the Chronoracer link dot (KafkaTelemetryService.link_state())."""
import threading
import time

from backend.viewmodels.connectivity import ConnectivityViewModel


def _pump(qapp, until, timeout_s=3.0):
    t0 = time.monotonic()
    while not until() and time.monotonic() - t0 < timeout_s:
        qapp.processEvents()
        time.sleep(0.01)
    qapp.processEvents()


def test_probe_runs_off_the_gui_thread(qapp):
    seen = []

    def probe():
        seen.append(threading.current_thread())
        return "PitWall", 3

    c = ConnectivityViewModel(probe=probe, probe_interval_s=0.01)
    c.start()
    try:
        _pump(qapp, lambda: c.networkName == "PitWall")
    finally:
        c.stop()
    assert c.networkName == "PitWall" and c.signalStrength == 3
    assert seen and all(t is not threading.main_thread() for t in seen)


def test_a_failing_probe_means_no_network(qapp):
    def probe():
        raise RuntimeError("iwgetid hung")

    c = ConnectivityViewModel(probe=probe, probe_interval_s=0.01)
    c._on_probed("Old", 2)
    c.start()
    try:
        _pump(qapp, lambda: c.networkName == "")
    finally:
        c.stop()
    assert (c.networkName, c.signalStrength) == ("", 0)


def test_server_dot_follows_the_kafka_producer(qapp):
    """The serverConnected dot comes from KafkaTelemetryService.link_state();
    with no producer it is off."""
    c = ConnectivityViewModel(probe=lambda: ("", 0))
    c.set_kafka_service(None)
    c.refresh_link()
    assert c.serverConnected is False

    class Kafka:
        def __init__(self): self.state = {"running": True, "healthy": True, "batches": 7, "readings": 50,
                                          "skipped": 0, "dropped": 0, "delivery_errors": 0}
        def link_state(self): return dict(self.state)

    k = Kafka()
    c.set_kafka_service(k)
    c.refresh_link()
    assert c.serverConnected is True
    k.state.update(healthy=False, delivery_errors=2)
    c.refresh_link()
    assert c.serverConnected is False


def test_the_dash_no_longer_owns_network_or_link_state(qapp, tmp_repo):
    from backend.dash.chart_service import ChartDataService
    from backend.dash.driver_manager import DriverManager
    from backend.dash.overlay_manager import OverlayManager
    from backend.data_bus.state_store import StateStore
    from backend.data_bus.telemetry_bus import TelemetryBus
    from backend.viewmodels.dash import DashViewModel
    bus = TelemetryBus()
    d = DashViewModel(bus, StateStore(bus), OverlayManager(bus, {}), DriverManager(bus), ChartDataService(bus))
    for name in ("signalStrength", "serverConnected", "networkName", "update_network_status",
                 "set_kafka_service", "_refresh_link", "linkTimer", "networkTimer"):
        assert not hasattr(d, name), name
