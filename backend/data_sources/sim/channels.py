"""
Which channels the simulator stands in for: every channel of
backend/channels/definitions.py that a car source would publish — all of
them except the lap-timing outputs, which belong to the lap timer
(BusTimingSink publishes three of them during a race) and which the simulator
must not fight over.
"""
from backend.channels.definitions import CHANNELS

TIMING_KEYS = frozenset({"gps_lap_distance", "gps_session_distance", "gps_delta_best",
                         "gps_predicted_time", "gps_track_progress"})
SENSOR_KEYS: tuple[str, ...] = tuple(c["key"] for c in CHANNELS if c["key"] not in TIMING_KEYS)
GPS_KEYS = frozenset(k for k in SENSOR_KEYS if k.startswith("gps_"))
CAR_KEYS: tuple[str, ...] = tuple(k for k in SENSOR_KEYS if k not in GPS_KEYS)
