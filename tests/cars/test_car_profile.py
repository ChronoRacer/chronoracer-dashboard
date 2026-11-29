# tests/cars/test_car_profile.py
import json
import pathlib
import pytest
from backend.cars.profile import load_profile

REPO = pathlib.Path(__file__).resolve().parents[2]

def test_corolla_profile(tmp_path):
    p = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_path / "l.json"))
    assert [s["type"] for s in p.sources] == ["toyota_poll", "racebox"]
    lim = p.limits()
    assert lim["rpm"] == {"max": 6500} and lim["coolant_temp"] == {"warning": 105, "alarm": 113}
    assert lim["wheel_speed_fl"]["max"] == 200

def test_mx5_profile_loads(tmp_path):
    p = load_profile("mx5_nc", root=str(REPO), limits_path=str(tmp_path / "l.json"))
    assert p.sources[0]["type"] == "mx5_can_sniff" and p.sources[0]["skip"] == ["coolant_temp"]

def test_local_limits_override_and_persist(tmp_path):
    lp = tmp_path / "l.json"
    p = load_profile("corolla_hev", root=str(REPO), limits_path=str(lp))
    p.set_limit("coolant_temp", {"warning": 100, "alarm": 110})
    again = load_profile("corolla_hev", root=str(REPO), limits_path=str(lp))
    assert again.limits()["coolant_temp"] == {"warning": 100, "alarm": 110}
    assert json.loads(lp.read_text())["corolla_hev"]["coolant_temp"]["alarm"] == 110

def test_broken_local_limits_are_ignored(tmp_path, capsys):
    lp = tmp_path / "l.json"; lp.write_text("{not json")
    p = load_profile("corolla_hev", root=str(REPO), limits_path=str(lp))
    assert p.limits()["rpm"] == {"max": 6500}
    assert "car_limits" in capsys.readouterr().out

def test_missing_profile_stops_with_a_clear_message(tmp_path):
    with pytest.raises(SystemExit, match="no profile cars/nope.json"):
        load_profile("nope", root=str(tmp_path))
