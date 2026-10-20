from backend.data_bus.telemetry_bus import TelemetryBus
from backend.viewmodels.gps import GpsViewModel


def _pump(qapp):
    for _ in range(3):
        qapp.processEvents()


def test_position_from_the_bus(qapp):
    bus = TelemetryBus()
    vm = GpsViewModel(bus)
    bus.publish("sensor/gps_latitude", 52.1)
    bus.publish("sensor/gps_longitude", 21.0)
    _pump(qapp)
    assert (vm.currentLat, vm.currentLon) == (52.1, 21.0)


def test_lap_completed_updates_the_lap_display(qapp):
    bus = TelemetryBus()
    vm = GpsViewModel(bus)
    bus.publish("event/lap_completed", {"lap_num": 1, "lap_time": 61.0, "best_lap_time": 61.0})
    _pump(qapp)
    assert (vm.lapCount, vm.lastLapTime, vm.bestLapTime) == (1, 61.0, 61.0)
    assert vm.gpsLapTimes[0]["lap_num"] == 1


def test_race_started_resets_the_lap_display(qapp):
    bus = TelemetryBus()
    vm = GpsViewModel(bus)
    bus.publish("event/lap_completed", {"lap_num": 3, "lap_time": 61.0})
    _pump(qapp)
    bus.publish("event/race_started", {"source": "pitwall"})
    _pump(qapp)
    assert (vm.lapCount, vm.gpsLapTimes) == (0, [])
