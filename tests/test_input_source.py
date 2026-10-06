"""
Tests for backend/services/input_source.py — the driver-controls contract:
action vocabulary, building configured inputs, and filtering bad actions.
"""
import pytest

from backend.services import input_source as isrc
from backend.services.input_source import BUTTONS, is_action, make_inputs


@pytest.mark.parametrize("action", list(BUTTONS) + ["config:+1", "config:-1", "config:0", "config:4"])
def test_vocabulary_accepts(action):
    assert is_action(action)


@pytest.mark.parametrize("action", ["", "up", "Enter", "config:", "config:x", "config:+2", "config:-1x"])
def test_vocabulary_rejects(action):
    assert not is_action(action)


class FakeInput:
    def __init__(self, emit):
        self.emit = emit
        self.started = False

    def start(self):
        self.started = True

    def stop(self):
        pass


def test_make_inputs_builds_known_and_skips_unknown(monkeypatch, capsys):
    monkeypatch.setitem(isrc.SOURCES, "fake", FakeInput)
    got = make_inputs(["fake", " nope ", ""], lambda a: None)
    assert len(got) == 1 and isinstance(got[0], FakeInput)
    assert "unknown input 'nope'" in capsys.readouterr().out


def test_actions_outside_vocabulary_never_reach_the_dash(monkeypatch):
    monkeypatch.setitem(isrc.SOURCES, "fake", FakeInput)
    seen = []
    (inp,) = make_inputs(["fake"], seen.append)
    inp.emit("OK")
    inp.emit("config:+1")
    inp.emit("Launch")
    assert seen == ["OK", "config:+1"]


def test_keyboard_is_registered_and_emits_only_vocabulary():
    from backend.services.keyboard_input import KEYMAP
    assert "keyboard" in isrc.SOURCES
    assert all(is_action(a) for a in KEYMAP.values())
