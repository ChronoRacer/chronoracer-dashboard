from backend.data_bus.telemetry_bus import TelemetryBus
from backend.dash.viewmodels.gps import GpsViewModel


def _pump(qapp):
    for _ in range(3):
        qapp.processEvents()


def test_position_from_the_bus(qapp):
    bus = TelemetryBus()
    vm = GpsViewModel(bus)
    bus.publish("sensor/gps_lat", 52.1)
    bus.publish("sensor/gps_longitude", 21.0)
    _pump(qapp)
    assert (vm.currentLat, vm.currentLon) == (52.1, 21.0)


def test_fix_from_the_bus(qapp):
    bus = TelemetryBus()
    vm = GpsViewModel(bus)
    assert vm.gpsFix is False
    bus.publish("event/gps_fix", {"fix": True, "quality": 2, "sats": 9, "hdop": 0.9})
    _pump(qapp)
    assert vm.gpsFix is True
    bus.publish("event/gps_fix", {"fix": False, "quality": 0, "sats": 3, "hdop": 9.9})
    _pump(qapp)
    assert vm.gpsFix is False


