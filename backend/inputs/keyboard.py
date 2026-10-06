"""
KeyboardInput — drive the dash from a USB keyboard / numpad (an InputSource,
see backend/inputs/base.py for the contract and the action vocabulary).

Reads key presses straight from the kernel (/dev/input/by-id/*-event-kbd), so it
works whatever window has focus and needs no extra library — only membership of
the `input` group. Plugging the keyboard in after start, or pulling it out, is
handled: the reader rescans every couple of seconds while none is open.

Each press becomes one action from that vocabulary.

Key map:
    ↑ ↓ ← →      Up / Down / Left / Right (arrow keys only — the numpad digits don't steer);
                 on the plain dash main.Dashboard.input_action turns ↑/↓ into previous/next layout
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
    103: "Up", 108: "Down", 105: "Left", 106: "Right",   # arrow keys only (numpad 8/2/4/6 do nothing)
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
                        print(f"[keyboard] key {code} → {action}", flush=True)   # driver presses are rare; useful trackside
                        try:
                            self._on_action(action)
                        except Exception as e:
                            print(f"[keyboard] action {action} failed: {e}")
        finally:
            os.close(fd)
