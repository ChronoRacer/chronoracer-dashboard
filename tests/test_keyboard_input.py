"""
Tests for backend/services/keyboard_input.py — key mapping, layout index maths
and the event reader fed from a pipe instead of /dev/input. No hardware.
"""
import os
import threading
import time

import pytest

from backend.services import keyboard_input as ki
from backend.services.keyboard_input import EV_KEY, KeyboardInput, config_index, map_event

KP8, KP2, KPENTER, KP0, KPPLUS, KP7, KP9, KEY_1, KEY_A = 72, 80, 96, 82, 78, 71, 73, 2, 30


@pytest.mark.parametrize("code, action", [
    (KP8, "Up"), (KP2, "Down"), (KPENTER, "OK"), (KP0, "Cancel"), (KPPLUS, "Menu"),
    (KP7, "config:-1"), (KP9, "config:+1"), (KEY_1, "config:0"),
    (103, "Up"), (28, "OK"), (1, "Cancel"),
])
def test_press_maps_to_action(code, action):
    assert map_event(EV_KEY, code, 1) == action


def test_release_repeat_and_unmapped_are_ignored():
    assert map_event(EV_KEY, KP8, 0) is None      # release
    assert map_event(EV_KEY, KP8, 2) is None      # autorepeat
    assert map_event(EV_KEY, KEY_A, 1) is None    # not mapped
    assert map_event(0x04, KP8, 1) is None        # EV_MSC scan code event


def test_config_index_cycles_and_direct():
    assert config_index("config:+1", 2, 3) == 0
    assert config_index("config:-1", 0, 3) == 2
    assert config_index("config:1", 0, 3) == 1
    assert config_index("config:4", 0, 3) is None   # no 5th layout
    assert config_index("config:+1", 0, 0) is None  # no layouts at all
    assert config_index("Up", 0, 3) is None


def test_reader_delivers_presses_from_device(monkeypatch):
    r, w = os.pipe()
    path = f"/proc/self/fd/{r}"
    monkeypatch.setattr(ki, "find_keyboards", lambda: [path])
    got = []
    kb = KeyboardInput(got.append)
    ev = ki._EVENT
    os.write(w, ev.pack(0, 0, 0x04, 4, 458849)       # EV_MSC, ignored
             + ev.pack(0, 0, EV_KEY, KP9, 1)         # press
             + ev.pack(0, 0, EV_KEY, KP9, 0)         # release
             + ev.pack(0, 0, EV_KEY, KPENTER, 1))
    t = threading.Thread(target=kb._read, args=(path,), daemon=True)
    kb._running = True
    t.start()
    deadline = time.time() + 2
    while len(got) < 2 and time.time() < deadline:
        time.sleep(0.01)
    kb.stop()
    os.close(w)                                        # EOF ends the read loop
    t.join(timeout=2)
    assert got == ["config:+1", "OK"]
