import pytest
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.stint.timers import RaceTimer, StintTimer
from backend.viewmodels.race_info import RaceInfoViewModel

def _vm(tmp_path, **kw):
    bus = TelemetryBus()
    return bus, RaceInfoViewModel(RaceTimer(bus), StintTimer(bus), bus, state_dir=str(tmp_path), **kw)

def test_race_config_is_written_in_the_state_dir(qapp, tmp_path):
    _, vm = _vm(tmp_path)
    vm.setRaceRemaining(100.0)
    assert (tmp_path / "race_config.json").exists()

def test_fuel_lap_average_leaves_uncertain_laps_out(qapp, tmp_path):
    laps = [{"lap_num": 4, "lap_time": 121.0, "certain": False}, {"lap_num": 3, "lap_time": 61.0},
            {"lap_num": 2, "lap_time": 59.0, "certain": True}, {"lap_num": 1, "lap_time": 60.0}]
    _, vm = _vm(tmp_path, lap_times=lambda: laps)
    assert vm._avg_lap_secs() == pytest.approx(60.0)

def test_race_position_from_the_bus_reaches_the_property(qapp, tmp_path):
    bus, vm = _vm(tmp_path)
    bus.publish("event/race_position", {"position": 3})
    for _ in range(3): qapp.processEvents()
    assert vm.positionInClass == 3
