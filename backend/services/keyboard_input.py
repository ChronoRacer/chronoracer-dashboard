"""
KeyboardInput — drive the dash from a USB keyboard / numpad.

Reads key presses straight from the kernel (/dev/input/by-id/*-event-kbd), so it
works whatever window has focus and needs no extra library — only membership of
the `input` group. Plugging the keyboard in after start, or pulling it out, is
handled: the reader rescans every couple of seconds while none is open.

Each press becomes either a dash button name — the same names handle_button()
gets from the pit-wall remote ("Up", "Down", "Left", "Right", "OK", "Cancel",
"Menu") — or a layout action ("config:+1", "config:-1", "config:<index>").

Key map (numpad first, the same action on the main block for a full keyboard):
    8 / ↑        Up           2 / ↓      Down
    4 / ←        Left         6 / →      Right
    Enter / 5    OK           0 / Esc / Backspace   Cancel
    +  / Tab     Menu
    7 / 9        previous / next layout of the active driver profile
    1-5 (top row)  layout 1-5 directly
"""

import glob
import os
import struct
import threading
import time
from typing import Callable, Optional

EV_KEY = 0x01
PRESS = 1                       # 0 = release, 2 = autorepeat (ignored)

# struct input_event { struct timeval time; __u16 type; __u16 code; __s32 value; }
_EVENT = struct.Struct("llHHi")

KEYMAP = {
    72: "Up",    103: "Up",               # KP8, UP
    80: "Down",  108: "Down",             # KP2, DOWN
    75: "Left",  105: "Left",             # KP4, LEFT
    77: "Right", 106: "Right",            # KP6, RIGHT
    96: "OK",    28: "OK",   76: "OK",    # KPENTER, ENTER, KP5
    82: "Cancel", 1: "Cancel", 14: "Cancel",   # KP0, ESC, BACKSPACE
    78: "Menu",  15: "Menu",              # KPPLUS, TAB
    71: "config:-1", 73: "config:+1",     # KP7, KP9
    2: "config:0", 3: "config:1", 4: "config:2", 5: "config:3", 6: "config:4",  # 1-5
}

_RESCAN_SECS = 2.0


def map_event(ev_type: int, code: int, value: int) -> Optional[str]:
    """One kernel input event → action string, or None if it isn't a mapped press."""
    if ev_type != EV_KEY or value != PRESS:
        return None
    return KEYMAP.get(code)


def config_index(action: str, current: int, count: int) -> Optional[int]:
    """Target layout index for a "config:…" action, or None when there is none
    (no configs, or a direct index past the end). ±1 wraps around."""
    if count <= 0 or not action.startswith("config:"):
        return None
    arg = action.split(":", 1)[1]
    if arg in ("+1", "-1"):
        return (current + int(arg)) % count
    idx = int(arg)
    return idx if idx < count else None


def find_keyboards() -> list:
    """Keyboard event devices, stable by-id names first."""
    return sorted(glob.glob("/dev/input/by-id/*-event-kbd"))


class KeyboardInput:
    def __init__(self, on_action: Callable[[str], None]):
        self._on_action = on_action
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self.device: Optional[str] = None

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run, name="KeyboardInput", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _run(self) -> None:
        announced_none = False
        while self._running:
            devs = find_keyboards()
            if not devs:
                if not announced_none:
                    print("[keyboard] no USB keyboard — waiting for one")
                    announced_none = True
                time.sleep(_RESCAN_SECS)
                continue
            announced_none = False
            self.device = devs[0]
            try:
                self._read(self.device)
            except OSError as e:          # unplugged / permission
                print(f"[keyboard] {self.device}: {e}")
            self.device = None
            time.sleep(_RESCAN_SECS)

    def _read(self, path: str) -> None:
        fd = os.open(path, os.O_RDONLY)
        print(f"[keyboard] reading {os.path.basename(path)}")
        try:
            while self._running:
                data = os.read(fd, _EVENT.size * 16)
                if not data:
                    return
                for off in range(0, len(data) - _EVENT.size + 1, _EVENT.size):
                    _, _, ev_type, code, value = _EVENT.unpack_from(data, off)
                    action = map_event(ev_type, code, value)
                    if action:
                        try:
                            self._on_action(action)
                        except Exception as e:
                            print(f"[keyboard] action {action} failed: {e}")
        finally:
            os.close(fd)
