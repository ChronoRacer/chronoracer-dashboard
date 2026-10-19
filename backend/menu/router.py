"""
route() — which action the screen on top gets for one input action.

Inputs (keyboard, pit wall) don't know what is on screen, so a letter key
always arrives as text:<char>. Only a screen with an active text field takes
text; anywhere else letters do nothing (they must never switch anything while
driving), Backspace keeps its old meaning (Cancel) and the digits 1–8 pick
layout 1–8 — which is what the top-row digits did before text input existed.
"""
from typing import Optional

TEXT = "text:"
LAYOUT_DIGITS = "12345678"


def route(action: str, accepts_text: bool) -> Optional[str]:
    """The action to hand to the screen, or None to drop it."""
    if not action.startswith(TEXT) or accepts_text:
        return action
    key = action[len(TEXT):]
    if key == "backspace":
        return "Cancel"
    if len(key) == 1 and key in LAYOUT_DIGITS:
        return f"config:{int(key) - 1}"
    return None
