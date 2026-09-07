import QtQuick 6.8
import console 1.0

// Dev-only visual harness for Band + NameBar: the four real cases from the
// mockup's "Cztery realne przypadki" (docs/design/console-mockup.html,
// .gcases). Not used by the running dashboard — rendered offscreen via
// tools/render_console.py for design comparison (see task-1-report.md).
Item {
    id: gallery
    width: Theme.moduleW
    height: Theme.slotH

    Rectangle { anchors.fill: parent; color: Theme.panel }

    Column {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 18

        // Ciecz — spokój: mid-scale value, both gates far to the right, no drift.
        Column {
            width: parent.width
            spacing: 4
            readonly property var thr: (SensorFeed.tick, SensorFeed.threshold("obd_coolant_temp"))
            NameBar { width: parent.width; name: "Ciecz — spokój"; rightText: SensorFeed.fmt(92, "°C") + " °C" }
            Band { width: parent.width; value: 92; thr: parent.thr }
        }

        // Ciecz — rośnie: warn state, drift rose from 92 to 104 in the last window.
        Column {
            width: parent.width
            spacing: 4
            readonly property var thr: (SensorFeed.tick, SensorFeed.threshold("obd_coolant_temp"))
            NameBar { width: parent.width; name: "Ciecz — rośnie"; rightText: SensorFeed.fmt(104, "°C") + " °C" }
            Band { width: parent.width; value: 104; thr: parent.thr; drift: ({ from: 92, to: 104 }) }
        }

        // Opona tył P — spada: lower-bound gates (warning/alarm) plus upper-bound
        // gates (warningHi/alarmHi), a target triangle, and a drift that fell.
        Column {
            width: parent.width
            spacing: 4
            readonly property var thr: (SensorFeed.tick, SensorFeed.threshold("tire_pressure_rr"))
            NameBar { width: parent.width; name: "Opona tył P — spada"; rightText: SensorFeed.fmt(1.71, "bar") + " bar" }
            Band { width: parent.width; value: 1.71; thr: parent.thr; target: 2.1; drift: ({ from: 2.06, to: 1.71 }) }
        }

        // Paliwo: the gate marks "laps needed to the flag" — the fill doesn't reach it.
        Column {
            width: parent.width
            spacing: 4
            readonly property var thr: (SensorFeed.tick, SensorFeed.threshold("fuel_level"))
            NameBar { width: parent.width; name: "Paliwo"; rightText: "28 / 31 okr." }
            Band { width: parent.width; value: 28; thr: parent.thr; drift: ({ from: 37, to: 28 }) }
        }
    }
}
