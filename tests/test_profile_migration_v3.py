# tests/test_profile_migration_v3.py
import json
from backend.dash import driver_manager as dmod
from backend.data_bus.telemetry_bus import TelemetryBus

def test_v2_keys_become_v3_names_with_backup(tmp_repo):
    v2 = {"version": 2, "activeProfile": "Corolla", "profiles": {"Corolla": {"activeConfig": 0, "configs": [
        {"name": "Jazda", "slots": [
            {"module": 1, "config": {"sensorKey": "obd_rpm"}},
            {"module": 4, "config": {"sensors": ["oil_pressure", "water_temperature", "obd_oil_temp", "ambient_temperature"]}},
            {"module": 3, "config": {"sensorKeyA": "obd_vehicle_speed", "sensorKeyB": "fuel_litres"}}]}]}}}
    (tmp_repo / "driver_profiles.json").write_text(json.dumps(v2))
    dm = dmod.DriverManager(TelemetryBus())
    slots = dm.get_slot_configs()
    assert slots[0]["config"]["sensorKey"] == "rpm"
    assert slots[1]["config"]["sensors"] == ["oil_pressure", "coolant_temp", "oil_temp", "ambient_temp"]
    assert (slots[2]["config"]["sensorKeyA"], slots[2]["config"]["sensorKeyB"]) == ("speed", "fuel_litres")
    assert json.loads((tmp_repo / "driver_profiles.json").read_text())["version"] == 3
    assert json.loads((tmp_repo / dmod.DRIVER_PROFILES_BACKUP_V3_FILE).read_text())["version"] == 2
