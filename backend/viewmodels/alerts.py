"""Sensor alarms: which are active, the driver's OK, and bringing an
acknowledged one back.

Exposed to QML as the `alerts` context property. Fed by OverlayManager (sensor
alarms, read every 42 ms by tick()). It knows nothing of the dash itself: the
dash reaches it through consume_button, recall_warning, ...
"""
from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer

import logging

log = logging.getLogger(__name__)


class AlertsViewModel(QObject):
    warningStatusChanged = Signal()

    def __init__(self, bus, state_store, overlay_manager, registry):
        super().__init__()
        self._bus = bus
        self._state_store = state_store
        self._overlay_manager = overlay_manager
        # The channels this car has, their scales and limits.
        self._registry = registry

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
        overlays = self._overlay_manager.get_active_overlays()
        # Only CRITICAL_ALARM (sensor >= alarm threshold) triggers the alarm display.
        # WARNING (sensor >= warning threshold only) is intentionally excluded.
        self._activeWarnings = [
            {
                "name":       o["display_name"],
                "sensor_key": o.get("sensor_key", ""),
                "value":      o["value"],
                "alarm":      o["threshold"],
                "over":       round(o["value"] - o["threshold"], 2),
                "offline":    False,
            }
            for o in overlays
            if o["type"] == "CRITICAL_ALARM" and o["value"] is not None
        ]
        if not self._activeWarnings:
            self._warningAcknowledged = False
            self._acknowledged_sensor_keys.clear()
        elif self._warningAcknowledged:
            # If any sensor key is active that wasn't part of the ACK set,
            # drop suppression so the bar slides back in for the new alarm.
            current_keys = {w["sensor_key"] for w in self._activeWarnings if w["sensor_key"]}
            if current_keys - self._acknowledged_sensor_keys:
                self._warningAcknowledged = False
                self._acknowledged_sensor_keys.clear()
        self.warningStatusChanged.emit()

    @Slot()
    def acknowledge_warning(self):
        # Record exactly which sensor keys we're suppressing so new ones still alert
        self._acknowledged_sensor_keys = {
            o.get("sensor_key", "") for o in self._overlay_manager.get_active_overlays()
            if o.get("sensor_key")
        }
        self._warningAcknowledged = True
        self._overlay_manager.acknowledge_all_sensor_overlays()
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
