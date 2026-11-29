"""Sensor alarms: which are active, the driver's OK, and bringing an
acknowledged one back.

Exposed to QML as the `alerts` context property. Fed by SensorAlarms (sensor
alarms, read every 42 ms by tick()). It knows nothing of the dash itself: the
dash reaches it through consume_button, recall_warning, ...
"""
from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

import logging

log = logging.getLogger(__name__)


class AlertsViewModel(QObject):
    warningStatusChanged = Signal()

    def __init__(self, sensor_alarms):
        super().__init__()
        self._sensor_alarms = sensor_alarms

        self._activeWarnings = []
        self._warningAcknowledged = False
        self._acknowledged_sensor_keys: set = set()  # keys suppressed by last ACK

        # Alarm polling (split out of the old Dashboard.update_data tick).
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(42)

        self.warningTimer = QTimer()
        self.warningTimer.timeout.connect(self.cycle_warnings)
        self.warningTimer.start(2000)

    @Slot()
    def tick(self):
        try:
            self.check_warnings()
        except Exception as e:
            log.error("Error updating alerts: %s", e)

    # ---------- WARNING SYSTEM ----------
    @Property("QVariantList", notify=warningStatusChanged)
    def activeWarnings(self):
        return self._activeWarnings

    @Property(bool, notify=warningStatusChanged)
    def isWarningActive(self):
        return len(self._activeWarnings) > 0 and not self._warningAcknowledged

    @Property(bool, notify=warningStatusChanged)
    def hasAcknowledgedAlarms(self):
        """True when alarms are active but suppressed by ACK — badge strip shows."""
        return len(self._activeWarnings) > 0 and self._warningAcknowledged

    @Property(bool, notify=warningStatusChanged)
    def hasAlarms(self):
        return len(self._activeWarnings) > 0

    def check_warnings(self):
        # Every active alarm is a channel at or past its alarm threshold; the
        # warning threshold raises none (it only colours the gauges).
        self._activeWarnings = [
            {"name": a["display_name"], "sensor_key": a["sensor_key"], "value": a["value"]}
            for a in self._sensor_alarms.active()
        ]
        if not self._activeWarnings:
            self._warningAcknowledged = False
            self._acknowledged_sensor_keys.clear()
        elif self._warningAcknowledged:
            # If any sensor key is active that wasn't part of the ACK set,
            # drop suppression so the bar slides back in for the new alarm.
            current_keys = {w["sensor_key"] for w in self._activeWarnings}
            if current_keys - self._acknowledged_sensor_keys:
                self._warningAcknowledged = False
                self._acknowledged_sensor_keys.clear()
        self.warningStatusChanged.emit()

    @Slot()
    def acknowledge_warning(self):
        # Record exactly which sensor keys we're suppressing so new ones still alert
        self._acknowledged_sensor_keys = {
            a["sensor_key"] for a in self._sensor_alarms.active()
        }
        self._warningAcknowledged = True
        self._sensor_alarms.acknowledge_all()
        self.warningStatusChanged.emit()

    def cycle_warnings(self):
        if self.isWarningActive:
            self.warningStatusChanged.emit()

    # ---------- THE DASH'S SIDE (injected into DashViewModel) ----------
    def consume_button(self, button: str) -> bool:
        """Whether an active alarm takes this press: then it must NOT leak to
        the modules, so the dash asks before buttonPressed."""
        if self.isWarningActive and button in ("OK", "Cancel"):
            self.acknowledge_warning()
            return True
        return False

    def recall_warning_pending(self) -> bool:
        """An acknowledged alarm is still active — ↓ on the plain dash shows it again."""
        return self._warningAcknowledged and bool(self._activeWarnings)

    def recall_warning(self) -> None:
        self._warningAcknowledged = False
        self.warningStatusChanged.emit()

    def ack_pending(self) -> bool:
        """An alarm is on screen waiting for OK/Cancel."""
        return bool(self.isWarningActive)
