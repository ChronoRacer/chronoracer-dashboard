# tests/channels/test_channel_definitions.py
from backend.channels.definitions import BY_KEY, CHANNELS, GROUPS, RENAMES, rename

def test_keys_are_unique_and_grouped():
    keys = [c["key"] for c in CHANNELS]
    assert len(keys) == len(set(keys))
    assert all(c["group"] in GROUPS for c in CHANNELS)

def test_renames_point_at_described_channels_and_old_names_are_gone():
    assert all(new in BY_KEY for new in RENAMES.values())
    assert not set(RENAMES) & set(BY_KEY)

def test_rename_is_identity_for_new_names():
    assert rename("obd_coolant_temp") == "coolant_temp"
    assert rename("water_temperature") == "coolant_temp"
    assert rename("coolant_temp") == "coolant_temp"

def test_gauge_channels_have_a_scale():
    for c in CHANNELS:
        if c["gauge"]:
            assert c["min"] is not None and c["max"] is not None and c["min"] < c["max"], c["key"]


# ── kafka_id: the sensor_id on the Chronoracer Kafka `data` topic ────────────
# Contract (chronoracer/docs/component-kafka.md): the Kafka message key is the
# sensor id, at most 12 ASCII characters; it also becomes the Influx table name,
# so only line-protocol-safe characters are allowed.
import re  # noqa: E402

_KAFKA_ID = re.compile(r"^[A-Za-z0-9_-]{1,12}$")

def test_every_channel_has_a_kafka_id_within_the_kafka_key_limit():
    for c in CHANNELS:
        assert "kafka_id" in c, c["key"]
        assert _KAFKA_ID.match(c["kafka_id"]), (c["key"], c["kafka_id"])

def test_kafka_ids_are_unique_and_indexed():
    from backend.channels.definitions import BY_KAFKA_ID
    ids = [c["kafka_id"] for c in CHANNELS]
    assert len(ids) == len(set(ids))
    assert set(BY_KAFKA_ID) == set(ids)
    assert BY_KAFKA_ID["tire_prs_fl"]["key"] == "tire_pressure_fl"

def test_short_keys_keep_their_key_as_kafka_id():
    # A key that already fits the limit is its own kafka_id, so the two names
    # only diverge where the limit forces it.
    for c in CHANNELS:
        if len(c["key"]) <= 12:
            assert c["kafka_id"] == c["key"], c["key"]

def test_gps_keys_match_the_server_channel_names():
    # chronoracer/analysis/corolla_channels-2.json names them this way; the
    # old names are kept in RENAMES for recordings made before the change.
    from backend.channels.definitions import BY_KEY, rename
    for old, new in {"gps_latitude": "gps_lat", "gps_altitude": "gps_alt", "gps_hdop": "gps_pdop"}.items():
        assert rename(old) == new and BY_KEY[new]["kafka_id"] == new, old
