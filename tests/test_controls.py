"""
Tests for backend/controls/controls.py — the single entry point for every setting and
action, from the car (local) or the pit wall (remote).

The parity table pins every pit-wall command to exactly what the old
old uplink's if/elif chain delivered, so moving to the registry changes no
behaviour.
"""
import json
import pathlib

import pytest

from backend.controls.controls import CONTROLS, ControlCenter, Control, load_policy

REPO = pathlib.Path(__file__).resolve().parents[1]


class Bus:
    def __init__(self):
        self.events = []

    def publish(self, topic, data=None):
        self.events.append((topic, data))

    def delivered(self):
        return [e for e in self.events if e[0] != "control/applied"]


class Clock:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def center(policy=None, clock=None, mono=None, **kw):
    bus = Bus()
    overlay = []
    cc = ControlCenter(bus, policy=policy, clock=clock or Clock(), mono=mono or Clock(0.0), **kw)
    cc.register_handler("overlay", lambda name, p: overlay.append(p))
    return cc, bus, overlay


# ── parity with the old command chain (remote source) ─────────────────────────
TOPIC_CASES = [
    ("position", 3, "event/race_position", {"position": 3, "source": "pitwall"}),
    ("position", "3", "event/race_position", {"position": 3, "source": "pitwall"}),
    ("position", {"positionInClass": 4}, "event/race_position", {"position": 4, "source": "pitwall"}),
    ("position", {"position": 3.7}, "event/race_position", {"position": 3, "source": "pitwall"}),
    ("position", " 5 ", "event/race_position", {"position": 5, "source": "pitwall"}),
    ("race_time", 125, "event/race_time", {"elapsed_secs": 125.0, "running": True}),
    ("racetime", {"elapsedMs": 5000, "running": False}, "event/race_time", {"elapsed_secs": 5.0, "running": False}),
    ("race_clock", {"reset": True}, "event/race_time", {"elapsed_secs": 0.0, "running": True}),
    ("race_time", {"seconds": "10"}, "event/race_time", {"elapsed_secs": 10.0, "running": True}),
    ("race_time", "-5", "event/race_time", {"elapsed_secs": 0.0, "running": True}),
    ("profile", "Corolla", "event/set_profile", {"profile": "Corolla", "source": "pitwall"}),
    ("profile", {"name": "Corolla", "config": 2}, "event/set_profile",
     {"profile": "Corolla", "source": "pitwall", "config": 2}),
    ("target_lap", "2:10.5", "event/target_lap", "2:10.5"),
    ("target", 130, "event/target_lap", 130),
    ("best_lap", 129.8, "event/best_lap", 129.8),
    ("bestlap", {"ms": 129800}, "event/best_lap", {"ms": 129800}),
    ("gap", "12.3", "event/gap_ahead", "12.3"),
    ("gap_ahead", "", "event/gap_ahead", ""),
    ("stint_start", "", "event/stint_cmd", {"action": "start"}),
    ("stintreset", "", "event/stint_cmd", {"action": "reset"}),
    ("stint_set", "1:00", "event/stint_cmd", {"action": "set", "body": "1:00"}),
    ("stint_correct", "+0:30", "event/stint_cmd", {"action": "correction", "body": "+0:30"}),
    ("race_set", {"remaining_s": 3600}, "event/race_cmd", {"action": "set", "body": {"remaining_s": 3600}}),
    ("race_clear", "", "event/race_cmd", {"action": "clear"}),
    ("save_config", "", "event/save_layout", {"source": "pitwall"}),
    ("tire_targets", {"fl": 2.1, "rr": "2.2"}, "event/tire_targets", {"fl": 2.1, "rr": 2.2}),
    ("fuel_per_lap", 1.3, "event/fuel_per_lap", {"pct": 1.3}),
    ("pit_target", {"seconds": 42}, "event/pit_target", {"seconds": 42.0}),
    ("view", "PIT", "event/set_view", {"view": "pit"}),
    ("night", "on", "event/night", {"night": True}),
]


@pytest.mark.parametrize("name, value, topic, payload", TOPIC_CASES)
def test_remote_commands_deliver_what_the_old_chain_did(name, value, topic, payload):
    cc, bus, overlay = center()
    r = cc.apply(name, value, source="remote")
    assert r.ok, r
    assert bus.delivered() == [(topic, payload)]
    assert overlay == []


@pytest.mark.parametrize("name, value, expected", [
    ("flag", "yellow", {"type": "yellow", "message": "", "source": "pitwall"}),
    ("FLAG", " FCY ", {"type": "safety", "message": "", "source": "pitwall"}),
    ("box_now", "", {"type": "pit", "message": "BOX NOW", "source": "pitwall"}),
    ("box_now", "BOX 2 LAPS", {"type": "pit", "message": "BOX 2 LAPS", "source": "pitwall"}),
    ("text", "Dobre tempo", {"type": "info", "message": "Dobre tempo", "source": "pitwall"}),
    ("msg", "x", {"type": "info", "message": "x", "source": "pitwall"}),
])
def test_driver_messages_go_to_the_overlay(name, value, expected):
    cc, bus, overlay = center()
    assert cc.apply(name, value, source="remote").ok
    assert overlay == [expected]
    assert bus.delivered() == []


def test_button_carries_the_ack_id():
    cc, bus, _ = center()
    assert cc.apply("button", "enter", source="remote", meta={"id": "b1"}).ok
    assert bus.delivered() == [("event/remote_button", {"key": "OK", "source": "pitwall", "id": "b1"})]
    cc.apply("button", {"button": "Back"}, source="remote")
    assert bus.delivered()[-1] == ("event/remote_button", {"key": "Cancel", "source": "pitwall", "id": None})


@pytest.mark.parametrize("name, value", [
    ("flag", "purple"), ("position", "x"), ("position", True), ("position", 3.7), ("position", 3.0),
    ("race_time", "abc"), ("profile", ""), ("button", "jump"), ("view", "garage"),
    ("night", "maybe"), ("tire_targets", {"xx": 1}), ("fuel_per_lap", None), ("target_lap", None),
])
def test_invalid_values_deliver_nothing(name, value):
    cc, bus, overlay = center()
    r = cc.apply(name, value, source="remote")
    assert (r.ok, r.reason) == (False, "invalid")
    assert bus.events == [] and overlay == []


# ── layout ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("value, payload", [
    (2, {"index": 2}), ("0", {"index": 0}), ("+1", {"step": 1}), ("-1", {"step": -1}),
    ("next", {"step": 1}), ("prev", {"step": -1}), ("config:+1", {"step": 1}),
    ("config:3", {"index": 3}), ({"index": 4}, {"index": 4}), ({"step": -1}, {"step": -1}),
])
def test_layout_forms(value, payload):
    cc, bus, _ = center()
    assert cc.apply("layout", value, source="local").ok
    assert bus.delivered() == [("event/set_layout", dict(payload, source="car"))]


@pytest.mark.parametrize("value", [8, -1, "+2", True, {"step": 2}, {"step": True}, {}, "config:", 2.0, "²",
                                   pytest.param("9" * 5000, id="5000-digits")])
def test_layout_rejects(value):
    cc, bus, _ = center()
    assert cc.apply("layout", value, source="local").reason == "invalid"


# ── entry-point guarantees ────────────────────────────────────────────────────
def test_unknown_and_bad_source():
    cc, bus, _ = center()
    assert cc.apply("launch_control", 1, source="remote").reason == "unknown"
    assert cc.apply("view", "pit", source="satellite").reason == "bad_source"
    assert bus.events == []


def test_policy_refuses_per_source():
    cc, bus, _ = center(policy={"view": {"local": True, "remote": False}})
    assert cc.apply("view", "pit", source="remote").reason == "not_allowed"
    assert bus.events == []
    assert cc.apply("view", "pit", source="local").ok


def test_parser_and_delivery_errors_never_escape():
    boom = Control("boom", "action", lambda v, ctx: 1 / 0, topic="event/x")
    bad = Control("bad", "action", lambda v, ctx: {"a": 1}, handler="missing")
    cc = ControlCenter(Bus(), controls=[boom, bad])
    assert cc.apply("boom", 1, source="local").reason == "error"
    assert cc.apply("bad", 1, source="local").reason == "error"

    class ExplodingBus(Bus):
        def publish(self, topic, data=None):
            raise RuntimeError("subscriber crashed")
    cc2 = ControlCenter(ExplodingBus())
    assert cc2.apply("view", "pit", source="local").reason == "error"


def test_remote_rate_limit_and_refill():
    mono = Clock(0.0)
    cc, bus, _ = center(mono=mono, remote_rate=2.0, remote_burst=3.0)
    results = [cc.apply("tire_targets", {"fl": 2.0}, source="remote").reason for _ in range(5)]
    assert results == ["ok", "ok", "ok", "rate_limited", "rate_limited"]
    assert cc.apply("tire_targets", {"fl": 2.0}, source="local").ok     # local never limited
    mono.t += 1.0                                                       # 2 tokens back
    assert cc.apply("tire_targets", {"fl": 2.0}, source="remote").ok


def test_wall_clock_jumps_never_block_commands():
    wall, mono = Clock(10_000.0), Clock(0.0)
    cc, _, _ = center(clock=wall, mono=mono, remote_rate=2.0, remote_burst=2.0)
    assert cc.apply("tire_targets", {"fl": 2.0}, source="remote").ok
    wall.t -= 3600                                  # NTP steps the wall clock back an hour
    assert cc.apply("tire_targets", {"fl": 2.0}, source="remote").ok
    mono.t -= 5                                     # even a misbehaving monotonic source
    assert cc.apply("tire_targets", {"fl": 2.0}, source="remote").reason == "rate_limited"
    mono.t += 10
    assert cc.apply("tire_targets", {"fl": 2.0}, source="remote").ok


def test_driver_safety_messages_bypass_the_rate_limit():
    cc, _, overlay = center(remote_rate=0.0, remote_burst=1.0)
    assert cc.apply("tire_targets", {"fl": 2.0}, source="remote").ok
    assert cc.apply("tire_targets", {"fl": 2.0}, source="remote").reason == "rate_limited"
    for name, body in [("flag", "red"), ("box_now", ""), ("message", "x")] * 10:
        assert cc.apply(name, body, source="remote").ok
    assert len(overlay) == 30


def test_gui_heavy_controls_have_a_minimum_interval():
    mono = Clock(0.0)
    cc, bus, _ = center(mono=mono)
    assert cc.apply("layout", 1, source="remote").ok
    assert cc.apply("layout", 2, source="remote").reason == "rate_limited"
    assert cc.apply("layout", 2, source="local").ok                   # the car itself is never throttled
    mono.t += 0.6
    assert cc.apply("layout", 2, source="remote").ok


def test_guard_refuses_before_delivery():
    cc, bus, _ = center()
    seen = []
    cc.register_guard("layout", lambda p, src: seen.append((p, src)) or "busy")
    r = cc.apply("layout", 1, source="remote")
    assert (r.ok, r.reason) == (False, "busy")
    assert bus.events == [] and seen == [({"index": 1, "source": "pitwall"}, "remote")]
    cc.register_guard("layout", lambda p, src: 1 / 0)
    assert cc.apply("layout", 1, source="local").reason == "error"
    with pytest.raises(ValueError):
        cc.register_guard("warp_drive", lambda p, s: None)


def test_deferred_control_is_reported_by_its_consumer():
    cc, bus, _ = center()
    assert cc.apply("layout", "+1", source="local").ok
    assert [t for t, _ in bus.events] == ["event/set_layout"]           # no premature "applied"
    assert "layout" not in cc.state()
    cc.report("layout", {"index": 1, "name": "Silnik"}, "local")
    assert bus.events[-1] == ("control/applied", {"name": "layout", "kind": "setting", "source": "local",
                                                  "value": {"index": 1, "name": "Silnik"}, "ts": 1000.0})
    assert cc.state()["layout"]["value"] == {"index": 1, "name": "Silnik"}
    cc.report("warp_drive", 1, "local")                                 # ignored, never raises
    cc.report("layout", 1, "satellite")


def test_quiet_controls_are_neither_logged_nor_echoed(capsys):
    cc, bus, _ = center()
    for name, body in [("race_time", 12), ("position", 3), ("gap", "1.2"), ("button", "ok")]:
        assert cc.apply(name, body, source="remote").ok
    assert not [e for e in bus.events if e[0] == "control/applied"]
    assert "[controls]" not in capsys.readouterr().out
    assert cc.state()["race_time"]["value"] == {"elapsed_secs": 12.0, "running": True}


def test_source_is_required():
    cc, _, _ = center()
    with pytest.raises(TypeError):
        cc.apply("view", "pit")


def test_applied_is_announced_and_settings_remembered():
    clock = Clock(1234.0)
    cc, bus, _ = center(clock=clock)
    cc.apply("view", "stop", source="local")
    cc.apply("stint_start", None, source="remote")
    announced = [d for t, d in bus.events if t == "control/applied"]
    assert announced[0] == {"name": "view", "kind": "setting", "source": "local",
                            "value": {"view": "stop"}, "ts": 1234.0}
    assert announced[1]["name"] == "stint_start" and announced[1]["kind"] == "action"
    assert cc.state() == {"view": {"value": {"view": "stop"}, "source": "local", "ts": 1234.0}}


def test_local_source_label():
    cc, bus, overlay = center()
    cc.apply("message", "test", source="local")
    cc.apply("position", 2, source="local")
    assert overlay[0]["source"] == "car"
    assert bus.delivered()[-1] == ("event/race_position", {"position": 2, "source": "car"})


# ── registry integrity ────────────────────────────────────────────────────────
def test_registry_builds_and_rejects_duplicates():
    ControlCenter(Bus())                                 # the shipped registry is valid
    dup = [Control("a", "action", lambda v, c: {}, topic="t", aliases=("b",)),
           Control("b", "action", lambda v, c: {}, topic="t")]
    with pytest.raises(ValueError):
        ControlCenter(Bus(), controls=dup)
    with pytest.raises(ValueError):
        ControlCenter(Bus(), controls=[Control("c", "action", lambda v, c: {}, topic="t", handler="h")])


def test_describe_lists_every_control_with_policy():
    cc, _, _ = center(policy={c.name: {"local": True, "remote": c.name != "flag"} for c in CONTROLS})
    d = {x["name"]: x for x in cc.describe()}
    assert set(d) == {c.name for c in CONTROLS}
    assert d["flag"]["allowed"] == {"local": True, "remote": False}
    assert d["view"]["schema"]["type"] == "enum"


def test_shipped_policy_file_matches_registry():
    data = json.loads((REPO / "config" / "controls_policy.json").read_text())
    entries = {k: v for k, v in data.items() if not k.startswith("_")}
    assert set(entries) == {c.name for c in CONTROLS}
    assert all(isinstance(v, dict) and set(v) == {"local", "remote"} and
               all(isinstance(b, bool) for b in v.values()) for v in entries.values())


# ── policy loading never raises ───────────────────────────────────────────────
def test_load_policy_fallbacks(tmp_path, capsys):
    assert load_policy(None)["view"] == {"local": True, "remote": True}
    assert load_policy(str(tmp_path / "missing.json"))["view"]["remote"] is True

    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert load_policy(str(broken))["flag"]["remote"] is True

    arr = tmp_path / "arr.json"
    arr.write_text("[1, 2]")
    assert load_policy(str(arr))["flag"]["remote"] is True

    mixed = tmp_path / "mixed.json"
    mixed.write_text(json.dumps({"_note": "x", "view": {"remote": False}, "night": {"local": "no"},
                                 "flag": "off", "warp_drive": {"local": False}}))
    pol = load_policy(str(mixed))
    assert pol["view"] == {"local": True, "remote": False}
    assert pol["night"] == {"local": True, "remote": True}     # non-bool → default kept
    assert pol["flag"] == {"local": True, "remote": True}      # non-object → default kept
    out = capsys.readouterr().out
    assert "warp_drive" in out and "night.local" in out


# ── deliberate differences from the old chain (hardening) ─────────────────────
def test_hardening_rejects_values_the_old_chain_misapplied():
    cc, bus, _ = center()
    # old: "nan" published elapsed 0.0 (reset the race clock), "inf" published Infinity,
    # a bool elapsed became 1 s
    for body in ("nan", "inf", {"elapsed": True}, {"elapsedMs": True}):
        assert cc.apply("race_time", body, source="remote").reason == "invalid"
    # old: {"position": true} set position 1
    assert cc.apply("position", {"position": True}, source="remote").reason == "invalid"
    # old: a non-string type raised inside the handler
    assert cc.apply(5, "x", source="remote").reason == "unknown"
    assert cc.apply(["flag"], "x", source="remote").reason == "unknown"
    assert bus.events == []


def test_hardening_reads_fields_the_old_chain_printed_raw():
    cc, _, overlay = center()
    cc.apply("box_now", {"message": "BOX 1 LAP"}, source="remote")     # old: showed the dict's repr
    cc.apply("message", {"text": "Tempo OK"}, source="remote")
    cc.apply("flag", {"flag": "yellow"}, source="remote")              # old: ignored a dict body
    assert [o["message"] for o in overlay[:2]] == ["BOX 1 LAP", "Tempo OK"]
    assert overlay[2]["type"] == "yellow"
    assert cc.apply(" Flag ", "red", source="remote").ok               # stray spaces in type


def test_build_control_center_wires_policy_and_overlay(tmp_path):
    from backend.controls.controls import build_control_center
    pol = tmp_path / "p.json"
    pol.write_text(json.dumps({"message": {"remote": False}}))
    shown = []
    cc = build_control_center(Bus(), lambda t, message="", source="": shown.append((t, message, source)), str(pol))
    assert cc.apply("flag", "red", source="remote").ok
    assert cc.apply("message", "hi", source="remote").reason == "not_allowed"
    assert cc.apply("message", "hi", source="local").ok
    assert shown == [("red", "", "pitwall"), ("info", "hi", "car")]

