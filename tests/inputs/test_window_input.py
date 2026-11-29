"""
Tests for backend/inputs/window.py — driver controls from the app's own
window (INPUTS=window), for a desk where the car's /dev/input keyboards do
not exist: the keys of the car's keyboard are the same actions here, a held
key counts once, and a press counts once although Qt hands it to the window
and then to the items inside it.
"""
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtGui import QKeyEvent, QWindow
from PySide6.QtQml import QQmlApplicationEngine

from backend.inputs import make_inputs

NONE, SHIFT, ALT, KEYPAD = Qt.NoModifier, Qt.ShiftModifier, Qt.AltModifier, Qt.KeypadModifier


@pytest.fixture
def actions(qapp):
    """What the `window` input, built the way the app builds it and started, has emitted."""
    seen = []
    (source,) = make_inputs(["window"], seen.append)
    source.start()
    yield seen
    source.stop()


def send(target, kind, key, text="", modifiers=NONE, repeat=False):
    QCoreApplication.sendEvent(target, QKeyEvent(kind, key, modifiers, text, repeat))


def press(target, key, text="", modifiers=NONE, repeat=False):
    send(target, QEvent.KeyPress, key, text, modifiers, repeat)


@pytest.mark.parametrize("key, modifiers, text, action", [
    # dash buttons, as on the car's keyboard
    (Qt.Key_Up, NONE, "", "Up"), (Qt.Key_Down, NONE, "", "Down"),
    (Qt.Key_Left, NONE, "", "Left"), (Qt.Key_Right, NONE, "", "Right"),
    (Qt.Key_Up, KEYPAD, "", "Up"),                          # macOS reports the arrow keys as keypad keys
    (Qt.Key_Return, NONE, "\r", "OK"), (Qt.Key_Enter, KEYPAD, "\r", "OK"), (Qt.Key_5, KEYPAD, "5", "OK"),
    (Qt.Key_Escape, NONE, "\x1b", "Cancel"), (Qt.Key_0, KEYPAD, "0", "Cancel"),
    (Qt.Key_Tab, NONE, "\t", "Menu"), (Qt.Key_Plus, KEYPAD, "+", "Menu"),
    (Qt.Key_7, KEYPAD, "7", "config:-1"), (Qt.Key_9, KEYPAD, "9", "config:+1"),
    # text: whatever the system's keyboard layout typed
    (Qt.Key_A, NONE, "a", "text:a"), (Qt.Key_A, SHIFT, "A", "text:A"), (Qt.Key_A, ALT, "ą", "text:ą"),
    (Qt.Key_7, NONE, "7", "text:7"), (Qt.Key_0, NONE, "0", "text:0"),
    (Qt.Key_ParenLeft, SHIFT, "(", "text:("), (Qt.Key_Plus, SHIFT, "+", "text:+"),
    (Qt.Key_Space, NONE, " ", "text:space"), (Qt.Key_Backspace, NONE, "\x08", "text:backspace"),
])
def test_a_key_pressed_in_the_window_is_the_action_it_is_in_the_car(actions, key, modifiers, text, action):
    press(QWindow(), key, text, modifiers)
    assert actions == [action]


@pytest.mark.parametrize("key, modifiers, text", [
    # the rest of the numpad does nothing in the car either
    (Qt.Key_8, KEYPAD, "8"), (Qt.Key_2, KEYPAD, "2"), (Qt.Key_4, KEYPAD, "4"), (Qt.Key_6, KEYPAD, "6"),
    (Qt.Key_Minus, KEYPAD, "-"),
    (Qt.Key_Shift, SHIFT, ""), (Qt.Key_F5, NONE, ""), (Qt.Key_Delete, NONE, "\x7f"),
])
def test_a_key_outside_the_map_does_nothing(actions, key, modifiers, text):
    press(QWindow(), key, text, modifiers)
    assert actions == []


def test_a_held_key_counts_once(actions):
    window = QWindow()
    press(window, Qt.Key_Down)
    press(window, Qt.Key_Down, repeat=True)
    press(window, Qt.Key_Down, repeat=True)
    assert actions == ["Down"]


def test_letting_a_key_go_does_nothing(actions):
    send(QWindow(), QEvent.KeyRelease, Qt.Key_Return, "\r")
    assert actions == []


def test_a_press_counts_once_although_qt_hands_it_to_the_window_and_then_to_its_items(actions, qapp):
    engine = QQmlApplicationEngine()
    engine.loadData(b"import QtQuick 6.8\n"
                    b"Window { width: 300; height: 100; visible: true\n"
                    b"    Item { anchors.fill: parent; focus: true } }")
    window = engine.rootObjects()[0]
    for _ in range(5):
        qapp.processEvents()
    press(window, Qt.Key_Return, "\r")
    assert actions == ["OK"]


def test_a_press_that_was_not_sent_to_a_window_is_not_a_key_of_the_dash(actions):
    press(QObject(), Qt.Key_Return, "\r")
    assert actions == []


def test_a_stopped_input_is_silent(qapp):
    seen = []
    (source,) = make_inputs(["window"], seen.append)
    source.start()
    source.stop()
    press(QWindow(), Qt.Key_Return, "\r")
    assert seen == []
