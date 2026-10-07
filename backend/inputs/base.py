"""
Driver controls — the contract every physical (or virtual) input implements.

An input source turns whatever the driver presses into ACTIONS and hands them to
one callback, `emit(action)`. The dash never knows where an action came from:
a USB numpad today, Zigbee buttons or a steering-wheel box later.

Action vocabulary (the only strings an input may emit):
    "Up" "Down" "Left" "Right" "OK" "Cancel" "Menu"   dash buttons (handle_button)
    "config:+1" / "config:-1"                          next / previous layout
    "config:<n>"                                       layout n (0-based)
    "text:<c>"                                         one typed character: a single
                                                       printable, non-space character
                                                       ("text:a", "text:Ż", "text:7", "text:(")
    "text:space" / "text:backspace"                    the space bar / Backspace

Inputs report what was typed, not what it means: a text field takes the text
actions as they are, and the screen router decides what they do elsewhere
(e.g. "text:backspace" = Cancel, "text:3" = layout 3 —
docs/superpowers/specs/2026-10-07-menu-glowne-design.md §5.2, §8).

The pit-wall remote reaches the same handler over MQTT (`button` command) and is
not an input source here.
"""

from typing import Callable, Optional, Protocol

BUTTONS = ("Up", "Down", "Left", "Right", "OK", "Cancel", "Menu")

TEXT_PREFIX = "text:"
TEXT_SPACE = TEXT_PREFIX + "space"
TEXT_BACKSPACE = TEXT_PREFIX + "backspace"

Emit = Callable[[str], None]


def _typed_char(arg: str) -> bool:
    return len(arg) == 1 and arg.isprintable() and not arg.isspace()


def is_action(action: str) -> bool:
    """True for every string the contract above allows."""
    if action in BUTTONS:
        return True
    if action.startswith("config:"):
        arg = action[len("config:"):]
        return arg in ("+1", "-1") or arg.isdigit()
    if action.startswith(TEXT_PREFIX):
        return action in (TEXT_SPACE, TEXT_BACKSPACE) or _typed_char(action[len(TEXT_PREFIX):])
    return False


def text_action(char: str) -> str:
    """The action that types `char` (" " → "text:space")."""
    if char == " ":
        return TEXT_SPACE
    if not _typed_char(char):
        raise ValueError(f"not a typed character: {char!r}")
    return TEXT_PREFIX + char


def text_char(action: str) -> Optional[str]:
    """The character a text action types ("text:space" → " "); None for
    "text:backspace" and for anything that isn't a typed character."""
    if action == TEXT_SPACE:
        return " "
    if action.startswith(TEXT_PREFIX) and _typed_char(action[len(TEXT_PREFIX):]):
        return action[len(TEXT_PREFIX):]
    return None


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
