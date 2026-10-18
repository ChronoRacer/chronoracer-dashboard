"""
Dashboard app configuration.
Hardware-specific settings live here; override via environment or CLI flags.
"""

import os

# ── CAN bus ──────────────────────────────────────────────────────────────────
CAN_INTERFACE = "can0"
CAN_BITRATE = 500_000

# ── OBD-II (Vgate vLinker FS) ────────────────────────────────────────────────
# Adapter path. Empty = use any vLinker found under /dev/serial/by-id (stable
# names, unaffected by the SIM7600 modem also claiming ttyUSB ports).
OBD_PORT = os.environ.get("OBD_PORT", "")
# Which car the dash is in — picks the data source. Only "corolla_hev" (2023
# Toyota Corolla 2.0 hybrid, the team's car) today: its gateway blocks broadcast
# CAN, so ToyotaPollService polls the ABS/EPS/hybrid/engine modules.
CAR_PROFILE = os.environ.get("CAR_PROFILE", "corolla_hev")   # cars/<name>.json
# Driver / pit-wall threshold changes on top of the car profile's limits (device state).
CAR_LIMITS_PATH = os.environ.get("CAR_LIMITS_PATH", "car_limits.json")
# Test drives: write EVERY sensor sample to obd_logs/sesja_<date_time>.csv (~35 MB/h).
RAW_SAMPLE_LOG = os.environ.get("RAW_SAMPLE_LOG", "0") == "1"

# ── TPMS (rtl_433) ───────────────────────────────────────────────────────────
RTL433_ARGS = ["-F", "json", "-R", "161", "-f", "433920000"]

# Maps integer sensor IDs to wheel positions: "fl" / "fr" / "rl" / "rr"
# Fill in with your actual sensor IDs after first run (check logs for tpms_unknown_* topics)
# Example: {"0xABCD1234": "fl", "0xDEAD5678": "fr", ...}
TPMS_ID_MAP: dict[str, str] = {}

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

# ── Lap timing from GPS (RaceBox) ─────────────────────────────────────────────
GPS_QUALITY_THRESHOLD  = 1      # min fix quality (0=none,1=2D,2=3D) for crossing triggers
GPS_MIN_LAP_TIME       = 10.0   # seconds — shorter crossings ignored
GPS_CROSSING_COOLDOWN  = 15.0   # seconds between re-triggers of same line
GPS_HDOP_THRESHOLD     = 3.0    # ignore crossing triggers if HDOP > this

# ── RaceBox Mini GPS (BLE) ────────────────────────────────────────────────────
# The car's GPS: RaceBox Mini's own u-blox GNSS over Bluetooth LE (25 Hz),
# publishing the gps_* bus topics lap timing and the dash read — see
# backend/data_sources/racebox_service.py. (The SIM7600 modem is used for 4G only.)
RACEBOX_ENABLED        = os.environ.get("RACEBOX_ENABLED", "1") == "1"
# Empty string ⇒ RaceBoxService scans by RACEBOX_NAME_PREFIX instead.
RACEBOX_ADDRESS        = os.environ.get("RACEBOX_ADDRESS", "C4:31:08:6A:C9:B8")
RACEBOX_NAME_PREFIX    = "RaceBox"
RACEBOX_LOG_EVERY      = 300.0  # seconds between status lines (fix gained/lost is logged at once)

# ── Tracks ────────────────────────────────────────────────────────────────────
# The in-car track store (backend/tracks/repository.py); the same file still
# holds the old track_profiles table, migrated once into the new one.
TRACK_PROFILES_DB      = "tracks/track_profiles.db"
# Length of the timing gates placed on a recorded track: wider than the track
# plus GPS error, short enough not to catch a parallel pit lane.
TRACK_GATE_LENGTH_M    = 30.0

# ── Car choice ────────────────────────────────────────────────────────────────
# The car picked on the car screen (backend/cars/selection.py). CAR_PROFILE in
# the environment still wins over it; device state, not in git.
CAR_SELECTION_PATH     = "car_selection.json"

# ── Electra Racing MQTT integration ───────────────────────────────────────────
# Who may change which setting/action — the car itself ("local") or the pit
# wall ("remote"). See backend/controls/controls.py; missing file = everything allowed.
CONTROLS_POLICY_PATH   = os.environ.get("CONTROLS_POLICY_PATH", "controls_policy.json")
# Driver controls to run (backend/inputs SOURCES), comma-separated.
INPUTS                 = os.environ.get("INPUTS", "keyboard").split(",")
# The window shows the legacy dash (frontend/DashContent.qml). The console UI
# (frontend/console/, views Przegląd/Boks/Stint/Zjazd/Diagnostyka) is not wired in;
# until it is, view switching (← → on the plain dash, the "view" control) is
# off, because nothing on screen would show the chosen view.
CONSOLE_UI             = os.environ.get("CONSOLE_UI", "0") == "1"
# Full-rate local record of every value + raw car reply, one row set per drive
# (backend/recording/drive_store.py). Export with tools/drive_export.py.
DRIVE_STORE_ENABLED    = os.environ.get("DRIVE_STORE_ENABLED", "1") == "1"
DRIVE_DB_PATH          = os.environ.get("DRIVE_DB_PATH", "obd_logs/drives.db")
# MQTT to the team server is OFF by default; MQTT_ENABLED=1 turns it on.
MQTT_ENABLED           = os.environ.get("MQTT_ENABLED", "0") == "1"   # off unless explicitly enabled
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
    # backend/secrets_local.py first, then secrets_local.py next to this file.
    try:
        from backend.secrets_local import MQTT_PASS  # noqa: F811
    except ImportError:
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

# ── Chronoracer ingest (Kafka) ────────────────────────────────────────────────
# Every sensor reading, Avro-encoded, to the race Kafka's public listener
# (backend/kafka/kafka_service.py). Contract: chronoracer/docs/component-kafka.md.
# OFF by default; KAFKA_ENABLED=1 turns it on.
KAFKA_ENABLED          = os.environ.get("KAFKA_ENABLED", "0") == "1"
# Public Kafka host:port. The hostname and certificate are fixed across races;
# only the IP behind the name changes (Relay `status` reports both once the
# race is ready). For the local dev broker use localhost:9092 + plaintext.
KAFKA_BOOTSTRAP        = os.environ.get("KAFKA_BOOTSTRAP", "ingest.chronoracer.live:9094")
# "sasl_ssl" = race Kafka (TLS + Auth0 client credentials); "plaintext" = the
# dev docker Kafka from chronoracer/core/dev-only (no auth).
KAFKA_SECURITY         = os.environ.get("KAFKA_SECURITY", "sasl_ssl")
KAFKA_DATA_TOPIC       = "data"                 # platform.json kafka_data_topic
KAFKA_CLIENT_ID        = os.environ.get("KAFKA_CLIENT_ID", "electra-" + MQTT_CAR_KEY)
# Auth0 (Okta) application the track devices share — chronoracer/docs/component-okta.md.
# Client id, token endpoint and audience are public contract values
# (chronoracer/infra/contract/platform.json); only the secret is private.
KAFKA_OAUTH_CLIENT_ID  = "QwcTbS7a6Tn70WZo58UIl57mDxaJZp0V"
KAFKA_OAUTH_TOKEN_URL  = "https://chronoracer.eu.auth0.com/oauth/token"
KAFKA_OAUTH_AUDIENCE   = "https://api.chronoracer.com"
# The secret: OKTA_CLIENT_SECRET in the environment, else the gitignored
# secrets_local.py (same file as MQTT_PASS). Never a literal here.
KAFKA_OAUTH_CLIENT_SECRET = os.environ.get("OKTA_CLIENT_SECRET", "")
if not KAFKA_OAUTH_CLIENT_SECRET:
    for _mod in ("backend.secrets_local", "secrets_local"):
        try:
            KAFKA_OAUTH_CLIENT_SECRET = getattr(__import__(_mod, fromlist=["x"]), "OKTA_CLIENT_SECRET", "")
        except ImportError:
            continue
        if KAFKA_OAUTH_CLIENT_SECRET:
            break
# Seconds between flushes: every tick sends one SensorBatch per sensor that
# had readings. The Avro window caps a batch at 2 s regardless.
KAFKA_FLUSH_INTERVAL   = float(os.environ.get("KAFKA_FLUSH_INTERVAL", "0.5"))
