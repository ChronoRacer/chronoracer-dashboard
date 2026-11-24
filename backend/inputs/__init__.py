"""
Driver controls — which inputs exist and how they are started.

The contract (action vocabulary, InputSource) is in backend/inputs/base.py;
each physical input is one module next to it (keyboard.py today). Adding an
input = one class implementing start()/stop() + one line in SOURCES.

Which inputs run is set by config.INPUTS (env INPUTS, comma-separated).
"""

from typing import Callable

from backend.inputs.base import (BUTTONS, TEXT_BACKSPACE, TEXT_PREFIX, TEXT_SPACE, Emit, InputSource,
                                 config_index, is_action, text_action, text_char)
import logging

log = logging.getLogger(__name__)

__all__ = ["BUTTONS", "Emit", "InputSource", "SOURCES", "TEXT_BACKSPACE", "TEXT_PREFIX", "TEXT_SPACE",
           "config_index", "is_action", "make_inputs", "text_action", "text_char"]


def _keyboard(emit: Emit):
    from backend.inputs.keyboard import KeyboardInput
    return KeyboardInput(emit)


def _window(emit: Emit):
    from backend.inputs.window import WindowKeyInput
    return WindowKeyInput(emit)


# name in config.INPUTS → factory(emit) -> InputSource
SOURCES: dict[str, Callable[[Emit], InputSource]] = {
    "keyboard": _keyboard,       # the car: USB keyboards read from /dev/input
    "window": _window,           # a desk: keys pressed in the app's window
}


def make_inputs(names, emit: Emit) -> list:
    """Build the configured input sources. Unknown names are reported and
    skipped, so a typo in INPUTS can't stop the dash from starting. Actions
    outside the vocabulary are dropped before they reach the dash."""
    def checked(action: str) -> None:
        if is_action(action):
            emit(action)
        else:
            log.warning(f"[inputs] ignoring unknown action {action!r}")

    out = []
    for name in names:
        name = name.strip()
        if not name:
            continue
        factory = SOURCES.get(name)
        if factory is None:
            log.warning(f"[inputs] unknown input {name!r} — known: {', '.join(SOURCES)}")
            continue
        out.append(factory(checked))
    return out
