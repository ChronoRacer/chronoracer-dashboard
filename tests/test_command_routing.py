from backend.controls.controls import route_extra_command as r


def test_tire_targets():
    assert r("tire_targets", {"fl": "2.1", "fr": 2.15, "rl": 2.0}) == (
        "event/tire_targets", {"fl": 2.1, "fr": 2.15, "rl": 2.0}
    )


def test_fuel_per_lap():
    assert r("fuel_per_lap", "1.3") == ("event/fuel_per_lap", {"pct": 1.3})


def test_pit_target():
    assert r("pit_target", 80) == ("event/pit_target", {"seconds": 80.0})


    assert r("pit_target", {"seconds": 80}) == ("event/pit_target", {"seconds": 80.0})



def test_night_dict_body():
    assert r("night", {"night": False}) == ("event/night", {"night": False})
    assert r("night", {"night": True}) == ("event/night", {"night": True})
