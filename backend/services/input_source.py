"""
Driver controls — the contract every physical (or virtual) input implements.

An input source turns whatever the driver presses into ACTIONS and hands them to
one callback, `emit(action)`. The dash never knows where an action came from:
a USB numpad today, Zigbee buttons or a steering-wheel box later. Adding a new
input = one class implementing start()/stop() + one line in SOURCES.

Action vocabulary (the only strings an input may emit):
    "Up" "Down" "Left" "Right" "OK" "Cancel" "Menu"   dash buttons (handle_button)
    "config:+1" / "config:-1"                          next / previous layout
    "config:<n>"                                       layout n (0-based)

Which inputs run is set by config.INPUTS (env INPUTS, comma-separated).
The pit-wall remote reaches the same handler over MQTT (`button` command) and is
not an input source here.
"""

from typing import Callable, Protocol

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


class InputSource(Protocol):
    def __init__(self, emit: Emit) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...


def _keyboard(emit: Emit):
    from backend.services.keyboard_input import KeyboardInput
    return KeyboardInput(emit)


# name in config.INPUTS → factory(emit) -> InputSource
SOURCES: dict[str, Callable[[Emit], InputSource]] = {
    "keyboard": _keyboard,
}


def make_inputs(names, emit: Emit) -> list:
    """Build the configured input sources. Unknown names are reported and
    skipped, so a typo in INPUTS can't stop the dash from starting. Actions
    outside the vocabulary are dropped before they reach the dash."""
    def checked(action: str) -> None:
        if is_action(action):
            emit(action)
        else:
            print(f"[inputs] ignoring unknown action {action!r}")

    out = []
    for name in names:
        name = name.strip()
        if not name:
            continue
        factory = SOURCES.get(name)
        if factory is None:
            print(f"[inputs] unknown input {name!r} — known: {', '.join(SOURCES)}")
            continue
        out.append(factory(checked))
    return out
