from backend.controls.commands import route_extra_command as r


def test_tire_targets():
    assert r("tire_targets", {"fl": "2.1", "fr": 2.15, "rl": 2.0}) == (
        "event/tire_targets", {"fl": 2.1, "fr": 2.15, "rl": 2.0}
    )


def test_fuel_per_lap():
    assert r("fuel_per_lap", "1.3") == ("event/fuel_per_lap", {"pct": 1.3})


def test_pit_target():
    assert r("pit_target", 80) == ("event/pit_target", {"seconds": 80.0})


def test_view_known_and_unknown():
    assert r("view", "stint") == ("event/set_view", {"view": "stint"})
    assert r("view", "nope") is None


def test_night_variants():
    for b in (1, True, "1", "on", "true"):
        assert r("night", b) == ("event/night", {"night": True})
    assert r("night", "0") == ("event/night", {"night": False})


def test_unknown_type():
    assert r("dance", "x") is None


# I1: the pit-wall server (spec R47) posts dict bodies for these four
# commands — a scalar-only parser silently drops them (falls through to
# "unhandled command type"), and `night` was worse: a non-empty dict body
# is truthy regardless of its "night" value, so `{"night": false}` turned
# night mode ON.

def test_fuel_per_lap_dict_body():
    assert r("fuel_per_lap", {"pct": 1.3}) == ("event/fuel_per_lap", {"pct": 1.3})


def test_pit_target_dict_body():
    assert r("pit_target", {"seconds": 80}) == ("event/pit_target", {"seconds": 80.0})


def test_view_dict_body():
    assert r("view", {"view": "stint"}) == ("event/set_view", {"view": "stint"})
    assert r("view", {"view": "nope"}) is None


def test_night_dict_body():
    assert r("night", {"night": False}) == ("event/night", {"night": False})
    assert r("night", {"night": True}) == ("event/night", {"night": True})
