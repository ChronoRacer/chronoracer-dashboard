# tests/test_source_channels.py
import shutil
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import ToyotaPollService, poll_channels
from backend.data_sources.tpms_service import TPMSService
from backend.data_sources.sim_sensor_service import SimSensorService
from backend.data_sources.racebox_service import RaceBoxService
from backend.data_sources.can_service import CANService
from backend.channels.definitions import BY_KEY

def test_toyota_announces_its_poll_tables_all_described():
    ch = ToyotaPollService(TelemetryBus(), "").channels()
    assert ch == poll_channels() and {"fuel_litres", "steering_angle", "coolant_temp"} <= ch
    assert ch <= set(BY_KEY)

def test_tpms_only_with_rtl433(monkeypatch):
    svc = TPMSService(TelemetryBus(), [], {})
    monkeypatch.setattr(shutil, "which", lambda n: None)
    assert svc.channels() == set()
    monkeypatch.setattr(shutil, "which", lambda n: "/usr/bin/rtl_433")
    assert svc.channels() == {"tire_pressure_fl", "tire_pressure_fr", "tire_pressure_rl", "tire_pressure_rr"}

def test_sim_racebox_can():
    assert SimSensorService(TelemetryBus()).channels() == {"simulated_temp"}
    assert "gps_speed" in RaceBoxService(TelemetryBus()).channels()
    assert CANService(TelemetryBus(), "can_nope", 500000).channels() == set()
