"""
Tests for MqttTelemetryService._handle_command — the pit-wall envelope
{type, body, id} now goes through backend/controls/controls.py. No broker: the service
is built without __init__ and given a ControlCenter and a fake comm sink.
"""
import pytest

from backend.controls.controls import ControlCenter
from backend.mqtt.mqtt_service import MqttTelemetryService, _generic_target


class Bus:
    def __init__(self):
        self.events = []

    def publish(self, topic, data=None):
        self.events.append((topic, data))


@pytest.fixture
def svc():
    s = MqttTelemetryService.__new__(MqttTelemetryService)
    s.bus = Bus()
    s.overlay = []
    s._controls = ControlCenter(s.bus)
    s._controls.register_handler("overlay", lambda name, p: s.overlay.append(p))
    s.comm = []
    s._publish_comm = s.comm.append
    return s


def delivered(s):
    return [e for e in s.bus.events if e[0] != "control/applied"]


def test_legacy_command_with_ack(svc):
    svc._handle_command({"type": "View", "body": "pit", "id": "c1"})
    assert delivered(svc) == [("event/set_view", {"view": "pit"})]
    assert svc.comm == [{"type": "ack", "ackId": "c1", "ok": True}]


def test_invalid_and_unknown_are_acked_with_reason(svc):
    svc._handle_command({"type": "flag", "body": "purple", "id": "c2"})
    svc._handle_command({"type": "teleport", "id": "c3"})
    assert svc.overlay == [] and delivered(svc) == []
    assert svc.comm == [{"type": "ack", "ackId": "c2", "ok": False, "reason": "invalid"},
                        {"type": "ack", "ackId": "c3", "ok": False, "reason": "unknown"}]


def test_no_id_no_ack(svc):
    svc._handle_command({"type": "message", "body": "Box"})
    assert svc.overlay[0]["message"] == "Box"
    assert svc.comm == []


def test_button_ack_waits_for_the_gui(svc):
    svc._handle_command({"type": "button", "body": "ok", "id": "b9"})
    assert delivered(svc) == [("event/remote_button", {"key": "OK", "source": "pitwall", "id": "b9"})]
    assert svc.comm == []                      # acked later by _on_button_done
    svc._handle_command({"type": "button", "body": "nope", "id": "b10"})
    assert svc.comm == [{"type": "ack", "ackId": "b10", "ok": False, "reason": "invalid"}]


def test_status_heartbeat_is_a_no_op(svc):
    svc._handle_command({"type": "status", "id": "h1"})
    assert svc.bus.events == []
    assert svc.comm == [{"type": "ack", "ackId": "h1", "ok": True}]


@pytest.mark.parametrize("cmd, topic, payload", [
    ({"type": "set", "key": "layout", "value": 2}, "event/set_layout", {"index": 2, "source": "pitwall"}),
    ({"type": "set", "body": {"key": "night", "value": True}}, "event/night", {"night": True}),
    ({"type": "do", "action": "stint_start"}, "event/stint_cmd", {"action": "start"}),
    ({"type": "do", "action": "stint_set", "args": "1:30"}, "event/stint_cmd", {"action": "set", "body": "1:30"}),
    ({"type": "SET", "key": "Profile", "value": {"name": "Corolla"}}, "event/set_profile",
     {"profile": "Corolla", "source": "pitwall"}),
])
def test_generic_set_and_do(svc, cmd, topic, payload):
    svc._handle_command(dict(cmd, id="g"))
    assert delivered(svc) == [(topic, payload)]
    assert svc.comm[-1] == {"type": "ack", "ackId": "g", "ok": True}


def test_generic_without_a_name_is_unknown(svc):
    svc._handle_command({"type": "set", "value": 1, "id": "g2"})
    assert svc.comm == [{"type": "ack", "ackId": "g2", "ok": False, "reason": "unknown"}]


def test_policy_refusal_reaches_the_ack(svc):
    svc._controls = ControlCenter(svc.bus, policy={"night": {"local": True, "remote": False}})
    svc._handle_command({"type": "night", "body": "on", "id": "p1"})
    assert svc.comm == [{"type": "ack", "ackId": "p1", "ok": False, "reason": "not_allowed"}]


def test_applied_controls_are_reported(svc):
    svc._on_control_applied("control/applied", {"name": "view", "kind": "setting", "source": "local",
                                                 "value": {"view": "pit"}, "ts": 1})
    svc._on_control_applied("control/applied", "garbage")
    assert svc.comm == [{"type": "control", "name": "view", "kind": "setting", "source": "local",
                         "value": {"view": "pit"}}]


def test_delayed_button_ack_carries_ok(svc):
    svc._on_button_done("event/button_done", {"id": "b1", "key": "OK", "seqBefore": 3, "seq": 4})
    svc._on_button_done("event/button_done", {"key": "OK"})              # no id → no ack
    assert svc.comm == [{"type": "ack", "ackId": "b1", "ok": True, "key": "OK", "seqBefore": 3, "seq": 4}]


def test_non_string_type_is_acked_unknown(svc):
    svc._handle_command({"type": 5, "id": "n1"})
    assert svc.comm == [{"type": "ack", "ackId": "n1", "ok": False, "reason": "unknown"}]


def test_generic_target_shapes():
    assert _generic_target({"key": "view", "value": "pit"}) == ("view", "pit")
    assert _generic_target({"action": "race_clear"}) == ("race_clear", None)
    assert _generic_target({"body": {"name": "layout", "args": "+1"}}) == ("layout", "+1")
    assert _generic_target({"key": "race_set", "body": {"remaining_s": 3600}}) == ("race_set", {"remaining_s": 3600})
    assert _generic_target({"key": "view", "body": "pit"}) == ("view", "pit")
    assert _generic_target({"key": "view", "body": ""}) == ("view", None)
