import json


def test_save_is_atomic_no_tmp_left_and_parses(tmp_repo):
    from backend.sensors.sensor_profiles import save_sensor_profiles, PROFILE_FILE, DEFAULT_SENSOR_PROFILES
    save_sensor_profiles(DEFAULT_SENSOR_PROFILES)
    assert not (tmp_repo / (PROFILE_FILE + ".tmp")).exists()
    data = json.loads((tmp_repo / PROFILE_FILE).read_text())
    assert data == DEFAULT_SENSOR_PROFILES


def test_load_merges_new_fields_atomically(tmp_repo):
    from backend.sensors.sensor_profiles import save_sensor_profiles, load_sensor_profiles, PROFILE_FILE
    # A pre-existing file missing warningHi/alarmHi (as the live file is,
    # per I4) triggers the field-merge rewrite path in load_sensor_profiles.
    stale = {"oil_temperature": {"name": "oil_temperature", "displayName": "Oil Temperature",
                                  "sensorIndex": 0, "unit": "°C", "min": 50, "warning": 100,
                                  "alarm": 110, "max": 130, "alarmDirection": "high"}}
    save_sensor_profiles(stale)
    profiles = load_sensor_profiles()
    assert "tire_pressure_fl" in profiles  # missing default entries merged in
    assert not (tmp_repo / (PROFILE_FILE + ".tmp")).exists()
    reloaded = json.loads((tmp_repo / PROFILE_FILE).read_text())
    assert reloaded == profiles
