"""
WindowKeyInput — drive the app from the keys pressed in its own window (an
InputSource, see backend/inputs/base.py for the contract and the action
vocabulary).

For a desk without the car's keyboards: backend/inputs/keyboard.py reads
/dev/input, which only Linux has, so on a laptop the dash would stay on the
main menu. Turned on with INPUTS=window; the car keeps INPUTS=keyboard (both
at once on the Pi would take every press twice).

The keys are the car's (backend/inputs/keyboard.py):
    ↑ ↓ ← →                  Up / Down / Left / Right
    Enter, KP Enter, KP 5    OK
    Esc, KP 0                Cancel
    Tab, KP +                Menu
    KP 7 / KP 9              previous / next layout
    Space / Backspace        text:space / text:backspace
    any other key            text:<the character the system's keyboard layout typed>
The rest of the numpad does nothing, and a held key counts once.
"""

from typing import Optional

from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtGui import QWindow

from backend.inputs.base import TEXT_BACKSPACE, TEXT_PREFIX, TEXT_SPACE, Emit

KEYMAP = {                                # whatever modifier is held
    Qt.Key_Up: "Up", Qt.Key_Down: "Down", Qt.Key_Left: "Left", Qt.Key_Right: "Right",
    Qt.Key_Return: "OK", Qt.Key_Enter: "OK",
    Qt.Key_Escape: "Cancel",
    Qt.Key_Tab: "Menu",
    Qt.Key_Space: TEXT_SPACE, Qt.Key_Backspace: TEXT_BACKSPACE,
}
KEYPAD = {
    Qt.Key_5: "OK", Qt.Key_0: "Cancel", Qt.Key_Plus: "Menu",
    Qt.Key_7: "config:-1", Qt.Key_9: "config:+1",
}


def map_key(key: int, text: str, keypad: bool) -> Optional[str]:
    """One key press → action string, or None if the key is not mapped.
    `text` is what the press typed, `keypad` whether Qt reports it as a
    keypad key (on macOS the arrow keys are, so they are looked up first)."""
    action = KEYMAP.get(key)
    if action is not None:
        return action
    if keypad:
        return KEYPAD.get(key)
    if len(text) == 1 and text.isprintable() and not text.isspace():
        return TEXT_PREFIX + text
    return None


class WindowKeyInput(QObject):
    """Emits an action for every mapped key pressed in a window of the app.
    start() and stop() are called on the GUI thread."""

    def __init__(self, emit: Emit):
        super().__init__()
        self._emit = emit

    def start(self) -> None:
        QCoreApplication.instance().installEventFilter(self)

    def stop(self) -> None:
        app = QCoreApplication.instance()
        if app is not None:
            app.removeEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        # Qt hands a press to the window and then to the items inside it, and
        # this filter sees each of those: only the window's one is the press.
        if event.type() == QEvent.KeyPress and isinstance(watched, QWindow) and not event.isAutoRepeat():
            action = map_key(event.key(), event.text(), bool(event.modifiers() & Qt.KeypadModifier))
            if action is not None:
                self._emit(action)
        return False
