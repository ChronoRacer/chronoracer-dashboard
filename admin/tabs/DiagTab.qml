import QtQuick 6.8

Item {
    id: root
    anchors.fill: parent

    property var win: null

    // ── Design tokens ────────────────────────────────────────────────────────
    readonly property color _bg:      "#13161d"
    readonly property color _card:    "#1a1e2b"
    readonly property color _border:  "#232b3d"
    readonly property color _cyan:    "#29ABE2"
    readonly property color _textPri: "#e8edf2"
    readonly property color _textSec: "#7a8a9a"
    readonly property color _textDim: "#3a4a5a"
    readonly property color _textHdr: "#c8d8e8"
    readonly property color _green:   "#2ECC71"

    // Per-source accent colour
    function srcColor(src) {
        switch (src) {
            case "obd":   return "#29ABE2"
            case "front": return "#2ECC71"
            case "rear":  return "#F39C12"
            case "main":  return "#9B59B6"
            case "tpms":  return "#E74C3C"
            case "analog":return "#7a8a9a"
            default:      return "#7a8a9a"
        }
    }

    // Catalog grouped by source (fetched once); live values polled.
    property var groups: []
    property var vals: ({})

    Component.onCompleted: groups = dashboard.sensorCatalogBySource()

    Timer {
        interval: 250; running: true; repeat: true
        onTriggered: root.vals = dashboard.sensorValuesByKey()
    }

    function fmt(key, unit) {
        var v = root.vals[key]
        if (v === undefined || v === null) return "—"
        if (unit === "")   return (Math.abs(v) < 0.5 ? "OFF" : "ON")   // switches
        if (unit === "bar")return v.toFixed(2) + " " + unit
        return v.toFixed(1) + (unit ? " " + unit : "")
    }

    Rectangle { anchors.fill: parent; color: root._bg }

    // ── Source-grouped sensor grid ───────────────────────────────────────────
    Flickable {
        id: flick
        anchors {
            top: parent.top; topMargin: 12
            left: parent.left; leftMargin: 12
            right: parent.right; rightMargin: 12
            bottom: subsystemsBar.top; bottomMargin: 10
        }
        contentHeight: grid.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds

        Grid {
            id: grid
            width: flick.width
            columns: 3
            columnSpacing: 12
            rowSpacing: 12
            property real cellW: Math.floor((width - (columns - 1) * columnSpacing) / columns)

            Repeater {
                model: root.groups
                delegate: Rectangle {
                    id: srcCard
                    required property var modelData
                    width: grid.cellW
                    height: 44 + modelData.sensors.length * 26 + 16
                    color: root._card; radius: 14
                    border.color: root._border; border.width: 1

                    property color accent: root.srcColor(modelData.source)

                    Column {
                        anchors { top: parent.top; left: parent.left; right: parent.right
                                  topMargin: 12; leftMargin: 14; rightMargin: 14 }
                        spacing: 8

                        // Header: accent dot + label + count
                        Row {
                            width: parent.width
                            spacing: 8
                            Rectangle { width: 9; height: 9; radius: 4.5; color: srcCard.accent; anchors.verticalCenter: parent.verticalCenter }
                            Text {
                                text: modelData.label.toUpperCase()
                                color: root._textHdr; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            Item { width: parent.width - 200; height: 1 }
                            Text {
                                text: modelData.sensors.length
                                color: root._textDim; font.pixelSize: 11; font.bold: true
                                anchors.verticalCenter: parent.verticalCenter
                            }
                        }

                        Rectangle { width: parent.width; height: 1; color: root._border }

                        // Sensor rows
                        Repeater {
                            model: modelData.sensors
                            delegate: Item {
                                required property var modelData
                                width: parent.width
                                height: 24

                                // status dot (live=green, planned=dim)
                                Rectangle {
                                    id: stat
                                    width: 6; height: 6; radius: 3
                                    color: modelData.status === "live" ? root._green : root._textDim
                                    anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                                }
                                Text {
                                    anchors.left: stat.right; anchors.leftMargin: 8
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: modelData.label
                                    color: modelData.status === "live" ? root._textSec : root._textDim
                                    font.pixelSize: 12
                                    width: parent.width * 0.58; elide: Text.ElideRight
                                }
                                Text {
                                    anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                    text: root.fmt(modelData.key, modelData.unit)
                                    color: root.vals[modelData.key] !== undefined ? root._textPri : root._textDim
                                    font.pixelSize: 12; font.bold: root.vals[modelData.key] !== undefined
                                    font.family: "monospace"
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // ── Subsystems status bar ─────────────────────────────────────────────────
    Rectangle {
        id: subsystemsBar
        anchors { bottom: parent.bottom; bottomMargin: 10; left: parent.left; leftMargin: 12; right: parent.right; rightMargin: 12 }
        height: 44
        color: root._card; radius: 10
        border.color: root._border; border.width: 1

        Row {
            anchors.centerIn: parent
            spacing: 40
            Repeater {
                model: ["CAN", "OBD", "TPMS", "GPS", "Modem", "MQTT"]
                delegate: Row {
                    required property string modelData
                    spacing: 7
                    anchors.verticalCenter: parent.verticalCenter
                    Rectangle { width: 8; height: 8; radius: 4; color: root._green; anchors.verticalCenter: parent.verticalCenter }
                    Text {
                        text: modelData; color: root._textSec
                        font.pixelSize: 11; font.bold: true; font.letterSpacing: 1.5
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }

    // Refresh catalog if sensor profiles change
    Connections {
        target: dashboard
        function onSensorListChanged() { root.groups = dashboard.sensorCatalogBySource() }
    }
}
