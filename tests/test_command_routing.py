from backend.commands import route_extra_command as r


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
