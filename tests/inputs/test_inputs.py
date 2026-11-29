"""
Tests for backend/inputs/ — the driver-controls contract:
action vocabulary, building configured inputs, and filtering bad actions.
"""
import pytest

import backend.inputs as isrc
from backend.inputs import (BUTTONS, TEXT_BACKSPACE, TEXT_PREFIX, TEXT_SPACE, config_index, is_action,
                            make_inputs, text_action, text_char)


@pytest.mark.parametrize("action", list(BUTTONS) + ["config:+1", "config:-1", "config:0", "config:4",
                                                    "text:a", "text:Z", "text:ą", "text:Ż", "text:7",
                                                    "text:(", "text::", "text:space", "text:backspace"])
def test_vocabulary_accepts(action):
    assert is_action(action)


@pytest.mark.parametrize("action", ["", "up", "Enter", "config:", "config:x", "config:+2", "config:-1x",
                                    "text:", "text:ab", "text: ", "text:\t", "text:\n", "text:\x00",
                                    "text:Space", "text:enter", "Text:a"])
def test_vocabulary_rejects(action):
    assert not is_action(action)


def test_text_actions_and_characters():
    assert TEXT_PREFIX == "text:"
    assert (TEXT_SPACE, TEXT_BACKSPACE) == ("text:space", "text:backspace")
    assert text_action("ł") == "text:ł" and text_action(" ") == "text:space"
    assert text_char("text:Ś") == "Ś" and text_char("text:space") == " "
    for not_a_char in ("text:backspace", "OK", "config:1", "text:ab"):
        assert text_char(not_a_char) is None
    with pytest.raises(ValueError):
        text_action("ab")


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
    inp.emit("text:ą")
    inp.emit("text:ab")
    assert seen == ["OK", "config:+1", "text:ą"]


def test_keyboard_is_registered_and_emits_only_vocabulary():
    from backend.inputs.keyboard import EV_KEY, KEYMAP, Modifiers, map_event
    assert "keyboard" in isrc.SOURCES
    assert all(is_action(a) for a in KEYMAP.values())
    for shift in (False, True):
        for altgr in (False, True):
            for caps in (False, True):
                for code in range(256):
                    action = map_event(EV_KEY, code, 1, Modifiers(shift=shift, altgr=altgr, caps=caps))
                    assert action is None or is_action(action), (code, action)


def test_config_index_cycles_and_direct():
    assert config_index("config:+1", 2, 3) == 0
    assert config_index("config:-1", 0, 3) == 2
    assert config_index("config:1", 0, 3) == 1
    assert config_index("config:4", 0, 3) is None   # no 5th layout
    assert config_index("config:+1", 0, 0) is None  # no layouts at all
    assert config_index("Up", 0, 3) is None


def test_package_exports_contract():
    for name in ("BUTTONS", "Emit", "InputSource", "SOURCES", "TEXT_PREFIX", "TEXT_SPACE",
                 "TEXT_BACKSPACE", "config_index", "is_action", "make_inputs", "text_action", "text_char"):
        assert hasattr(isrc, name), name
