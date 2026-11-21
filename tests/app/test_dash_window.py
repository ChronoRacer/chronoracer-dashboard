"""
How the dash window is put on screen (backend/app/bootstrap.py
show_dash_window): in the car it fills the panel and has no frame; on a desk
(DASH_WINDOWED=1) it is an ordinary window of its own size, with a title bar
to move it next to a browser.
"""
import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QWindow
from PySide6.QtQml import QQmlApplicationEngine

from backend.app.bootstrap import show_dash_window

# frontend/DashWindow.qml, as far as showing it goes.
WINDOW_QML = b"""
import QtQuick 6.8
Window { visible: false; flags: Qt.FramelessWindowHint; width: 1280; height: 400 }
"""


@pytest.fixture
def window(qapp):
    engine = QQmlApplicationEngine()
    engine.loadData(WINDOW_QML)
    (win,) = engine.rootObjects()
    yield win
    win.close()


def test_in_the_car_the_dash_fills_its_screen_without_a_frame(window, qapp):
    show_dash_window(window, qapp.primaryScreen(), windowed=False)
    qapp.processEvents()
    assert window.visibility() == QWindow.FullScreen
    assert window.screen() == qapp.primaryScreen()
    assert window.flags() & Qt.FramelessWindowHint


def test_in_the_car_without_a_screen_the_dash_stays_hidden(window, qapp):
    show_dash_window(window, None, windowed=False)
    qapp.processEvents()
    assert not window.isVisible()


def test_on_a_desk_the_dash_is_an_ordinary_window_of_its_own_size(window, qapp):
    show_dash_window(window, qapp.primaryScreen(), windowed=True)
    qapp.processEvents()
    assert window.visibility() == QWindow.Windowed
    assert (window.width(), window.height()) == (1280, 400)
    assert not window.flags() & Qt.FramelessWindowHint       # a title bar to move it by
