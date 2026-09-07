import json
import os

DEFAULT_SENSOR_PROFILES = {
    "oil_temperature": {
        "name": "oil_temperature",
        "displayName": "Oil Temperature",
        "sensorIndex": 0,
        "unit": "\u00b0C",
        "min": 50,
        "warning": 100,
        "alarm": 110,
        "max": 130,
        "alarmDirection": "high"
    },
    "water_temperature": {
        "name": "water_temperature",
        "displayName": "Water Temperature",
        "sensorIndex": 1,
        "unit": "\u00b0C",
        "min": 50,
        "warning": 95,
        "alarm": 100,
        "max": 110,
        "alarmDirection": "high"
    },
    "oil_pressure": {
        "name": "oil_pressure",
        "displayName": "Oil Pressure",
        "sensorIndex": 2,
        "unit": "bar",
        "min": 0,
        "warning": 2.0,
        "alarm": 1.5,
        "max": 7.0,
        "alarmDirection": "low"
    },
    "brake_temp_fl": {
        "name": "brake_temp_fl",
        "displayName": "Brake Temp FL",
        "sensorIndex": 3,
        "unit": "\u00b0C",
        "min": 0,
        "warning": 200,
        "alarm": 280,
        "max": 400,
        "alarmDirection": "high"
    },
    "brake_temp_fr": {
        "name": "brake_temp_fr",
        "displayName": "Brake Temp FR",
        "sensorIndex": 4,
        "unit": "\u00b0C",
        "min": 0,
        "warning": 200,
        "alarm": 280,
        "max": 400,
        "alarmDirection": "high"
    },
    "brake_temp_rl": {
        "name": "brake_temp_rl",
        "displayName": "Brake Temp RL",
        "sensorIndex": 5,
        "unit": "\u00b0C",
        "min": 0,
        "warning": 200,
        "alarm": 280,
        "max": 400,
        "alarmDirection": "high"
    },
    "brake_temp_rr": {
        "name": "brake_temp_rr",
        "displayName": "Brake Temp RR",
        "sensorIndex": 6,
        "unit": "\u00b0C",
        "min": 0,
        "warning": 200,
        "alarm": 280,
        "max": 400,
        "alarmDirection": "high"
    },
    "tire_pressure_fl": {
        "name": "tire_pressure_fl",
        "displayName": "Tire Pressure FL",
        "sensorIndex": 7,
        "unit": "bar",
        "min": 1.0,
        "warning": 1.8,
        "alarm": 1.5,
        "max": 3.0,
        "alarmDirection": "low",
        "warningHi": 2.4,
        "alarmHi": 2.6
    },
    "tire_pressure_fr": {
        "name": "tire_pressure_fr",
        "displayName": "Tire Pressure FR",
        "sensorIndex": 8,
        "unit": "bar",
        "min": 1.0,
        "warning": 1.8,
        "alarm": 1.5,
        "max": 3.0,
        "alarmDirection": "low",
        "warningHi": 2.4,
        "alarmHi": 2.6
    },
    "tire_pressure_rl": {
        "name": "tire_pressure_rl",
        "displayName": "Tire Pressure RL",
        "sensorIndex": 9,
        "unit": "bar",
        "min": 1.0,
        "warning": 1.7,
        "alarm": 1.4,
        "max": 3.0,
        "alarmDirection": "low",
        "warningHi": 2.4,
        "alarmHi": 2.6
    },
    "tire_pressure_rr": {
        "name": "tire_pressure_rr",
        "displayName": "Tire Pressure RR",
        "sensorIndex": 10,
        "unit": "bar",
        "min": 1.0,
        "warning": 1.7,
        "alarm": 1.4,
        "max": 3.0,
        "alarmDirection": "low",
        "warningHi": 2.4,
        "alarmHi": 2.6
    },
    "ambient_temperature": {
        "name": "ambient_temperature",
        "displayName": "Ambient Temperature",
        "sensorIndex": 11,
        "unit": "\u00b0C",
        "min": -40,
        "warning": 35,
        "alarm": 40,
        "max": 85,
        "alarmDirection": "high"
    },
    "simulated_temp": {
        "name": "simulated_temp",
        "displayName": "Symulowany",
        "sensorIndex": 12,
        "unit": "\u00b0C",
        "min": 0,
        "warning": 95,
        "alarm": 105,
        "max": 120,
        "alarmDirection": "high"
    }
}

PROFILE_FILE = "sensor_profiles.json"

def load_sensor_profiles():
    if not os.path.exists(PROFILE_FILE):
        save_sensor_profiles(DEFAULT_SENSOR_PROFILES)
        return DEFAULT_SENSOR_PROFILES.copy()
    try:
        with open(PROFILE_FILE, "r") as f:
            profiles = json.load(f)
            if not profiles:
                profiles = DEFAULT_SENSOR_PROFILES.copy()
                save_sensor_profiles(profiles)
            # Sensors added to the defaults after the file was first written
            # (e.g. simulated_temp) get merged in, keeping the user's edits to
            # the existing entries.
            missing = {k: dict(v) for k, v in DEFAULT_SENSOR_PROFILES.items() if k not in profiles}
            changed = False
            if missing:
                profiles.update(missing)
                changed = True
            # Fields added to an existing default entry after the file was
            # first written (e.g. warningHi/alarmHi) get merged into the
            # user's existing entries, without touching fields they already set.
            for k, d in DEFAULT_SENSOR_PROFILES.items():
                if k not in profiles:
                    continue
                for f, v in d.items():
                    if f not in profiles[k]:
                        profiles[k][f] = v
                        changed = True
            if changed:
                save_sensor_profiles(profiles)
            return profiles
    except Exception as e:
        print("Error loading sensor profiles:", e)
        return DEFAULT_SENSOR_PROFILES.copy()

def save_sensor_profiles(profiles):
    # Atomic write: dump to a temp file then os.replace, so a concurrent
    # reader (or a power cut mid-write) never observes a half-written,
    # unparseable sensor_profiles.json — same pattern as ui_settings.py.
    try:
        tmp = PROFILE_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(profiles, f, indent=4)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, PROFILE_FILE)
    except Exception as e:
        print("Error saving sensor profiles:", e)

def update_sensor_profile(sensor_name, sensor_index, min_value, warn_value, alarm_value, max_value):
    profiles = load_sensor_profiles()
    existing = profiles.get(sensor_name, {})
    profiles[sensor_name] = {
        "name": sensor_name,
        "displayName": existing.get("displayName", sensor_name),
        "sensorIndex": sensor_index,
        "unit": existing.get("unit", ""),
        "min": min_value,
        "warning": warn_value,
        "alarm": alarm_value,
        "max": max_value,
        "alarmDirection": existing.get("alarmDirection", "high"),
    }
    save_sensor_profiles(profiles)
    return profiles[sensor_name]

def get_sensor_profile(sensor_name):
    profiles = load_sensor_profiles()
    return profiles.get(sensor_name, None)

def get_sensor_list_for_qml():
    """Returns a list of sensor info dicts for QML menus."""
    profiles = load_sensor_profiles()
    result = []
    for key, p in profiles.items():
        result.append({
            "key": key,
            "displayName": p.get("displayName", key),
            "sensorIndex": p.get("sensorIndex", 0),
            "unit": p.get("unit", ""),
            "min": p.get("min", 0),
            "warning": p.get("warning", 0),
            "alarm": p.get("alarm", 0),
            "max": p.get("max", 100),
            "alarmDirection": p.get("alarmDirection", "high"),
        })
    result.sort(key=lambda x: x["sensorIndex"])
    return result

def set_sensor_profiles_context(engine):
    sensor_profiles = load_sensor_profiles()
    engine.rootContext().setContextProperty("sensorProfiles", sensor_profiles)
