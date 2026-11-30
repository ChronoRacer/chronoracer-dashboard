"""Sensor alarms: which are active, which of them wait on the bar for the
driver's OK and which are badges, the OK itself, and bringing the badges back
to the bar.

Exposed to QML as the `alarms` context property. Fed by SensorAlarms (read
every 42 ms by tick()). It knows nothing of the dash itself: the dash reaches
it through consume_button, recall_alarms, ...
"""
from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

import logging

log = logging.getLogger(__name__)


class AlarmsViewModel(QObject):
    alarmsChanged = Signal()

    def __init__(self, sensor_alarms):
        super().__init__()
        self._sensor_alarms = sensor_alarms

        # Every active alarm, oldest first: {name, sensor_key, value, waiting}.
        # `waiting`: on the bar until the driver's OK; the others are badges.
        self._activeAlarms = []

        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(42)

    @Slot()
    def tick(self):
        try:
            self.refresh()
        except Exception as e:
            log.error("Error updating alarms: %s", e)

    # ---------- WHAT QML READS ----------
    @Property("QVariantList", notify=alarmsChanged)
    def activeAlarms(self):
        return self._activeAlarms

    @Property("QVariantList", notify=alarmsChanged)
    def waitingAlarms(self):
        """The alarms waiting for the driver's OK: the bar shows these."""
        return [w for w in self._activeAlarms if w["waiting"]]

    @Property("QVariantList", notify=alarmsChanged)
    def badgeAlarms(self):
        """The alarms the driver has acknowledged and the ones held off the
        bar (SensorAlarms): the badges show these."""
        return [w for w in self._activeAlarms if not w["waiting"]]

    @Property(bool, notify=alarmsChanged)
    def hasWaitingAlarms(self):
        """An alarm is on the bar, waiting for the driver's OK."""
        return any(w["waiting"] for w in self._activeAlarms)

    @Property(bool, notify=alarmsChanged)
    def hasAlarms(self):
        return len(self._activeAlarms) > 0

    def refresh(self):
        # Every active alarm is a channel at or past its alarm threshold; the
        # warning threshold raises none (it only colours the gauges).
        active = [
            {"name": a["display_name"], "sensor_key": a["sensor_key"], "value": a["value"],
             "waiting": not (a["acknowledged"] or a["held"])}
            for a in self._sensor_alarms.active()
        ]
        if active != self._activeAlarms:          # QML rebuilds the bar and the badges on every change
            self._activeAlarms = active
            self.alarmsChanged.emit()

    @Slot()
    def acknowledge(self):
        # The OK covers what the bar had. An alarm raised since the last tick
        # has not been on it yet, and a held one is not on it: they stay as they are.
        self._sensor_alarms.acknowledge([w["sensor_key"] for w in self._activeAlarms if w["waiting"]])
        self.refresh()

    # ---------- THE DASH'S SIDE (injected into DashViewModel) ----------
    def consume_button(self, button: str) -> bool:
        """Whether an alarm waiting for the OK takes this press: then it must
        NOT leak to the modules, so the dash asks before buttonPressed."""
        if self.hasWaitingAlarms and button in ("OK", "Cancel"):
            self.acknowledge()
            return True
        return False

    def can_recall(self) -> bool:
        """An alarm is a badge — ↓ on the plain dash puts it on the bar."""
        return any(not w["waiting"] for w in self._activeAlarms)

    def recall(self) -> None:
        self._sensor_alarms.recall_all()
        self.refresh()

    def ack_pending(self) -> bool:
        """An alarm is on screen waiting for OK/Cancel."""
        return bool(self.hasWaitingAlarms)
