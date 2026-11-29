"""Sensor alarms: which are active, which the driver has acknowledged, the
driver's OK, and bringing the acknowledged ones back.

Exposed to QML as the `alerts` context property. Fed by SensorAlarms (read
every 42 ms by tick()). It knows nothing of the dash itself: the dash reaches
it through consume_button, recall_warning, ...
"""
from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

import logging

log = logging.getLogger(__name__)


class AlertsViewModel(QObject):
    warningStatusChanged = Signal()

    def __init__(self, sensor_alarms):
        super().__init__()
        self._sensor_alarms = sensor_alarms

        # Every active alarm, oldest first: {name, sensor_key, value, acknowledged}.
        self._activeWarnings = []

        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(42)

    @Slot()
    def tick(self):
        try:
            self.check_warnings()
        except Exception as e:
            log.error("Error updating alerts: %s", e)

    # ---------- WHAT QML READS ----------
    @Property("QVariantList", notify=warningStatusChanged)
    def activeWarnings(self):
        return self._activeWarnings

    @Property("QVariantList", notify=warningStatusChanged)
    def pendingWarnings(self):
        """The alarms the driver has not acknowledged: the bar shows these."""
        return [w for w in self._activeWarnings if not w["acknowledged"]]

    @Property("QVariantList", notify=warningStatusChanged)
    def acknowledgedWarnings(self):
        """The alarms that last after the driver's OK: the badges show these."""
        return [w for w in self._activeWarnings if w["acknowledged"]]

    @Property(bool, notify=warningStatusChanged)
    def isWarningActive(self):
        """An alarm is waiting for the driver's OK."""
        return any(not w["acknowledged"] for w in self._activeWarnings)

    @Property(bool, notify=warningStatusChanged)
    def hasAlarms(self):
        return len(self._activeWarnings) > 0

    def check_warnings(self):
        # Every active alarm is a channel at or past its alarm threshold; the
        # warning threshold raises none (it only colours the gauges).
        active = [
            {"name": a["display_name"], "sensor_key": a["sensor_key"], "value": a["value"],
             "acknowledged": a["acknowledged"]}
            for a in self._sensor_alarms.active()
        ]
        if active != self._activeWarnings:          # QML rebuilds the bar and the badges on every change
            self._activeWarnings = active
            self.warningStatusChanged.emit()

    @Slot()
    def acknowledge_warning(self):
        # The OK covers what the screen had. An alarm raised since the last
        # tick has not been on the bar yet: it stays new.
        self._sensor_alarms.acknowledge([w["sensor_key"] for w in self._activeWarnings])
        self.check_warnings()

    # ---------- THE DASH'S SIDE (injected into DashViewModel) ----------
    def consume_button(self, button: str) -> bool:
        """Whether an alarm waiting for the OK takes this press: then it must
        NOT leak to the modules, so the dash asks before buttonPressed."""
        if self.isWarningActive and button in ("OK", "Cancel"):
            self.acknowledge_warning()
            return True
        return False

    def recall_warning_pending(self) -> bool:
        """An acknowledged alarm is still active — ↓ on the plain dash shows it again."""
        return any(w["acknowledged"] for w in self._activeWarnings)

    def recall_warning(self) -> None:
        self._sensor_alarms.recall_all()
        self.check_warnings()

    def ack_pending(self) -> bool:
        """An alarm is on screen waiting for OK/Cancel."""
        return bool(self.isWarningActive)
