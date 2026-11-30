"""Sensor alarms: which are active, which of them wait on the bar for the
driver's OK and which are badges, the OK itself, and bringing the badges back
to the bar.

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

        # Every active alarm, oldest first: {name, sensor_key, value, waiting}.
        # `waiting`: on the bar until the driver's OK; the others are badges.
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
        """The alarms waiting for the driver's OK: the bar shows these."""
        return [w for w in self._activeWarnings if w["waiting"]]

    @Property("QVariantList", notify=warningStatusChanged)
    def badgeWarnings(self):
        """The alarms the driver has acknowledged and the ones held off the
        bar (SensorAlarms): the badges show these."""
        return [w for w in self._activeWarnings if not w["waiting"]]

    @Property(bool, notify=warningStatusChanged)
    def isWarningActive(self):
        """An alarm is on the bar, waiting for the driver's OK."""
        return any(w["waiting"] for w in self._activeWarnings)

    @Property(bool, notify=warningStatusChanged)
    def hasAlarms(self):
        return len(self._activeWarnings) > 0

    def check_warnings(self):
        # Every active alarm is a channel at or past its alarm threshold; the
        # warning threshold raises none (it only colours the gauges).
        active = [
            {"name": a["display_name"], "sensor_key": a["sensor_key"], "value": a["value"],
             "waiting": not (a["acknowledged"] or a["held"])}
            for a in self._sensor_alarms.active()
        ]
        if active != self._activeWarnings:          # QML rebuilds the bar and the badges on every change
            self._activeWarnings = active
            self.warningStatusChanged.emit()

    @Slot()
    def acknowledge_warning(self):
        # The OK covers what the bar had. An alarm raised since the last tick
        # has not been on it yet, and a held one is not on it: they stay as they are.
        self._sensor_alarms.acknowledge([w["sensor_key"] for w in self._activeWarnings if w["waiting"]])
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
        """An alarm is a badge — ↓ on the plain dash puts it on the bar."""
        return any(not w["waiting"] for w in self._activeWarnings)

    def recall_warning(self) -> None:
        self._sensor_alarms.recall_all()
        self.check_warnings()

    def ack_pending(self) -> bool:
        """An alarm is on screen waiting for OK/Cancel."""
        return bool(self.isWarningActive)
