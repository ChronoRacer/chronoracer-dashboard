"""
Tests for backend/inputs/keyboard.py — the key map (dash buttons, letters,
digits, punctuation, Polish letters on Right Alt), modifier state, and the
reader of every connected keyboard fed from pipes instead of /dev/input
(device discovery and opening are injected). No hardware.
"""
import os
import threading
import time

import pytest

from backend.inputs import keyboard as ki
from backend.inputs.base import is_action
from backend.inputs.keyboard import EV_KEY, KeyboardInput, Modifiers, map_event

# linux/input-event-codes.h
KEY_ESC, KEY_1, KEY_2, KEY_9, KEY_0, KEY_MINUS, KEY_EQUAL, KEY_BACKSPACE, KEY_TAB = 1, 2, 3, 10, 11, 12, 13, 14, 15
KEY_Q, KEY_ENTER, KEY_LEFTCTRL, KEY_A, KEY_S, KEY_L = 16, 28, 29, 30, 31, 38
KEY_SEMICOLON, KEY_APOSTROPHE, KEY_GRAVE, KEY_LEFTSHIFT, KEY_BACKSLASH = 39, 40, 41, 42, 43
KEY_Z, KEY_X, KEY_C, KEY_B, KEY_N, KEY_COMMA, KEY_DOT, KEY_SLASH = 44, 45, 46, 48, 49, 51, 52, 53
KEY_RIGHTSHIFT, KEY_LEFTALT, KEY_SPACE, KEY_CAPSLOCK, KEY_F1 = 54, 56, 57, 58, 59
KEY_E, KEY_O = 18, 24
KP7, KP8, KP9, KP4, KP5, KP6, KPPLUS, KP2, KP0, KPENTER = 71, 72, 73, 75, 76, 77, 78, 80, 82, 96
KEY_RIGHTALT, KEY_UP, KEY_LEFT, KEY_RIGHT, KEY_DOWN, KEY_DELETE = 100, 103, 105, 106, 108, 111
EV_MSC = 0x04
PRESS, RELEASE, REPEAT = 1, 0, 2


def press(code, **mods):
    return map_event(EV_KEY, code, PRESS, Modifiers(**mods))


# ── the key map ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("code, action", [
    # dash buttons: exactly as before the text actions came
    (KEY_UP, "Up"), (KEY_DOWN, "Down"), (KEY_LEFT, "Left"), (KEY_RIGHT, "Right"),
    (KPENTER, "OK"), (KEY_ENTER, "OK"), (KP5, "OK"),
    (KP0, "Cancel"), (KEY_ESC, "Cancel"),
    (KPPLUS, "Menu"), (KEY_TAB, "Menu"),
    (KP7, "config:-1"), (KP9, "config:+1"),
    # text
    (KEY_A, "text:a"), (KEY_Z, "text:z"), (KEY_Q, "text:q"),
    (KEY_1, "text:1"), (KEY_9, "text:9"), (KEY_0, "text:0"),
    (KEY_SPACE, "text:space"), (KEY_BACKSPACE, "text:backspace"),
    (KEY_MINUS, "text:-"), (KEY_EQUAL, "text:="), (KEY_DOT, "text:."), (KEY_COMMA, "text:,"),
    (KEY_SLASH, "text:/"), (KEY_APOSTROPHE, "text:'"), (KEY_SEMICOLON, "text:;"),
    (KEY_GRAVE, "text:`"), (KEY_BACKSLASH, "text:\\"),
])
def test_press_maps_to_action(code, action):
    assert map_event(EV_KEY, code, PRESS) == action          # no modifier state given
    assert press(code) == action


@pytest.mark.parametrize("code, mods, action", [
    (KEY_A, {"shift": True}, "text:A"),
    (KEY_A, {"caps": True}, "text:A"),
    (KEY_A, {"caps": True, "shift": True}, "text:a"),
    (KEY_A, {"altgr": True}, "text:ą"),
    (KEY_C, {"altgr": True}, "text:ć"),
    (KEY_E, {"altgr": True}, "text:ę"),
    (KEY_L, {"altgr": True}, "text:ł"),
    (KEY_N, {"altgr": True}, "text:ń"),
    (KEY_O, {"altgr": True}, "text:ó"),
    (KEY_S, {"altgr": True}, "text:ś"),
    (KEY_X, {"altgr": True}, "text:ź"),
    (KEY_Z, {"altgr": True}, "text:ż"),
    (KEY_Z, {"altgr": True, "shift": True}, "text:Ż"),
    (KEY_L, {"altgr": True, "caps": True}, "text:Ł"),
    (KEY_S, {"altgr": True, "caps": True, "shift": True}, "text:ś"),
    (KEY_B, {"altgr": True}, "text:b"),                    # no Polish letter there: plain
    (KEY_1, {"shift": True}, "text:!"),
    (KEY_2, {"shift": True}, "text:@"),
    (KEY_9, {"shift": True}, "text:("),
    (KEY_0, {"shift": True}, "text:)"),
    (KEY_1, {"caps": True}, "text:1"),                     # CapsLock is for letters only
    (KEY_MINUS, {"shift": True}, "text:_"),
    (KEY_EQUAL, {"shift": True}, "text:+"),
    (KEY_SEMICOLON, {"shift": True}, "text::"),
    (KEY_APOSTROPHE, {"shift": True}, 'text:"'),
    (KEY_SLASH, {"shift": True}, "text:?"),
    (KEY_COMMA, {"shift": True}, "text:<"),
    (KEY_SPACE, {"shift": True}, "text:space"),
    (KEY_BACKSPACE, {"shift": True}, "text:backspace"),
    (KEY_UP, {"shift": True}, "Up"),                       # buttons ignore modifiers
    (KEY_TAB, {"shift": True}, "Menu"),
    (KEY_ENTER, {"altgr": True}, "OK"),
])
def test_press_with_modifiers(code, mods, action):
    assert press(code, **mods) == action


def test_release_repeat_and_unmapped_are_ignored():
    for value in (RELEASE, REPEAT):
        assert map_event(EV_KEY, KEY_UP, value) is None
        assert map_event(EV_KEY, KEY_A, value) is None
    for numpad_digit in (KP8, KP2, KP4, KP6):              # numpad 8/2/4/6 don't steer or type
        assert press(numpad_digit) is None
    for other in (KEY_F1, KEY_DELETE, KEY_LEFTCTRL, KEY_LEFTALT):
        assert press(other) is None
    assert map_event(EV_MSC, KEY_UP, PRESS) is None          # scan-code event


def test_modifier_keys_change_state_but_emit_nothing():
    mods = Modifiers()
    assert map_event(EV_KEY, KEY_LEFTSHIFT, PRESS, mods) is None and mods.shift
    assert map_event(EV_KEY, KEY_LEFTSHIFT, REPEAT, mods) is None and mods.shift
    assert map_event(EV_KEY, KEY_A, PRESS, mods) == "text:A"
    assert map_event(EV_KEY, KEY_LEFTSHIFT, RELEASE, mods) is None and not mods.shift
    assert map_event(EV_KEY, KEY_RIGHTSHIFT, PRESS, mods) is None and mods.shift
    map_event(EV_KEY, KEY_RIGHTSHIFT, RELEASE, mods)
    assert map_event(EV_KEY, KEY_RIGHTALT, PRESS, mods) is None and mods.altgr
    assert map_event(EV_KEY, KEY_Z, PRESS, mods) == "text:ż"
    assert map_event(EV_KEY, KEY_RIGHTALT, RELEASE, mods) is None and not mods.altgr
    assert map_event(EV_KEY, KEY_Z, PRESS, mods) == "text:z"


def test_capslock_toggles_on_press_only():
    mods = Modifiers()
    map_event(EV_KEY, KEY_CAPSLOCK, PRESS, mods)
    map_event(EV_KEY, KEY_CAPSLOCK, REPEAT, mods)
    map_event(EV_KEY, KEY_CAPSLOCK, RELEASE, mods)
    assert mods.caps
    assert map_event(EV_KEY, KEY_Q, PRESS, mods) == "text:Q"
    map_event(EV_KEY, KEY_CAPSLOCK, PRESS, mods)
    assert not mods.caps


def test_every_mapped_key_is_in_the_vocabulary():
    for code in range(256):
        for mods in ({}, {"shift": True}, {"altgr": True}, {"altgr": True, "shift": True}, {"caps": True}):
            action = press(code, **mods)
            assert action is None or is_action(action), (code, mods, action)


# ── reading every keyboard ─────────────────────────────────────────────────

class FakeDevices:
    """Keyboards as pipes: find() lists them, open() hands the read end to
    the reader, press() writes kernel input events to the write end."""

    def __init__(self, *paths):
        self.paths = list(paths)
        self.writers = {}                 # path -> write end of its newest pipe
        self._open_fds = []
        self.opened = []
        self.refuse = set()

    def find(self):
        return list(self.paths)

    def open(self, path):
        if path in self.refuse:
            raise PermissionError(13, "Permission denied", path)
        r, w = os.pipe()
        self.writers[path] = w
        self._open_fds.append(w)
        self.opened.append(path)
        return r

    def press(self, path, *codes, value=PRESS):
        os.write(self.writers[path], b"".join(ki._EVENT.pack(0, 0, EV_KEY, c, value) for c in codes))

    def unplug(self, path):
        w = self.writers.pop(path)
        self._open_fds.remove(w)
        os.close(w)                       # EOF for the reader, like a pulled device
        self.paths.remove(path)

    def close_all(self):
        for w in self._open_fds:
            os.close(w)
        self._open_fds.clear()
        self.writers.clear()


def wait_for(cond, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if cond():
            return True
        time.sleep(0.005)
    return cond()


@pytest.fixture
def devices():
    devs = FakeDevices("/dev/input/by-id/usb-numpad-event-kbd", "/dev/input/by-id/usb-keyboard-event-kbd")
    yield devs
    devs.close_all()


def _keyboard(devices, got):
    return KeyboardInput(got.append, find_keyboards=devices.find, open_device=devices.open)


def test_reads_every_keyboard_at_once(devices):
    got = []
    kb = _keyboard(devices, got)
    kb.scan_once()
    numpad, keyboard = devices.paths
    assert wait_for(lambda: sorted(kb.devices) == sorted(devices.paths))
    devices.press(numpad, KP9)
    assert wait_for(lambda: got == ["config:+1"])
    devices.press(keyboard, KEY_A)
    assert wait_for(lambda: got == ["config:+1", "text:a"])
    devices.press(numpad, KPENTER, KPENTER, value=RELEASE)  # releases emit nothing
    devices.press(numpad, KPENTER)
    assert wait_for(lambda: got[-1] == "OK") and len(got) == 3
    kb.stop()


def test_modifiers_are_kept_per_keyboard(devices):
    got = []
    kb = _keyboard(devices, got)
    kb.scan_once()
    first, second = devices.paths
    devices.press(first, KEY_LEFTSHIFT)                     # Shift held on one keyboard…
    devices.press(first, KEY_C)
    assert wait_for(lambda: got == ["text:C"])
    devices.press(second, KEY_C)                            # …doesn't capitalise the other
    assert wait_for(lambda: got == ["text:C", "text:c"])
    devices.press(second, KEY_RIGHTALT, KEY_L)
    devices.press(first, KEY_L)
    assert wait_for(lambda: len(got) == 4)
    assert sorted(got[2:]) == ["text:L", "text:ł"]
    kb.stop()


def test_unplugged_keyboard_ends_its_reader_and_comes_back(devices):
    got = []
    kb = _keyboard(devices, got)
    kb.scan_once()
    numpad, keyboard = list(devices.paths)
    devices.unplug(keyboard)                                # EOF ends that reader only
    assert wait_for(lambda: kb.devices == [numpad])
    devices.press(numpad, KP7)
    assert wait_for(lambda: got == ["config:-1"])
    devices.paths.append(keyboard)                          # plugged back in
    kb.scan_once()
    assert wait_for(lambda: sorted(kb.devices) == sorted([numpad, keyboard]))
    devices.press(keyboard, KEY_ESC)
    assert wait_for(lambda: got == ["config:-1", "Cancel"])
    kb.stop()


def test_scan_does_not_open_a_keyboard_twice(tmp_path):
    node = tmp_path / "event7"
    node.write_bytes(b"")
    by_id, by_path = tmp_path / "by-id-kbd", tmp_path / "by-path-kbd"
    by_id.symlink_to(node)
    by_path.symlink_to(node)
    devs = FakeDevices(str(by_id), str(by_path))
    kb = KeyboardInput(lambda a: None, find_keyboards=devs.find, open_device=devs.open)
    kb.scan_once()
    kb.scan_once()
    assert devs.opened == [str(by_id)]                      # same device node: one reader
    kb.stop()
    devs.close_all()


def test_keyboard_that_cannot_be_opened(devices, capsys):
    numpad, keyboard = devices.paths
    devices.refuse.add(keyboard)
    got = []
    kb = _keyboard(devices, got)
    kb.scan_once()
    kb.scan_once()
    assert wait_for(lambda: kb.devices == [numpad])
    assert capsys.readouterr().out.count("Permission denied") == 1    # said once, not every scan
    devices.refuse.clear()
    kb.scan_once()                                          # e.g. after the group was fixed
    assert wait_for(lambda: sorted(kb.devices) == sorted(devices.paths))
    kb.stop()


def test_a_failing_action_handler_does_not_stop_the_reader(devices):
    calls = []

    def handler(action):
        calls.append(action)
        if len(calls) == 1:
            raise RuntimeError("dash busy")

    kb = KeyboardInput(handler, find_keyboards=devices.find, open_device=devices.open)
    kb.scan_once()
    numpad = devices.paths[0]
    devices.press(numpad, KP5, KP0)
    assert wait_for(lambda: calls == ["OK", "Cancel"])
    kb.stop()


def test_start_finds_keyboards_plugged_in_later(devices):
    got = []
    plugged = []
    kb = KeyboardInput(got.append, find_keyboards=lambda: list(plugged), open_device=devices.open,
                       rescan_s=0.02)
    kb.start()
    try:
        time.sleep(0.05)
        assert kb.devices == []
        plugged.append(devices.paths[0])
        assert wait_for(lambda: kb.devices == [devices.paths[0]])
        devices.press(devices.paths[0], KPPLUS)
        assert wait_for(lambda: got == ["Menu"])
    finally:
        kb.stop()
    assert wait_for(lambda: not any(t.name == "KeyboardScan" and t.is_alive()
                                    for t in threading.enumerate()))
