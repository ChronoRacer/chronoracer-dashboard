"""
sensor_catalog.py — single source of truth for EVERY sensor/channel the car can
produce, tagged with its data SOURCE and CATEGORY.

Used by:
  • DiagTab (admin) — grouped by source,
  • the one-time MQTT "definitions" message to the server (so the server knows
    where each channel comes from WITHOUT us tagging every telemetry frame),
  • documentation / the server-agent contract.

SOURCES (the physical/logical origin of the data):
  obd    — the car's own data over OBD (Corolla: ToyotaPollService polling
           the engine, hybrid, ABS and EPS modules). Bus keys: sensor/obd_* + a few
           chassis signals (brake_pressure, steering_angle, wheel_speed_*).
  front  — Front Pico node over our private CAN (0x100/0x101).
  rear   — Rear Pico node over our private CAN (0x110/0x111/0x112).
  main   — Main computer (Pi 5): GPS + computed lap-timing.
  tpms   — TPMS receiver (rtl_433, 433 MHz).
  analog — direct analog senders (oil/brake/etc.). NOTE: wiring/owning-module is
           still TBC for these — provisional source, confirm and re-tag.

STATUS (for the Corolla):
  live     — currently published on the bus on real hardware.
  planned  — defined, not yet streaming (needs the sniffer / sender wired).
  disabled — intentionally turned off in config.
"""

# ── Source + status constants ────────────────────────────────────────────────
SRC_OBD    = "obd"
SRC_FRONT  = "front"
SRC_REAR   = "rear"
SRC_MAIN   = "main"
SRC_TPMS   = "tpms"
SRC_ANALOG = "analog"
SRC_SIM    = "sim"      # synthetic channels (no hardware) — see backend/data_sources/sim_sensor_service.py

SOURCE_LABELS = {
    SRC_OBD:    "OBD / Engine CAN",
    SRC_FRONT:  "Front Module",
    SRC_REAR:   "Rear Module",
    SRC_MAIN:   "Main Computer",
    SRC_TPMS:   "TPMS",
    SRC_ANALOG: "Analog Senders",
    SRC_SIM:    "Simulated",
}

# Display order of sources (DiagTab + docs).
SOURCE_ORDER = [SRC_OBD, SRC_FRONT, SRC_REAR, SRC_MAIN, SRC_TPMS, SRC_ANALOG]

# ── The catalog ──────────────────────────────────────────────────────────────
# Each entry: key, label, unit, source, category, status.
CATALOG = [
    # ── OBD (the car's own data) ─────────────────────────────────────────────
    # Shared keys every car fills the same way; Corolla-only channels further down.
    {"key": "obd_rpm",           "label": "Engine RPM",         "unit": "rpm",  "source": SRC_OBD, "category": "engine",      "status": "live"},
    {"key": "obd_throttle_pos",  "label": "Throttle Position",  "unit": "%",    "source": SRC_OBD, "category": "engine",      "status": "live"},
    {"key": "obd_engine_load",   "label": "Engine Load",        "unit": "%",    "source": SRC_OBD, "category": "engine",      "status": "live"},
    {"key": "obd_coolant_temp",  "label": "Coolant Temp",       "unit": "°C",   "source": SRC_OBD, "category": "temperature", "status": "live"},
    {"key": "obd_intake_temp",   "label": "Intake Air Temp",    "unit": "°C",   "source": SRC_OBD, "category": "temperature", "status": "live"},
    {"key": "obd_accel_pos",     "label": "Accelerator Pedal",  "unit": "%",    "source": SRC_OBD, "category": "engine",      "status": "live"},
    {"key": "obd_vehicle_speed", "label": "Vehicle Speed (OBD)","unit": "km/h", "source": SRC_OBD, "category": "speed",       "status": "live"},
    {"key": "brake_pressure",    "label": "Brake Pressure",     "unit": "kPa",  "source": SRC_OBD, "category": "brakes",      "status": "planned"},
    {"key": "brake_switch",      "label": "Brake Switch",       "unit": "",     "source": SRC_OBD, "category": "brakes",      "status": "live"},
    {"key": "steering_angle",    "label": "Steering Angle",     "unit": "°",    "source": SRC_OBD, "category": "chassis",     "status": "live"},
    {"key": "clutch_switch",     "label": "Clutch Switch",      "unit": "",     "source": SRC_OBD, "category": "driveline",   "status": "planned"},
    {"key": "wheel_speed_fl",    "label": "Wheel Speed FL",     "unit": "km/h", "source": SRC_OBD, "category": "speed",       "status": "live"},
    {"key": "wheel_speed_fr",    "label": "Wheel Speed FR",     "unit": "km/h", "source": SRC_OBD, "category": "speed",       "status": "live"},
    {"key": "wheel_speed_rl",    "label": "Wheel Speed RL",     "unit": "km/h", "source": SRC_OBD, "category": "speed",       "status": "live"},
    {"key": "wheel_speed_rr",    "label": "Wheel Speed RR",     "unit": "km/h", "source": SRC_OBD, "category": "speed",       "status": "live"},

    # ── OBD diagnostic (request-only) PIDs, time-shared ~1×/min by the sniffer ─
    # Not on the broadcast frames — polled in monitor mode's spare slot. Slow
    # (~60 s) cadence: engine-health / mixture trend, not high-rate telemetry.
    {"key": "obd_short_fuel_trim","label": "Short Fuel Trim",   "unit": "%",    "source": SRC_OBD, "category": "diagnostics", "status": "live"},
    {"key": "obd_long_fuel_trim", "label": "Long Fuel Trim",    "unit": "%",    "source": SRC_OBD, "category": "diagnostics", "status": "live"},
    {"key": "obd_fuel_status",    "label": "Fuel System Status","unit": "",     "source": SRC_OBD, "category": "diagnostics", "status": "planned"},
    {"key": "obd_lambda_cmd",     "label": "Lambda Commanded",  "unit": "λ",    "source": SRC_OBD, "category": "diagnostics", "status": "live"},
    {"key": "obd_lambda_o2",      "label": "Lambda Measured",   "unit": "λ",    "source": SRC_OBD, "category": "diagnostics", "status": "live"},
    {"key": "obd_o2_current",     "label": "O2 Sensor Current", "unit": "mA",   "source": SRC_OBD, "category": "diagnostics", "status": "live"},
    {"key": "obd_map",            "label": "Manifold Pressure", "unit": "kPa",  "source": SRC_OBD, "category": "diagnostics", "status": "planned"},
    {"key": "obd_baro",           "label": "Barometric Press.", "unit": "kPa",  "source": SRC_OBD, "category": "diagnostics", "status": "live"},
    {"key": "obd_timing_adv",     "label": "Timing Advance",    "unit": "°",    "source": SRC_OBD, "category": "diagnostics", "status": "live"},
    {"key": "obd_module_voltage", "label": "Module Voltage",    "unit": "V",    "source": SRC_OBD, "category": "diagnostics", "status": "live"},
    {"key": "obd_maf",            "label": "MAF Air Flow",      "unit": "g/s",  "source": SRC_OBD, "category": "engine",      "status": "live"},

    # ── Toyota Corolla 2.0 hybrid only (CAR_PROFILE=corolla_hev, ToyotaPollService)
    # Polled from ABS 7B0 / EPS 7A1 / hybrid 7E2 / engine 7E0. The Corolla also
    # fills the shared keys above (steering_angle, brake_switch, obd_accel_pos,
    # obd_rpm, wheel_speed_*, …). Brake pressure / steering torque are raw and
    # wheel speeds / lateral accel provisionally scaled until calibrated.
    {"key": "brake_pressure_raw",  "label": "Brake Pressure (raw)",  "unit": "",   "source": SRC_OBD, "category": "brakes",      "status": "live"},
    {"key": "brake_pressure_raw_b","label": "Brake Pressure B (raw)","unit": "",   "source": SRC_OBD, "category": "brakes",      "status": "live"},
    {"key": "steering_torque_raw", "label": "Steering Torque (raw)", "unit": "",   "source": SRC_OBD, "category": "chassis",     "status": "live"},
    {"key": "hv_battery_soc",      "label": "Hybrid Battery",        "unit": "%",  "source": SRC_OBD, "category": "hybrid",      "status": "live"},
    {"key": "obd_oil_temp",        "label": "Oil Temp (OBD)",        "unit": "°C", "source": SRC_OBD, "category": "temperature", "status": "live"},
    {"key": "obd_ambient_temp",    "label": "Ambient Temp (OBD)",    "unit": "°C", "source": SRC_OBD, "category": "temperature", "status": "live"},
    {"key": "accel_long",          "label": "Longitudinal Accel",    "unit": "m/s²", "source": SRC_OBD, "category": "chassis",   "status": "live"},
    {"key": "accel_lat",           "label": "Lateral Accel",         "unit": "m/s²", "source": SRC_OBD, "category": "chassis",   "status": "live"},
    {"key": "fuel_litres",         "label": "Fuel in Tank",          "unit": "L",  "source": SRC_OBD, "category": "fuel",        "status": "live"},

    # ── Front Pico (private CAN 0x100/0x101) ─────────────────────────────────
    {"key": "cabin_temp",     "label": "Cabin Temp",         "unit": "°C", "source": SRC_FRONT, "category": "temperature", "status": "planned"},
    {"key": "cabin_humidity", "label": "Cabin Humidity",     "unit": "%",  "source": SRC_FRONT, "category": "humidity",    "status": "planned"},
    {"key": "bay_temp",       "label": "Engine Bay Temp",    "unit": "°C", "source": SRC_FRONT, "category": "temperature", "status": "planned"},
    {"key": "bay_humidity",   "label": "Engine Bay Humidity","unit": "%",  "source": SRC_FRONT, "category": "humidity",    "status": "planned"},
    {"key": "afr",            "label": "AFR",                "unit": "",   "source": SRC_FRONT, "category": "engine",      "status": "planned"},

    # ── Rear Pico (private CAN 0x110/0x111/0x112) ────────────────────────────
    {"key": "trunk_temp",     "label": "Trunk Temp",     "unit": "°C", "source": SRC_REAR, "category": "temperature", "status": "planned"},
    {"key": "trunk_humidity", "label": "Trunk Humidity", "unit": "%",  "source": SRC_REAR, "category": "humidity",    "status": "planned"},
    {"key": "gearbox_temp",   "label": "Gearbox Temp",   "unit": "°C", "source": SRC_REAR, "category": "temperature", "status": "planned"},
    {"key": "diff_temp",      "label": "Diff Temp",      "unit": "°C", "source": SRC_REAR, "category": "temperature", "status": "planned"},
    {"key": "fuel_level",     "label": "Fuel Level",     "unit": "%",  "source": SRC_REAR, "category": "fuel",        "status": "planned"},

    # ── Main computer: GPS + lap timing ──────────────────────────────────────
    {"key": "gps_latitude",        "label": "GPS Latitude",    "unit": "°",    "source": SRC_MAIN, "category": "gps",    "status": "live"},
    {"key": "gps_longitude",       "label": "GPS Longitude",   "unit": "°",    "source": SRC_MAIN, "category": "gps",    "status": "live"},
    {"key": "gps_speed",           "label": "GPS Speed",       "unit": "km/h", "source": SRC_MAIN, "category": "gps",    "status": "live"},
    {"key": "gps_heading",         "label": "GPS Heading",     "unit": "°",    "source": SRC_MAIN, "category": "gps",    "status": "live"},
    {"key": "gps_altitude",        "label": "GPS Altitude",    "unit": "m",    "source": SRC_MAIN, "category": "gps",    "status": "live"},
    {"key": "gps_hdop",            "label": "GPS HDOP",        "unit": "",     "source": SRC_MAIN, "category": "gps",    "status": "live"},
    {"key": "gps_sats",            "label": "GPS Satellites",  "unit": "",     "source": SRC_MAIN, "category": "gps",    "status": "live"},
    {"key": "gps_fix_quality",     "label": "GPS Fix",         "unit": "",     "source": SRC_MAIN, "category": "gps",    "status": "live"},
    {"key": "gps_lap_distance",    "label": "Lap Distance",    "unit": "m",    "source": SRC_MAIN, "category": "timing", "status": "live"},
    {"key": "gps_session_distance","label": "Session Distance","unit": "m",    "source": SRC_MAIN, "category": "timing", "status": "live"},
    {"key": "gps_delta_best",      "label": "Delta to Best",   "unit": "s",    "source": SRC_MAIN, "category": "timing", "status": "live"},
    {"key": "gps_predicted_time",  "label": "Predicted Lap",   "unit": "s",    "source": SRC_MAIN, "category": "timing", "status": "live"},
    {"key": "gps_track_progress",  "label": "Track Progress",  "unit": "%",    "source": SRC_MAIN, "category": "timing", "status": "live"},

    # ── TPMS (rtl_433) ───────────────────────────────────────────────────────
    {"key": "tire_pressure_fl", "label": "Tire Pressure FL", "unit": "bar", "source": SRC_TPMS, "category": "tires", "status": "planned"},
    {"key": "tire_pressure_fr", "label": "Tire Pressure FR", "unit": "bar", "source": SRC_TPMS, "category": "tires", "status": "planned"},
    {"key": "tire_pressure_rl", "label": "Tire Pressure RL", "unit": "bar", "source": SRC_TPMS, "category": "tires", "status": "planned"},
    {"key": "tire_pressure_rr", "label": "Tire Pressure RR", "unit": "bar", "source": SRC_TPMS, "category": "tires", "status": "planned"},

    # ── Analog senders (display registry; owning module TBC — provisional) ───
    {"key": "oil_temperature",     "label": "Oil Temp",     "unit": "°C",  "source": SRC_ANALOG, "category": "temperature", "status": "planned"},
    {"key": "oil_pressure",        "label": "Oil Pressure", "unit": "bar", "source": SRC_ANALOG, "category": "pressure",    "status": "planned"},
    {"key": "water_temperature",   "label": "Water Temp",   "unit": "°C",  "source": SRC_ANALOG, "category": "temperature", "status": "planned"},
    {"key": "brake_temp_fl",       "label": "Brake Temp FL","unit": "°C",  "source": SRC_ANALOG, "category": "brakes",      "status": "planned"},
    {"key": "brake_temp_fr",       "label": "Brake Temp FR","unit": "°C",  "source": SRC_ANALOG, "category": "brakes",      "status": "planned"},
    {"key": "brake_temp_rl",       "label": "Brake Temp RL","unit": "°C",  "source": SRC_ANALOG, "category": "brakes",      "status": "planned"},
    {"key": "brake_temp_rr",       "label": "Brake Temp RR","unit": "°C",  "source": SRC_ANALOG, "category": "brakes",      "status": "planned"},
    {"key": "ambient_temperature", "label": "Ambient Temp", "unit": "°C",  "source": SRC_ANALOG, "category": "temperature", "status": "planned"},
    {"key": "simulated_temp",      "label": "Symulowany",   "unit": "°C",  "source": SRC_SIM,    "category": "temperature", "status": "live"},
]

# Fast lookup
BY_KEY = {s["key"]: s for s in CATALOG}


def source_of(key: str) -> str:
    s = BY_KEY.get(key)
    return s["source"] if s else "unknown"


def grouped_by_source() -> list[dict]:
    """[{source, label, sensors:[...]}, ...] in SOURCE_ORDER — for the DiagTab."""
    out = []
    for src in SOURCE_ORDER:
        items = [s for s in CATALOG if s["source"] == src]
        if items:
            out.append({"source": src, "label": SOURCE_LABELS[src], "sensors": items})
    return out


def definitions_payload() -> list[dict]:
    """Compact list for the one-time MQTT 'definitions' message to the server."""
    return [
        {"key": s["key"], "label": s["label"], "unit": s["unit"],
         "source": s["source"], "category": s["category"], "status": s["status"]}
        for s in CATALOG
    ]


# ─────────────────────────────────────────────────────────────────────────────
# OBD gauge profiles — synthetic min/warning/alarm/max so the OBD channels (which
# are NOT in sensor_profiles.json and have no analog sensorIndex) can be rendered
# as dials by car/four_gauges.qml. Value is looked up BY KEY from
# dashboard.sensorValuesByKey() (StateStore), not by array index.
# Only continuous channels are included (binary switches like brake_switch /
# clutch_switch are excluded — they aren't meaningful gauges).
# Ranges tuned for the 2007 MX-5 NC (LF-VE 2.0). Where a channel has no real
# alarm (throttle/speed/steering/wheels), warning/alarm are set above max so the
# gauge always reads green.
# ─────────────────────────────────────────────────────────────────────────────
_NA = 10 ** 9  # "no alarm" sentinel — above any real value so it never trips

OBD_GAUGE_PROFILES = [
    {"key": "obd_rpm",          "name": "RPM",        "unit": "rpm",
     "min": 0,    "warning": 6800, "alarm": 7200, "max": 7500, "alarmDirection": "high"},
    {"key": "obd_throttle_pos", "name": "Throttle",   "unit": "%",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 100,  "alarmDirection": "high"},
    {"key": "obd_accel_pos",    "name": "Accel",      "unit": "%",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 100,  "alarmDirection": "high"},
    {"key": "obd_coolant_temp", "name": "Coolant",    "unit": "°C",
     "min": 40,   "warning": 105,  "alarm": 113,  "max": 120,  "alarmDirection": "high"},
    {"key": "obd_intake_temp",  "name": "Intake",     "unit": "°C",
     "min": 0,    "warning": 60,   "alarm": 70,   "max": 90,   "alarmDirection": "high"},
    {"key": "obd_vehicle_speed","name": "Speed",      "unit": "km/h",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 220,  "alarmDirection": "high"},
    {"key": "steering_angle",   "name": "Steering",   "unit": "°",
     "min": -540, "warning": _NA,  "alarm": _NA,  "max": 540,  "alarmDirection": "high"},
    {"key": "brake_pressure",   "name": "Brake Prs",  "unit": "kPa",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 15000,"alarmDirection": "high"},
    {"key": "wheel_speed_fl",   "name": "Wheel FL",   "unit": "km/h",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 220,  "alarmDirection": "high"},
    {"key": "wheel_speed_fr",   "name": "Wheel FR",   "unit": "km/h",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 220,  "alarmDirection": "high"},
    {"key": "wheel_speed_rl",   "name": "Wheel RL",   "unit": "km/h",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 220,  "alarmDirection": "high"},
    {"key": "wheel_speed_rr",   "name": "Wheel RR",   "unit": "km/h",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 220,  "alarmDirection": "high"},

    # Diagnostic (request-only) channels — now live via the monitor poll. Ranges
    # informational; no car-side alarm (pit wall handles those).
    {"key": "obd_map",            "name": "MAP",       "unit": "kPa",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 110,  "alarmDirection": "high"},
    {"key": "obd_engine_load",    "name": "Load",      "unit": "%",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 100,  "alarmDirection": "high"},
    {"key": "obd_baro",           "name": "Baro",      "unit": "kPa",
     "min": 80,   "warning": _NA,  "alarm": _NA,  "max": 110,  "alarmDirection": "high"},
    {"key": "obd_timing_adv",     "name": "Timing",    "unit": "°",
     "min": -20,  "warning": _NA,  "alarm": _NA,  "max": 50,   "alarmDirection": "high"},
    {"key": "obd_module_voltage", "name": "Voltage",   "unit": "V",
     "min": 10,   "warning": _NA,  "alarm": _NA,  "max": 16,   "alarmDirection": "high"},
    {"key": "obd_maf",            "name": "MAF",       "unit": "g/s",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 200,  "alarmDirection": "high"},
    {"key": "obd_short_fuel_trim","name": "STFT",      "unit": "%",
     "min": -25,  "warning": _NA,  "alarm": _NA,  "max": 25,   "alarmDirection": "high"},
    {"key": "obd_long_fuel_trim", "name": "LTFT",      "unit": "%",
     "min": -25,  "warning": _NA,  "alarm": _NA,  "max": 25,   "alarmDirection": "high"},
    {"key": "obd_lambda_o2",      "name": "Lambda",    "unit": "λ",
     "min": 0.7,  "warning": _NA,  "alarm": _NA,  "max": 1.3,  "alarmDirection": "high"},

    # Toyota Corolla hybrid channels.
    {"key": "hv_battery_soc",     "name": "HV Batt",   "unit": "%",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 100,  "alarmDirection": "high"},
    {"key": "obd_oil_temp",       "name": "Oil",       "unit": "°C",
     "min": 40,   "warning": 120,  "alarm": 130,  "max": 140,  "alarmDirection": "high"},
    {"key": "brake_pressure_raw", "name": "Brake",     "unit": "",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 100,  "alarmDirection": "high"},
    {"key": "obd_ambient_temp",   "name": "Ambient",   "unit": "°C",
     "min": -20,  "warning": _NA,  "alarm": _NA,  "max": 50,   "alarmDirection": "high"},
    {"key": "accel_long",         "name": "G long",    "unit": "m/s²",
     "min": -12,  "warning": _NA,  "alarm": _NA,  "max": 12,   "alarmDirection": "high"},
    {"key": "accel_lat",          "name": "G lat",     "unit": "m/s²",
     "min": -12,  "warning": _NA,  "alarm": _NA,  "max": 12,   "alarmDirection": "high"},
    {"key": "steering_torque_raw","name": "Str torque","unit": "",
     "min": -500, "warning": _NA,  "alarm": _NA,  "max": 500,  "alarmDirection": "high"},
    # No dash alarm: the car's own low-fuel light covers it.
    {"key": "fuel_litres",        "name": "Fuel",      "unit": "L",
     "min": 0,    "warning": _NA,  "alarm": _NA,  "max": 45,   "alarmDirection": "high"},
]


def obd_gauge_profiles() -> list[dict]:
    """Gauge-able OBD channels for four_gauges.qml. Each entry carries
    sensorIndex=-1 and byKey=True so the QML pulls its value from
    sensorValuesByKey()[key] instead of the analog value array."""
    return [
        {**p, "displayName": p["name"], "sensorIndex": -1, "byKey": True}
        for p in OBD_GAUGE_PROFILES
    ]
