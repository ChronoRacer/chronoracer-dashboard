"""
Driver controls — the contract every physical (or virtual) input implements.

An input source turns whatever the driver presses into ACTIONS and hands them to
one callback, `emit(action)`. The dash never knows where an action came from:
a USB numpad today, Zigbee buttons or a steering-wheel box later.

Action vocabulary (the only strings an input may emit):
    "Up" "Down" "Left" "Right" "OK" "Cancel" "Menu"   dash buttons (handle_button)
    "config:+1" / "config:-1"                          next / previous layout
    "config:<n>"                                       layout n (0-based)

The pit-wall remote reaches the same handler over MQTT (`button` command) and is
not an input source here.
"""

from typing import Callable, Optional, Protocol

BUTTONS = ("Up", "Down", "Left", "Right", "OK", "Cancel", "Menu")

Emit = Callable[[str], None]


def is_action(action: str) -> bool:
    """True for every string the contract above allows."""
    if action in BUTTONS:
        return True
    if action.startswith("config:"):
        arg = action[len("config:"):]
        return arg in ("+1", "-1") or arg.isdigit()
    return False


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


class InputSource(Protocol):
    def __init__(self, emit: Emit) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
