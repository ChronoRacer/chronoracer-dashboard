# tests/test_channel_definitions.py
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
