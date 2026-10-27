"""
MenuBridge — the menu's only Qt piece: exposes the Navigator to QML as the
`menu` context property.

  menu.state         the navigator's snapshot (base page, dialog, toast…)
  menu.input("OK")   an action from QML (development, tests)

Actions from the car's inputs arrive through input_action() on the GUI
thread (main() queues them there). A 4 Hz timer ticks the screen on top, so
live pages (track recording) refresh without the screen owning a timer.
`mirror(name, state)` hands every new state to the pit-wall mirror
(DashViewModel.report_ui) — the pit wall only ever sees what the car reports.
"""
from typing import Callable, Optional

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from backend.menu.navigator import Navigator
import logging

log = logging.getLogger(__name__)


class MenuBridge(QObject):
    stateChanged = Signal()

    def __init__(self, navigator: Navigator, tick_hz: float = 4.0,
                 mirror: Optional[Callable[[str, dict], None]] = None, parent=None):
        super().__init__(parent)
        self._nav = navigator
        self._mirror = mirror
        self._state = navigator.snapshot()
        navigator.add_listener(self._on_change)
        self._timer = QTimer(self)
        self._timer.setInterval(max(1, int(1000 / tick_hz)))
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._publish_mirror()

    @Property("QVariantMap", notify=stateChanged)
    def state(self) -> dict:
        return self._state

    @Slot(str)
    def input(self, action: str) -> None:
        self._nav.handle(str(action))

    def input_action(self, action: str) -> None:
        """An action from the car's inputs or the pit wall (GUI thread)."""
        self._nav.handle(action)

    def stop(self) -> None:
        self._timer.stop()

    def _tick(self) -> None:
        self._nav.tick()

    def _on_change(self, snapshot: dict) -> None:
        self._state = snapshot
        self.stateChanged.emit()
        self._publish_mirror()

    def _publish_mirror(self) -> None:
        if self._mirror is None:
            return
        try:
            self._mirror("menu", self._state)
        except Exception as e:
            log.warning(f"[menu] mirror failed: {e}")
