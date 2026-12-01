"""
MenuViewModel — the menu's only Qt piece: exposes the Navigator to QML as the
`menu` context property.

  menu.state         the navigator's snapshot (base page, dialog, toast…)
  menu.input("OK")   an action from QML (development, tests)

Actions from the car's inputs arrive through input_action() on the GUI
thread (bootstrap.run() queues them there). A 4 Hz timer ticks the screen on top, so
live pages (track recording) refresh without the screen owning a timer.
"""

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from backend.menu.navigator import Navigator
import logging

log = logging.getLogger(__name__)


class MenuViewModel(QObject):
    stateChanged = Signal()

    def __init__(self, navigator: Navigator, tick_hz: float = 4.0, parent=None):
        super().__init__(parent)
        self._nav = navigator
        self._state = navigator.snapshot()
        navigator.add_listener(self._on_change)
        self._timer = QTimer(self)
        self._timer.setInterval(max(1, int(1000 / tick_hz)))
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    @Property("QVariantMap", notify=stateChanged)
    def state(self) -> dict:
        return self._state

    @Slot(str)
    def input(self, action: str) -> None:
        self._nav.handle(str(action))

    def input_action(self, action: str) -> None:
        """An action from the car's inputs (GUI thread)."""
        self._nav.handle(action)

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        self._nav.tick()

    def _on_change(self, snapshot: dict) -> None:
        self._state = snapshot
        self.stateChanged.emit()
