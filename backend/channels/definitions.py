"""
definitions.py — what every channel IS, once: name on the gauge, full label,
unit, menu group, general scale and alarm direction. No thresholds: those
belong to the car (cars/<car>.json + car_limits.json). Order of CHANNELS is
the menu order inside a group.

`kafka_id` is the channel's sensor_id on the Chronoracer Kafka `data` topic
(message key + Avro body) and so its InfluxDB table name. The contract
(chronoracer/docs/component-kafka.md) caps it at 12 ASCII characters, which
is the only reason it may differ from `key`: a key that fits is its own
kafka_id. Nothing inside the app uses kafka_id; only the Kafka producer does.

`source`/`category` name the KIND of source that usually provides a channel
(obd, front/rear Pico, tpms, main = RaceBox, analog add-on); diagnostics
and the drive store group by them. Which car really provides what is decided
at runtime by the running sources (backend/cars/profile.py).
"""

# Kinds of source a channel usually comes from (the `source` field) — the
# server's labels for them.
SOURCE_LABELS = {
    "obd": "OBD / Engine CAN", "front": "Front Module", "rear": "Rear Module",
    "main": "Main Computer", "tpms": "TPMS", "analog": "Analog Senders",
}

GROUPS = ["Kierowca", "Prędkość i dynamika", "Temperatury", "Silnik", "Hybryda i paliwo",
          "Opony", "GPS", "Pico"]


def _c(key, label, short, unit, group, lo=None, hi=None, *, direction="high", gauge=True,
       source="obd", category="", kafka_id=None):
    return {"key": key, "label": label, "short": short, "unit": unit, "group": group,
            "min": lo, "max": hi, "direction": direction, "gauge": gauge,
            "source": source, "category": category, "kafka_id": kafka_id or key}


K, P, T, S, H, O, G, PI = GROUPS

CHANNELS = [
    # Kierowca
    _c("steering_angle",      "Steering Angle",          "Steering",   "°",    K, -540, 540, category="chassis", kafka_id="steer_angle"),
    _c("steering_torque_raw", "Steering Torque (raw)",   "Str torque", "",     K, -500, 500, category="chassis", kafka_id="steer_torque"),
    _c("accel_pedal",         "Accelerator Pedal",       "Accel",      "%",    K, 0, 100, category="engine"),
    _c("throttle",            "Throttle Position",       "Throttle",   "%",    K, 0, 100, category="engine"),
    _c("brake_pressure_raw",  "Brake Pressure (raw)",    "Brake",      "",     K, 0, 100, category="brakes", kafka_id="brake_prs"),
    _c("brake_pressure_raw_b","Brake Pressure B (raw)",  "Brake B",    "",     K, 0, 100, gauge=False, category="brakes", kafka_id="brake_prs_b"),
    _c("brake_pressure",      "Brake Pressure",          "Brake",      "bar",  K, 0, 150, category="brakes", kafka_id="brk_pressure"),
    _c("brake_switch",        "Brake Switch",            "Brake sw",   "",     K, gauge=False, category="brakes"),
    _c("clutch_switch",       "Clutch Switch",           "Clutch",     "",     K, gauge=False, category="driveline", kafka_id="clutch_sw"),
    # Prędkość i dynamika
    _c("speed",               "Vehicle Speed",           "Speed",      "km/h", P, 0, 220, category="speed"),
    _c("wheel_speed_fl",      "Wheel Speed FL",          "Wheel FL",   "km/h", P, 0, 220, category="speed", kafka_id="wheel_fl"),
    _c("wheel_speed_fr",      "Wheel Speed FR",          "Wheel FR",   "km/h", P, 0, 220, category="speed", kafka_id="wheel_fr"),
    _c("wheel_speed_rl",      "Wheel Speed RL",          "Wheel RL",   "km/h", P, 0, 220, category="speed", kafka_id="wheel_rl"),
    _c("wheel_speed_rr",      "Wheel Speed RR",          "Wheel RR",   "km/h", P, 0, 220, category="speed", kafka_id="wheel_rr"),
    _c("accel_long",          "Longitudinal Accel",      "G long",     "m/s²", P, -12, 12, category="chassis"),
    _c("accel_lat",           "Lateral Accel",           "G lat",      "m/s²", P, -12, 12, category="chassis"),
    # Temperatury
    _c("coolant_temp",        "Coolant Temp",            "Coolant",    "°C",   T, 40, 120, category="temperature"),
    _c("oil_temp",            "Oil Temp",                "Oil",        "°C",   T, 40, 140, category="temperature"),
    _c("intake_temp",         "Intake Air Temp",         "Intake",     "°C",   T, 0, 90, category="temperature"),
    _c("ambient_temp",        "Ambient Temp",            "Ambient",    "°C",   T, -20, 50, category="temperature"),
    _c("brake_temp_fl",       "Brake Temp FL",           "Brake FL",   "°C",   T, 0, 700, source="analog", category="brakes", kafka_id="brk_temp_fl"),
    _c("brake_temp_fr",       "Brake Temp FR",           "Brake FR",   "°C",   T, 0, 700, source="analog", category="brakes", kafka_id="brk_temp_fr"),
    _c("brake_temp_rl",       "Brake Temp RL",           "Brake RL",   "°C",   T, 0, 700, source="analog", category="brakes", kafka_id="brk_temp_rl"),
    _c("brake_temp_rr",       "Brake Temp RR",           "Brake RR",   "°C",   T, 0, 700, source="analog", category="brakes", kafka_id="brk_temp_rr"),
    # Silnik
    _c("rpm",                 "Engine RPM",              "RPM",        "rpm",  S, 0, 8000, category="engine"),
    _c("engine_load",         "Engine Load",             "Load",       "%",    S, 0, 100, category="engine"),
    _c("maf",            "Mass Air Flow",           "MAF",        "g/s",  S, 0, 200, category="engine"),
    _c("ignition_timing",     "Ignition Timing",         "Timing",     "°",    S, -20, 50, category="diagnostics", kafka_id="ign_timing"),
    _c("fuel_trim_short",     "Short Fuel Trim",         "STFT",       "%",    S, -25, 25, category="diagnostics", kafka_id="stft"),
    _c("fuel_trim_long",      "Long Fuel Trim",          "LTFT",       "%",    S, -25, 25, category="diagnostics", kafka_id="ltft"),
    _c("lambda",              "Lambda Measured",         "Lambda",     "λ",    S, 0.7, 1.3, category="diagnostics"),
    _c("lambda_target",       "Lambda Commanded",        "Lambda cmd", "λ",    S, 0.7, 1.3, gauge=False, category="diagnostics", kafka_id="lambda_cmd"),
    _c("o2_current",          "O2 Sensor Current",       "O2 mA",      "mA",   S, gauge=False, category="diagnostics"),
    _c("baro_pressure",       "Barometric Pressure",     "Baro",       "kPa",  S, 80, 110, category="diagnostics", kafka_id="baro"),
    _c("oil_pressure",        "Oil Pressure",            "Oil prs",    "bar",  S, 0, 7, direction="low", source="analog", category="pressure"),
    # Hybryda i paliwo
    _c("hv_battery_soc",      "Hybrid Battery",          "HV Batt",    "%",    H, 0, 100, category="hybrid", kafka_id="hv_soc"),
    _c("fuel_l",         "Fuel in Tank",            "Fuel",       "L",    H, 0, 60, category="fuel"),
    _c("fuel_level",          "Fuel Level",              "Fuel %",     "%",    H, 0, 100, source="rear", category="fuel"),
    _c("battery_voltage",     "Battery Voltage (12 V)",  "Voltage",    "V",    H, 10, 16, category="diagnostics", kafka_id="batt_volt"),
    # Opony
    _c("tire_pressure_fl",    "Tire Pressure FL",        "Tire FL",    "bar",  O, 1.0, 3.0, direction="low", source="tpms", category="tires", kafka_id="tire_prs_fl"),
    _c("tire_pressure_fr",    "Tire Pressure FR",        "Tire FR",    "bar",  O, 1.0, 3.0, direction="low", source="tpms", category="tires", kafka_id="tire_prs_fr"),
    _c("tire_pressure_rl",    "Tire Pressure RL",        "Tire RL",    "bar",  O, 1.0, 3.0, direction="low", source="tpms", category="tires", kafka_id="tire_prs_rl"),
    _c("tire_pressure_rr",    "Tire Pressure RR",        "Tire RR",    "bar",  O, 1.0, 3.0, direction="low", source="tpms", category="tires", kafka_id="tire_prs_rr"),
    # GPS (RaceBox) and lap timing — not gauges
    *[_c(k, l, l, u, G, gauge=False, source="main", category=cat, kafka_id=kid)
      for k, kid, l, u, cat in [
        ("gps_lat", None, "GPS Latitude", "°", "gps"),
        ("gps_longitude", "gps_lon", "GPS Longitude", "°", "gps"),
        ("gps_speed", None, "GPS Speed", "km/h", "gps"), ("gps_heading", None, "GPS Heading", "°", "gps"),
        ("gps_alt", None, "GPS Altitude", "m", "gps"), ("gps_pdop", None, "GPS HDOP", "", "gps"),
        ("gps_sats", None, "GPS Satellites", "", "gps"), ("gps_fix_quality", "gps_fix", "GPS Fix", "", "gps"),
        ("gps_lap_distance", "gps_lap_dist", "Lap Distance", "m", "timing"),
        ("gps_session_distance", "gps_ses_dist", "Session Distance", "m", "timing"),
        ("gps_delta_best", "gps_delta", "Delta to Best", "s", "timing"),
        ("gps_predicted_time", "gps_pred_lap", "Predicted Lap", "s", "timing"),
        ("gps_track_progress", "gps_progress", "Track Progress", "%", "timing")]],
    # Pico boards (private CAN) — keys exactly as CANService publishes them
    _c("cabin_temperature",   "Cabin Temp",              "Cabin",      "°C",   PI, -20, 60, source="front", category="temperature", kafka_id="cabin_temp"),
    _c("cabin_humidity",      "Cabin Humidity",          "Cabin RH",   "%",    PI, 0, 100, source="front", category="humidity", kafka_id="cabin_rh"),
    _c("bay_temperature",     "Engine Bay Temp",         "Bay",        "°C",   PI, 0, 150, source="front", category="temperature", kafka_id="bay_temp"),
    _c("bay_humidity",        "Engine Bay Humidity",     "Bay RH",     "%",    PI, 0, 100, source="front", category="humidity"),
    _c("afr",                 "AFR",                     "AFR",        "",     PI, 10, 20, source="front", category="engine"),
    _c("trunk_temperature",   "Trunk Temp",              "Trunk",      "°C",   PI, -20, 60, source="rear", category="temperature", kafka_id="trunk_temp"),
    _c("trunk_humidity",      "Trunk Humidity",          "Trunk RH",   "%",    PI, 0, 100, source="rear", category="humidity", kafka_id="trunk_rh"),
    _c("gearbox_temperature", "Gearbox Temp",            "Gearbox",    "°C",   PI, 0, 150, source="rear", category="temperature", kafka_id="gearbox_temp"),
    _c("diff_temperature",    "Diff Temp",               "Diff",       "°C",   PI, 0, 150, source="rear", category="temperature", kafka_id="diff_temp"),
]

BY_KEY = {c["key"]: c for c in CHANNELS}
BY_KAFKA_ID = {c["kafka_id"]: c for c in CHANNELS}

# Old name → new name. Only for one-off migrations and old recordings — the
# running app never looks a key up here.
RENAMES = {
    "obd_coolant_temp": "coolant_temp", "water_temperature": "coolant_temp",
    "obd_oil_temp": "oil_temp", "oil_temperature": "oil_temp",
    "obd_ambient_temp": "ambient_temp", "ambient_temperature": "ambient_temp",
    "obd_intake_temp": "intake_temp", "obd_rpm": "rpm", "obd_vehicle_speed": "speed",
    "obd_accel_pos": "accel_pedal", "obd_throttle_pos": "throttle",
    "obd_engine_load": "engine_load", "obd_maf": "maf", "obd_timing_adv": "ignition_timing",
    "obd_short_fuel_trim": "fuel_trim_short", "obd_long_fuel_trim": "fuel_trim_long",
    "obd_lambda_o2": "lambda", "obd_lambda_cmd": "lambda_target", "obd_o2_current": "o2_current",
    "obd_baro": "baro_pressure", "obd_module_voltage": "battery_voltage",
    "cabin_temp": "cabin_temperature", "bay_temp": "bay_temperature",
    "trunk_temp": "trunk_temperature", "gearbox_temp": "gearbox_temperature",
    "diff_temp": "diff_temperature",
    # Keys follow the server's channel names (docs/corolla_channels.json);
    # the old gps_hdop was named hdop but always carried PDOP.
    "gps_latitude": "gps_lat", "gps_altitude": "gps_alt", "gps_hdop": "gps_pdop",
    "air_flow": "maf", "fuel_litres": "fuel_l",
}


def rename(key: str) -> str:
    return RENAMES.get(key, key)
