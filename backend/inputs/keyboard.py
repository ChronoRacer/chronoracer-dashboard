"""
KeyboardInput — drive the app from USB keyboards and numpads (an InputSource,
see backend/inputs/base.py for the contract and the action vocabulary).

Reads key presses straight from the kernel (/dev/input/by-id/*-event-kbd), so it
works whatever window has focus and needs no extra library — only membership of
the `input` group. Every connected keyboard is read at once (the numpad for
driving and a full keyboard for typing names), each by its own thread with its
own Shift / Right Alt / CapsLock state. A keyboard plugged in later is picked up
within a couple of seconds; pulling one out just ends its thread.

Each press becomes one action from that vocabulary.

Key map (dash buttons exactly as before the text actions came):
    ↑ ↓ ← →              Up / Down / Left / Right (arrow keys only — numpad 8/2/4/6 do nothing)
    Enter, KP Enter, KP 5    OK
    Esc, KP 0                Cancel
    Tab, KP +                Menu
    KP 7 / KP 9              previous / next layout of the active driver profile
    a … z                    text:a … text:z  (Shift or CapsLock: capitals)
    Right Alt + a c e l n o s x z
                             text:ą ć ę ł ń ó ś ź ż  (Polish programmer layout; Shift/CapsLock: Ą Ć …)
    1 … 0 (top row)          text:1 … text:0  (Shift: ! @ # $ % ^ & * ( ))
    - = [ ] ; ' ` \\ , . /   the character itself, US layout (Shift: _ + { } : " ~ | < > ?)
    Space / Backspace        text:space / text:backspace
Outside a text field the screens give the text actions their old meaning
(Backspace = Cancel, top-row 1–8 = layout 1–8): backend/inputs/base.py.
"""

import glob
import os
import struct
import threading
from dataclasses import dataclass
from typing import Callable, Optional

from backend.inputs.base import TEXT_BACKSPACE, TEXT_PREFIX, TEXT_SPACE
import logging

log = logging.getLogger(__name__)

EV_KEY = 0x01
RELEASE, PRESS, REPEAT = 0, 1, 2       # autorepeat (2) never types or presses

# struct input_event { struct timeval time; __u16 type; __u16 code; __s32 value; }
_EVENT = struct.Struct("llHHi")

# linux/input-event-codes.h
KEY_BACKSPACE, KEY_LEFTSHIFT, KEY_RIGHTSHIFT, KEY_SPACE, KEY_CAPSLOCK, KEY_RIGHTALT = 14, 42, 54, 57, 58, 100

KEYMAP = {                                # dash buttons; modifiers don't change them
    103: "Up", 108: "Down", 105: "Left", 106: "Right",   # arrow keys only (numpad 8/2/4/6 do nothing)
    96: "OK",    28: "OK",   76: "OK",    # KPENTER, ENTER, KP5
    82: "Cancel", 1: "Cancel",            # KP0, ESC
    78: "Menu",  15: "Menu",              # KPPLUS, TAB
    71: "config:-1", 73: "config:+1",     # KP7, KP9
}

LETTERS = {
    16: "q", 17: "w", 18: "e", 19: "r", 20: "t", 21: "y", 22: "u", 23: "i", 24: "o", 25: "p",
    30: "a", 31: "s", 32: "d", 33: "f", 34: "g", 35: "h", 36: "j", 37: "k", 38: "l",
    44: "z", 45: "x", 46: "c", 47: "v", 48: "b", 49: "n", 50: "m",
}
POLISH = {"a": "ą", "c": "ć", "e": "ę", "l": "ł", "n": "ń", "o": "ó", "s": "ś", "x": "ź", "z": "ż"}
SYMBOLS = {                               # code: plain + shifted character (US layout)
    2: "1!", 3: "2@", 4: "3#", 5: "4$", 6: "5%", 7: "6^", 8: "7&", 9: "8*", 10: "9(", 11: "0)",
    12: "-_", 13: "=+", 26: "[{", 27: "]}", 39: ";:", 40: "'\"", 41: "`~", 43: "\\|",
    51: ",<", 52: ".>", 53: "/?",
}

_RESCAN_SECS = 2.0


@dataclass
class Modifiers:
    """Modifier state of ONE keyboard — Shift held on the full keyboard must
    not capitalise what comes from the numpad."""
    shift: bool = False
    altgr: bool = False                   # Right Alt
    caps: bool = False                    # CapsLock (toggled on each press)


def map_event(ev_type: int, code: int, value: int, mods: Optional[Modifiers] = None) -> Optional[str]:
    """One kernel input event → action string, or None if it isn't a mapped
    press. Modifier keys update `mods` (pass the keyboard's own; without one
    nothing is held) and are never actions themselves."""
    if ev_type != EV_KEY:
        return None
    if mods is None:
        mods = Modifiers()
    if code in (KEY_LEFTSHIFT, KEY_RIGHTSHIFT):
        mods.shift = value != RELEASE
        return None
    if code == KEY_RIGHTALT:
        mods.altgr = value != RELEASE
        return None
    if code == KEY_CAPSLOCK:
        if value == PRESS:
            mods.caps = not mods.caps
        return None
    if value != PRESS:
        return None
    return KEYMAP.get(code) or _typed(code, mods)


def _typed(code: int, mods: Modifiers) -> Optional[str]:
    if code == KEY_SPACE:
        return TEXT_SPACE
    if code == KEY_BACKSPACE:
        return TEXT_BACKSPACE
    letter = LETTERS.get(code)
    if letter is not None:
        if mods.altgr:
            letter = POLISH.get(letter, letter)
        return TEXT_PREFIX + (letter.upper() if mods.shift != mods.caps else letter)
    pair = SYMBOLS.get(code)
    if pair is not None:
        return TEXT_PREFIX + pair[1 if mods.shift else 0]
    return None


def find_keyboards() -> list:
    """Keyboard event devices, stable by-id names first."""
    return sorted(glob.glob("/dev/input/by-id/*-event-kbd"))


def open_device(path: str) -> int:
    """A file descriptor to read the device's input events from."""
    return os.open(path, os.O_RDONLY)


class KeyboardInput:
    """Reads every keyboard find_keyboards() lists, one thread each.
    `on_action` is called from those threads — bootstrap.run() hands each action to
    the GUI thread. Discovery and opening are injectable, so tests feed pipes
    instead of /dev/input."""

    def __init__(self, on_action: Callable[[str], None],
                 find_keyboards: Optional[Callable[[], list]] = None,
                 open_device: Optional[Callable[[str], int]] = None,
                 rescan_s: float = _RESCAN_SECS):
        self._on_action = on_action
        self._find = find_keyboards          # None: this module's find_keyboards, looked up per scan
        self._open = open_device             # None: this module's open_device
        self._rescan_s = rescan_s
        self._stopped = threading.Event()
        self._lock = threading.Lock()
        self._readers: dict[str, str] = {}   # device node (real path) -> the path it was opened by
        self._unopenable: set[str] = set()   # said once why; retried on every scan
        self._announced_none = False

    @property
    def devices(self) -> list[str]:
        """The keyboards being read now."""
        with self._lock:
            return sorted(self._readers.values())

    def start(self) -> None:
        self._stopped.clear()
        threading.Thread(target=self._scan_loop, name="KeyboardScan", daemon=True).start()

    def stop(self) -> None:
        """Stop looking for keyboards; each reader ends at its keyboard's next
        event (or when it is pulled out)."""
        self._stopped.set()

    def scan_once(self) -> None:
        """Start a reader for every listed keyboard that has none — two names
        of one device node count once, or every press would come twice."""
        try:
            paths = (self._find or find_keyboards)()
        except OSError as e:
            log.warning(f"[keyboard] can't list keyboards: {e}")
            return
        if not paths:
            if not self._announced_none:
                log.info("[keyboard] no USB keyboard — waiting for one")
                self._announced_none = True
            return
        self._announced_none = False
        for path in paths:
            self._ensure_reader(path)

    # ── internals ────────────────────────────────────────────────────────

    def _scan_loop(self) -> None:
        while not self._stopped.is_set():
            self.scan_once()
            self._stopped.wait(self._rescan_s)

    def _ensure_reader(self, path: str) -> None:
        node = os.path.realpath(path)
        with self._lock:
            if node in self._readers:
                return
        try:
            fd = (self._open or open_device)(path)
        except OSError as e:                  # permission (not in the `input` group), gone again…
            if node not in self._unopenable:
                log.warning(f"[keyboard] can't open {path}: {e}")
                self._unopenable.add(node)
            return
        self._unopenable.discard(node)
        with self._lock:
            self._readers[node] = path
        threading.Thread(target=self._reader, args=(path, node, fd),
                         name=f"KeyboardInput {os.path.basename(path)}", daemon=True).start()

    def _reader(self, path: str, node: str, fd: int) -> None:
        name = os.path.basename(path)
        log.info(f"[keyboard] reading {name}")
        try:
            self._read(fd)
        except OSError as e:                  # unplugged (ENODEV) or a read error
            log.info(f"[keyboard] {name}: {e}")
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
            with self._lock:
                self._readers.pop(node, None)

    def _read(self, fd: int) -> None:
        mods = Modifiers()                    # this keyboard's own
        pending = b""
        while not self._stopped.is_set():
            data = os.read(fd, _EVENT.size * 64)
            if not data:
                return
            pending += data
            whole = len(pending) - len(pending) % _EVENT.size
            for off in range(0, whole, _EVENT.size):
                _, _, ev_type, code, value = _EVENT.unpack_from(pending, off)
                action = map_event(ev_type, code, value, mods)
                if action:
                    self._emit(code, action)
            pending = pending[whole:]

    def _emit(self, code: int, action: str) -> None:
        log.info(f"[keyboard] key {code} → {action}")   # driver presses are rare; useful trackside
        try:
            self._on_action(action)
        except Exception as e:
            log.warning(f"[keyboard] action {action} failed: {e}")
