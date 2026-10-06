from backend.sensors.thresholds import threshold_for

OBD = [{"key": "obd_coolant_temp", "name": "Coolant", "unit": "°C", "min": 40, "max": 130,
        "warning": 105, "alarm": 113, "alarmDirection": "high", "displayName": "Coolant", "sensorIndex": -1, "byKey": True},
       {"key": "obd_map", "name": "MAP", "unit": "kPa", "min": 0, "max": 110,
        "warning": 10**9, "alarm": 10**9, "alarmDirection": "high", "displayName": "MAP", "sensorIndex": -1, "byKey": True}]
PROF = {"oil_pressure": {"displayName": "Oil Pressure", "unit": "bar", "min": 0, "warning": 1.5, "alarm": 0.8, "max": 7, "alarmDirection": "low"},
        "tire_pressure_fl": {"displayName": "Tire FL", "unit": "bar", "min": 1.4, "warning": 1.8, "alarm": 1.6, "max": 2.8,
                             "alarmDirection": "low", "warningHi": 2.4, "alarmHi": 2.6}}

def test_registry_low_direction():
    t = threshold_for("oil_pressure", PROF, OBD)
    assert t["direction"] == "low" and t["warning"] == 1.5 and t["alarm"] == 0.8 and t["warningHi"] is None

def test_obd_sentinel_becomes_none():
    t = threshold_for("obd_map", PROF, OBD)
    assert t["warning"] is None and t["alarm"] is None and t["min"] == 0 and t["max"] == 110

def test_obd_real_thresholds():
    assert threshold_for("obd_coolant_temp", PROF, OBD)["alarm"] == 113

def test_two_sided_tpms():
    t = threshold_for("tire_pressure_fl", PROF, OBD)
    assert (t["warning"], t["alarm"], t["warningHi"], t["alarmHi"]) == (1.8, 1.6, 2.4, 2.6)

def test_unknown_key():
    assert threshold_for("nope", PROF, OBD) is None

def test_defaults_have_two_sided_tpms():
    from backend.sensors.sensor_profiles import DEFAULT_SENSOR_PROFILES as D
    for pos in ("fl", "fr", "rl", "rr"):
        p = D[f"tire_pressure_{pos}"]
        assert p["warningHi"] == 2.4 and p["alarmHi"] == 2.6

def test_load_fills_missing_fields_from_defaults(tmp_repo):
    import json
    from backend.sensors.sensor_profiles import DEFAULT_SENSOR_PROFILES, load_sensor_profiles
    old = {k: {kk: vv for kk, vv in v.items() if kk not in ("warningHi", "alarmHi")} for k, v in DEFAULT_SENSOR_PROFILES.items()}
    (tmp_repo / "sensor_profiles.json").write_text(json.dumps(old))
    assert load_sensor_profiles()["tire_pressure_rr"]["alarmHi"] == 2.6
