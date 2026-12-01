"""GPS position and fix for the driver dash.

Exposed to QML as the `gps` context property: the map module shows where the
car is and whether the receiver has a fix. Fed by sensor/gps_lat,
sensor/gps_longitude and event/gps_fix; bus callbacks run on producer threads
and are marshalled to the GUI thread before any signal is emitted.
"""
from PySide6.QtCore import QObject, Property, Signal, Slot, QMetaObject, Qt

from backend.data_bus.telemetry_bus import TelemetryBus


class GpsViewModel(QObject):
    currentLatChanged = Signal()
    currentLonChanged = Signal()
    gpsFixChanged = Signal()

    def __init__(self, bus: TelemetryBus):
        super().__init__()
        self._currentLat = 0.0
        self._currentLon = 0.0
        self._gpsFix = False
        bus.subscribe("sensor/gps_lat", self._on_lat)
        bus.subscribe("sensor/gps_longitude", self._on_lon)
        bus.subscribe("event/gps_fix", self._on_gps_fix_event)

    @Property(float, notify=currentLatChanged)
    def currentLat(self):
        return self._currentLat

    @Property(float, notify=currentLonChanged)
    def currentLon(self):
        return self._currentLon

    @Property(bool, notify=gpsFixChanged)
    def gpsFix(self):
        return self._gpsFix

    def _on_lat(self, topic: str, data) -> None:
        try:
            val = float(data)
        except (TypeError, ValueError):
            return
        if val != self._currentLat:
            self._currentLat = val
            QMetaObject.invokeMethod(self, "_emit_lat_changed", Qt.QueuedConnection)

    def _on_lon(self, topic: str, data) -> None:
        try:
            val = float(data)
        except (TypeError, ValueError):
            return
        if val != self._currentLon:
            self._currentLon = val
            QMetaObject.invokeMethod(self, "_emit_lon_changed", Qt.QueuedConnection)

    def _on_gps_fix_event(self, topic: str, data) -> None:
        if not isinstance(data, dict):
            return
        fix = bool(data.get("fix", False))
        if fix != self._gpsFix:
            self._gpsFix = fix
            QMetaObject.invokeMethod(self, "_emit_gps_fix_changed", Qt.QueuedConnection)

    @Slot()
    def _emit_lat_changed(self):
        self.currentLatChanged.emit()

    @Slot()
    def _emit_lon_changed(self):
        self.currentLonChanged.emit()

    @Slot()
    def _emit_gps_fix_changed(self):
        self.gpsFixChanged.emit()
