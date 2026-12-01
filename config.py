"""
Dashboard app configuration.
Hardware-specific settings live here; most can be overridden through
environment variables.

Six of them are launch options the driver also changes in Ustawienia › Opcje
aplikacji (backend/app/options.py): for those, an environment variable (.env,
a launcher flag) wins over the value saved there, which wins over the default.
"""

import json
import os

# ── Where files live ──────────────────────────────────────────────────────────
# Shipped configuration people edit (in git): cars/. The app's state files
# (driver profiles, limits, the launch options — backend/app/state_dir.py
# STATE_FILES): STATE_DIR, device state, not in git. Relative paths are taken
# from the repo root.
STATE_DIR              = os.environ.get("STATE_DIR", "state")
# The launch options saved by Ustawienia › Opcje aplikacji, in STATE_DIR.
APP_OPTIONS_PATH       = os.environ.get("APP_OPTIONS_PATH", "app_options.json")


def _saved_options() -> dict:
    """The saved launch options, as text; {} when the file is missing or broken."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), STATE_DIR, APP_OPTIONS_PATH)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str)} if isinstance(data, dict) else {}


_SAVED_OPTIONS = _saved_options()


def _option(name: str, default: str) -> str:
    return os.environ.get(name, _SAVED_OPTIONS.get(name, default))


def _number_option(name: str, default: str) -> float:
    """A number from the environment must be one (a typo stops the start);
    a saved one that isn't falls back to the default."""
    if name in os.environ:
        return float(os.environ[name])
    try:
        return float(_SAVED_OPTIONS.get(name, default))
    except ValueError:
        return float(default)


# ── OBD-II (Vgate vLinker FS) ────────────────────────────────────────────────
# Adapter path. Empty = use any vLinker found under /dev/serial/by-id (stable
# names, unaffected by the SIM7600 modem also claiming ttyUSB ports).
OBD_PORT = os.environ.get("OBD_PORT", "")
# Which car the dash is in — picks the data sources (cars/<name>.json). The
# default, "corolla_hev", is the team's 2023 Toyota Corolla 2.0 hybrid: its
# gateway blocks broadcast CAN, so ToyotaPollService polls the ABS/EPS/hybrid/
# engine modules.
CAR_PROFILE = os.environ.get("CAR_PROFILE", "corolla_hev")
# Driver threshold changes on top of the car profile's limits
# (device state, in STATE_DIR).
CAR_LIMITS_PATH = os.environ.get("CAR_LIMITS_PATH", "car_limits.json")

# ── TPMS (rtl_433) ───────────────────────────────────────────────────────────
RTL433_ARGS = ["-F", "json", "-R", "161", "-f", "433920000"]

# Maps integer sensor IDs to wheel positions: "fl" / "fr" / "rl" / "rr"
# Fill in with your actual sensor IDs after first run (check logs for tpms_unknown_* topics)
# Example: {"0xABCD1234": "fl", "0xDEAD5678": "fr", ...}
TPMS_ID_MAP: dict[str, str] = {}

# ── Display screens ───────────────────────────────────────────────────────────
# The dashboard is bound to a SPECIFIC physical output by connector name (matched
# against QScreen.name(), case-insensitive substring — also manufacturer/model).
# Set to a connector name ("HDMI-A-1") or a model substring ("Waveshare"); the
# index is only a fallback.
DASH_SCREEN_NAME  = "HDMI-A-1"   # car-dash panel (WSH Waveshare-079, 1280x400)
DASH_SCREEN_INDEX = 0
# On a desk (a laptop, no panel): DASH_WINDOWED=1 shows the dash as an ordinary
# 1280x400 window with a title bar instead of filling a screen, so it can stand
# next to a browser. Goes with INPUTS=window below.
DASH_WINDOWED     = os.environ.get("DASH_WINDOWED", "0") == "1"

# ── Lap timing from GPS (RaceBox) ─────────────────────────────────────────────
GPS_MIN_LAP_TIME       = 10.0   # seconds — shorter crossings ignored
GPS_CROSSING_COOLDOWN  = 15.0   # seconds between re-triggers of same line

# ── RaceBox Mini GPS (BLE) ────────────────────────────────────────────────────
# The car's GPS: RaceBox Mini's own u-blox GNSS over Bluetooth LE (25 Hz),
# publishing the gps_* bus topics lap timing and the dash read — see
# backend/data_sources/racebox_service.py. (The SIM7600 modem is used for 4G only.)
RACEBOX_ENABLED        = _option("RACEBOX_ENABLED", "1") == "1"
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
# the environment still wins over it; device state, in STATE_DIR.
CAR_SELECTION_PATH     = "car_selection.json"


# ── Inputs, UI, local recording ───────────────────────────────────────────────
# Driver controls to run (backend/inputs SOURCES), comma-separated: `keyboard`
# is the car's USB keyboards (/dev/input, Linux only); `window` takes the keys
# pressed in the app's own window, for a desk (INPUTS=window).
INPUTS                 = os.environ.get("INPUTS", "keyboard").split(",")
# Sessions (drives, races) and their laps are always saved to DRIVE_DB_PATH;
# the Sesje screen reads them there. DRIVE_STORE_ENABLED=1 (environment or
# .env) adds every value and raw car reply to the same file, with the session
# they belong to (backend/recording/drive_store.py); off by default. Export
# with Sesje › "Dodaj pliki CSV" or tools/drive_export.py.
DRIVE_STORE_ENABLED    = _option("DRIVE_STORE_ENABLED", "0") == "1"
DRIVE_DB_PATH          = os.environ.get("DRIVE_DB_PATH", "obd_logs/drives.db")
# The car's name towards the outside (Kafka client id).
CAR_KEY                = "car-95"

# ── Symulator (cars/symulator.json) ──────────────────────────────────────────
# The desk simulator stands in for the car and the RaceBox
# (backend/data_sources/sim/). How often it samples its state: ×1 is the real
# car (OBD ~6 Hz per channel, RaceBox 25 Hz); raise it to load the bus, the
# recorders and the Kafka uplink. The drive itself does not change with Hz.
SIM_SENSOR_HZ          = int(os.environ.get("SIM_SENSOR_HZ", "6"))
SIM_GPS_HZ             = int(os.environ.get("SIM_GPS_HZ", "25"))

# ── Chronoracer ingest (Kafka) ────────────────────────────────────────────────
# Every sensor reading, Avro-encoded, to the race Kafka's public listener
# (backend/kafka/kafka_service.py). Contract: chronoracer/docs/component-kafka.md.
# OFF by default; KAFKA_ENABLED=1 turns it on.
KAFKA_ENABLED          = _option("KAFKA_ENABLED", "0") == "1"
# Public Kafka host:port. The hostname and certificate are fixed across races;
# only the IP behind the name changes (Relay `status` reports both once the
# race is ready). For the local dev broker use localhost:9092 + plaintext.
KAFKA_BOOTSTRAP        = os.environ.get("KAFKA_BOOTSTRAP", "ingest.chronoracer.live:9094")
# "sasl_ssl" = race Kafka (TLS + Auth0 client credentials); "plaintext" = the
# dev docker Kafka from chronoracer/core/dev-only (no auth).
KAFKA_SECURITY         = os.environ.get("KAFKA_SECURITY", "sasl_ssl")
KAFKA_DATA_TOPIC       = "data"                 # platform.json kafka_data_topic
KAFKA_CLIENT_ID        = os.environ.get("KAFKA_CLIENT_ID", "electra-" + CAR_KEY)
# Auth0 (Okta) application the track devices share — chronoracer/docs/component-okta.md.
# Client id, token endpoint and audience are public contract values
# (chronoracer/infra/contract/platform.json); only the secret is private.
KAFKA_OAUTH_CLIENT_ID  = "QwcTbS7a6Tn70WZo58UIl57mDxaJZp0V"
KAFKA_OAUTH_TOKEN_URL  = "https://chronoracer.eu.auth0.com/oauth/token"
KAFKA_OAUTH_AUDIENCE   = "https://api.chronoracer.com"
# The secret: OKTA_CLIENT_SECRET in the environment, else the gitignored
# secrets_local.py (backend/secrets_local.py or next to this file). Never a
# literal here.
KAFKA_OAUTH_CLIENT_SECRET = os.environ.get("OKTA_CLIENT_SECRET", "")
if not KAFKA_OAUTH_CLIENT_SECRET:
    for _mod in ("backend.secrets_local", "secrets_local"):
        try:
            KAFKA_OAUTH_CLIENT_SECRET = getattr(__import__(_mod, fromlist=["x"]), "OKTA_CLIENT_SECRET", "")
        except ImportError:
            continue
        if KAFKA_OAUTH_CLIENT_SECRET:
            break
# The car service account key (chronoracer-car@…, the JSON from Google):
# without OKTA_CLIENT_SECRET the car reads the secret from Secret Manager
# with it at start (backend/kafka/gcp_secret.py), retrying every
# KAFKA_SECRET_RETRY_S while the network is down. Path to the key file, kept
# outside the repo; empty = no key. Project and secret name are contract
# values (chronoracer/infra/contract/names.json).
CAR_SA_KEY             = os.environ.get("CAR_SA_KEY", "")
GCP_PROJECT            = "chronoracer"
OKTA_SECRET_NAME       = "chronoracer-okta-oauth"
KAFKA_SECRET_RETRY_S   = 30.0
# Seconds between flushes: every tick sends one SensorBatch per sensor that
# had readings. The Avro window caps a batch at 2 s regardless.
KAFKA_FLUSH_INTERVAL   = _number_option("KAFKA_FLUSH_INTERVAL", "0.5")

# ── Starting the race from the car (Relay) ────────────────────────────────────
# Ustawienia › Serwer wyścigu asks Relay to start the race on Chronoracer and
# shows how far the server has got (backend/relay/; chronoracer/docs/component-relay.md).
# The car logs in with the Auth0 application and secret it uses for Kafka,
# whether or not the uplink is on.
RELAY_URL              = os.environ.get("RELAY_URL", "https://relay.chronoracer.live")

# ── Operator flags and messages (Kafka `event`) ───────────────────────────────
# The way back: with the uplink on, the car also reads the operator's flags
# and messages for the driver (backend/kafka/event_consumer.py; contract:
# chronoracer/docs/component-kafka.md#driver-display-records). KAFKA_EVENTS_ENABLED=0
# keeps the uplink and turns only these off.
KAFKA_EVENTS_ENABLED   = _option("KAFKA_EVENTS_ENABLED", "1") == "1"
KAFKA_EVENT_TOPIC      = "event"                # platform.json kafka_event_topic
# A timed message that reaches the car later than this is not shown.
OPERATOR_MESSAGE_MAX_LATE_S = _number_option("OPERATOR_MESSAGE_MAX_LATE_S", "10")
