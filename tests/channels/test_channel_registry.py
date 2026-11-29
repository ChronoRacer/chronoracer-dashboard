# tests/channels/test_channel_registry.py
import pathlib
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry, migrate_sensor_profiles
from backend.data_sources.toyota_poll_service import poll_channels

REPO = pathlib.Path(__file__).resolve().parents[2]

def _reg(tmp_path, extra=frozenset()):
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_path / "l.json"))
    return ChannelRegistry(car, poll_channels() | set(extra))

def test_corolla_entries(tmp_path):
    e = _reg(tmp_path).entries()
    keys = [x["key"] for x in e]
    assert len(keys) == 27 and keys[0] == "steering_angle"
    assert not {"oil_pressure", "brake_pressure", "brake_temp_fl", "tire_pressure_fl"} & set(keys)
    rpm = next(x for x in e if x["key"] == "rpm")
    assert (rpm["max"], rpm["warning"], rpm["alarm"]) == (6500, None, None)
    cool = next(x for x in e if x["key"] == "coolant_temp")
    assert (cool["warning"], cool["alarm"], cool["name"]) == (105, 113, "Coolant")

def test_tyres_appear_with_their_source(tmp_path):
    assert "tire_pressure_fl" in {x["key"] for x in _reg(tmp_path, {"tire_pressure_fl"}).entries()}

def test_entry_for_missing_key(tmp_path):
    r = _reg(tmp_path)
    assert r.entry("oil_pressure")["available"] is False and r.entry("nope") is None

def test_thresholds_and_set_limit(tmp_path):
    r = _reg(tmp_path)
    assert r.thresholds()["coolant_temp"]["alarm"] == 113 and "oil_pressure" not in r.thresholds()
    seen = []
    r.on_change(lambda: seen.append(1))
    assert r.set_limit("coolant_temp", {"warning": 100, "alarm": 110}) and seen
    assert r.thresholds()["coolant_temp"]["alarm"] == 110
    assert not r.set_limit("nope", {"warning": 1})

def test_old_sensor_profiles_edits_go_to_the_mx5_not_the_current_car(tmp_path):
    # The retired registry described the MX-5's add-on senders; its values are
    # that car's, not the Corolla's.
    old = tmp_path / "sensor_profiles.json"
    old.write_text('{"water_temperature": {"warning": 108, "alarm": 111}, "oil_pressure": {"warning": 2.0, "alarm": 1.5}}')
    lp = tmp_path / "l.json"
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(lp))
    migrate_sensor_profiles(str(old), car)
    assert car.limits()["coolant_temp"] == {"warning": 105, "alarm": 113}
    mx5 = load_profile("mx5_nc", root=str(REPO), limits_path=str(lp))
    assert mx5.limits()["coolant_temp"] == {"warning": 108, "alarm": 111}
    assert not old.exists() and (tmp_path / "sensor_profiles.json.migrated").exists()
