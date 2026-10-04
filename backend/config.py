"""
Dashboard app configuration.
Hardware-specific settings live here; override via environment or CLI flags.
"""

import os

# ── CAN bus ──────────────────────────────────────────────────────────────────
CAN_INTERFACE = "can0"
CAN_BITRATE = 500_000

# ── OBD-II (Vgate vLinker FS) ────────────────────────────────────────────────
# Stable by-id path (unique to the adapter's serial) — avoids ttyUSBn shuffling
# with the SIM7600 modem which also claims ttyUSB0-4. Falls back to ttyUSB5.
OBD_PORT = os.environ.get(
    "OBD_PORT",
    "/dev/serial/by-id/usb-www.vgatemall.com_vLinker_FS_D3C3D9C5-if00-port0",
)
# OBD acquisition mode on the vLinker (same serial port — only one runs):
#   "monitor" — ELM327 ATMA passive CAN sniff: engine + chassis broadcast frames
#               (RPM/coolant/throttle/intake/speed/accel + brake pressure/steering/
#               wheel speeds/clutch). The "plug in and it works" rich path. No
#               engine_load (not broadcast).
#   "poll"    — classic Mode-01 PID polling (RPM/throttle/load/coolant only).
OBD_MODE = os.environ.get("OBD_MODE", "monitor")
# Which car the dash is in. Picks the OBD acquisition service:
#   "corolla_hev" — 2023 Toyota Corolla 2.0 hybrid, the team's car (default):
#                   gateway blocks broadcast CAN, so ToyotaPollService polls
#                   ABS/EPS/hybrid/engine modules. Uses OBD_PORT if present,
#                   else any vLinker on USB.
#   "mx5_nc"      — 2007 Mazda MX-5 NC (retired): OBD_MODE above.
CAR_PROFILE = os.environ.get("CAR_PROFILE", "corolla_hev")
# Passive CAN sniffing of the NC's OBD-port HS-CAN (CanObdService). Needs a CAN
# interface wired to the OBD port + the NC CAN IDs verified on the car. Off until
# then; the ELM327 OBDService remains the active/diagnostics path.
OBD_CAN_ENABLED   = os.environ.get("OBD_CAN_ENABLED", "0") == "1"
OBD_CAN_INTERFACE = os.environ.get("OBD_CAN_INTERFACE", "can1")
OBD_CAN_BITRATE   = int(os.environ.get("OBD_CAN_BITRATE", "500000"))

# ── TPMS (rtl_433) ───────────────────────────────────────────────────────────
RTL433_ARGS = ["-F", "json", "-R", "161", "-f", "433920000"]

# Maps integer sensor IDs to wheel positions: "fl" / "fr" / "rl" / "rr"
# Fill in with your actual sensor IDs after first run (check logs for tpms_unknown_* topics)
# Example: {"0xABCD1234": "fl", "0xDEAD5678": "fr", ...}
TPMS_ID_MAP: dict[str, str] = {}

# ── Simulation ────────────────────────────────────────────────────────────────
# Overridden to True by --sim CLI flag; also auto-set if no hardware detected.
SIM_MODE = False

# ── Race info ─────────────────────────────────────────────────────────────────
# How long (seconds) before the "Position in class" freshness bar fully decays to gray.
POSITION_DECAY_SECS = 60

# ── Display screens ───────────────────────────────────────────────────────────
# The dashboard is bound to a SPECIFIC physical output by connector name (matched
# against QScreen.name(), case-insensitive substring — also manufacturer/model).
# Set to a connector name ("HDMI-A-1") or a model substring ("Waveshare"); the
# index is only a fallback.
DASH_SCREEN_NAME  = "HDMI-A-1"   # car-dash panel (WSH Waveshare-079, 1280x400)
DASH_SCREEN_INDEX = 0

# ── Logging ───────────────────────────────────────────────────────────────────
LOG_DIR = "logs"

# ── GPS / SIM7600 GNSS ────────────────────────────────────────────────────────
GPS_PORT               = "/dev/ttyUSB2"
GPS_BAUDRATE           = 115200
GPS_POLL_INTERVAL      = 1.0    # seconds between AT+CGPSINFO polls
# Use the real GNSS module even when running with --sim (rest of sensors stay
# simulated). Equivalent to passing the --real-gps CLI flag.
GPS_REAL               = False
# GPS off by default: the SIM7600 modem / NMEA port (ttyUSB1) isn't present, so
# NmeaGPSService just floods the log with open-failure retries. Set GPS_ENABLED=1
# to re-enable once the modem/GNSS is wired.
GPS_ENABLED            = os.environ.get("GPS_ENABLED", "0") == "1"
# Real GPS path: ModemManager owns the AT ports (ttyUSB2/3) for 4G, so we read
# the modem's raw NMEA stream from this free port instead of polling AT commands.
# ModemManager is asked to power the GNSS in "unmanaged" mode on start.
GPS_NMEA_PORT          = "/dev/ttyUSB1"
GPS_QUALITY_THRESHOLD  = 1      # min fix quality (0=none,1=2D,2=3D) for crossing triggers
GPS_MIN_LAP_TIME       = 10.0   # seconds — shorter crossings ignored
GPS_CROSSING_COOLDOWN  = 15.0   # seconds between re-triggers of same line

# ── RaceBox Mini GPS (BLE) ────────────────────────────────────────────────────
# In-car position source: RaceBox Mini's own u-blox GNSS over Bluetooth LE
# (25 Hz), replacing the SIM7600's NMEA path (which needs GPS_ENABLED=1 to
# use). Publishes the same gps_* bus topics as NmeaGPSService — see
# backend/services/racebox_service.py.
RACEBOX_ENABLED        = os.environ.get("RACEBOX_ENABLED", "1") == "1"
# Empty string ⇒ RaceBoxService scans by RACEBOX_NAME_PREFIX instead.
RACEBOX_ADDRESS        = os.environ.get("RACEBOX_ADDRESS", "C4:31:08:6A:C9:B8")
RACEBOX_NAME_PREFIX    = "RaceBox"
RACEBOX_LOG_EVERY      = 5.0    # seconds between status log lines

# ── Track profiles ────────────────────────────────────────────────────────────
TRACK_PROFILES_DB      = "tracks/track_profiles.db"

# ── GPS sim track (used only in --sim mode) ───────────────────────────────────
GPS_SIM_CENTER_LAT     = 51.0
GPS_SIM_CENTER_LON     = 20.5
GPS_SIM_RADIUS_M       = 200.0

# ── GPS Phase 2 options ───────────────────────────────────────────────────────
GPS_SMOOTH_ALPHA       = 0.35   # EMA weight for new sample (0 = off, 1 = no smoothing)
GPS_HDOP_THRESHOLD     = 3.0    # ignore crossing triggers if HDOP > this

# ── Electra Racing MQTT integration ───────────────────────────────────────────
# Synthetic "Symulowany" channel (SimSensorService). SIM_SENSOR_ENABLED=0 hides
# it — on a real car its alarm banner covers the top row of tiles.
SIM_SENSOR_ENABLED     = os.environ.get("SIM_SENSOR_ENABLED", "1") == "1"
# Who may change which setting/action — the car itself ("local") or the pit
# wall ("remote"). See backend/controls.py; missing file = everything allowed.
CONTROLS_POLICY_PATH   = os.environ.get("CONTROLS_POLICY_PATH", "controls_policy.json")
# Driver controls to run (services/input_source.py SOURCES), comma-separated.
INPUTS                 = os.environ.get("INPUTS", "keyboard").split(",")
# Full-rate local record of every value + raw car reply, one row set per drive
# (services/drive_store.py). Export with tools/drive_export.py.
DRIVE_STORE_ENABLED    = os.environ.get("DRIVE_STORE_ENABLED", "1") == "1"
DRIVE_DB_PATH          = os.environ.get("DRIVE_DB_PATH", "obd_logs/drives.db")
# MQTT_ENABLED=0 keeps a test run (e.g. the Corolla) off the team server.
MQTT_ENABLED           = os.environ.get("MQTT_ENABLED", "1") == "1"
MQTT_HOST              = os.environ.get("MQTT_HOST", "23.88.63.245")
MQTT_PORT              = int(os.environ.get("MQTT_PORT", "1883"))
# Credentials: prefer environment variables so the secret isn't pinned in source
# (and can be rotated without code changes). The literal fallbacks keep existing
# deployments working — set MQTT_USER / MQTT_PASS in the environment and rotate
# the broker password to fully remove the secret from this file.
MQTT_USER              = os.environ.get("MQTT_USER", "ingest")
MQTT_PASS              = os.environ.get("MQTT_PASS", "")
if not MQTT_PASS:
    # Fallback to a gitignored local secrets file so the broker password is not
    # pinned in version-controlled source. Set MQTT_PASS env to override.
    try:
        from secrets_local import MQTT_PASS  # noqa: F811
    except ImportError:
        MQTT_PASS = ""
MQTT_QOS               = 1
MQTT_CAR_KEY           = "car-95"
MQTT_PUBLISH_INTERVAL  = 0.25   # seconds between telemetry publishes (4 Hz)
MQTT_HEARTBEAT_INTERVAL = 10.0  # seconds between liveness heartbeats on …/comm
# sessionId is read from this JSON file ({"sessionId": "..."}) so the strategist
# can update it live without editing code. Falls back to MQTT_SESSION_ID below.
MQTT_SESSION_FILE      = "mqtt_session.json"
MQTT_SESSION_ID        = "cmqf872iq0002y261ksraia95"
# Offline outbox: persist up to this many unsent telemetry samples to disk while
# disconnected, then replay them (with original ts) on reconnect. This is the
# only telemetry the car stores locally — the server is the system of record.
MQTT_BUFFER_MAX        = 5000
MQTT_OUTBOX_DB         = os.environ.get("MQTT_OUTBOX_DB", "mqtt_outbox.db")
