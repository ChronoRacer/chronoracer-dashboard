import QtQuick 6.8
import console 1.0

// The main menu: six tiles in a row (←→ move, OK opens) and, above them,
// what the car is and whether its data and the GPS are there. A stopped-car
// screen, so the status may use green/red.
Item {
    id: root
    property var page: null
    readonly property var items: page ? page.items : []
    readonly property var status: page && page.status ? page.status : ({})

    // ── status line ──────────────────────────────────────────────────────
    Item {
        id: statusRow
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 18
        height: 40

        Text {
            anchors.left: parent.left
            anchors.verticalCenter: parent.verticalCenter
            text: root.status.car || ""
            font.family: Theme.fontTextMedium
            font.pixelSize: 20
            color: Theme.bone
        }

        Row {
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            spacing: 26
            Row {
                spacing: 8
                Rectangle {
                    width: 12; height: 12; radius: 6
                    anchors.verticalCenter: parent.verticalCenter
                    color: root.status.obd ? Theme.fresh : Theme.redline
                }
                Text {
                    text: root.status.obd ? "dane z auta" : "brak danych z auta"
                    font.family: Theme.fontText
                    font.pixelSize: 17
                    color: Theme.slateHi
                }
            }
            Row {
                spacing: 8
                Rectangle {
                    width: 12; height: 12; radius: 6
                    anchors.verticalCenter: parent.verticalCenter
                    color: root.status.gpsFix ? Theme.fresh : Theme.redline
                }
                Text {
                    text: (root.status.gpsFix ? "GPS fix" : "GPS bez fixa") + " · " + (root.status.gpsSats || 0) + " sat."
                    font.family: Theme.fontText
                    font.pixelSize: 17
                    color: Theme.slateHi
                }
            }
        }
    }

    Rectangle {
        id: alarm
        visible: (root.status.alarm || "") !== ""
        anchors.top: statusRow.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        height: visible ? 34 : 0
        radius: 4
        color: Theme.redline
        Text {
            anchors.centerIn: parent
            text: "Alarm: " + (root.status.alarm || "")
            font.family: Theme.fontTextMedium
            font.pixelSize: 18
            color: Theme.bone
        }
    }

    // ── tiles ────────────────────────────────────────────────────────────
    Row {
        id: tiles
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.margins: 18
        anchors.topMargin: 12
        height: parent.height - statusRow.height - alarm.height - 18 * 2 - 12
        spacing: 12
        readonly property real tileW: (width - spacing * (root.items.length - 1)) / Math.max(1, root.items.length)

        Repeater {
            model: root.items
            Rectangle {
                required property int index
                required property var modelData
                readonly property bool selected: root.page && index === root.page.index
                width: tiles.tileW
                height: tiles.height
                radius: 6
                color: selected ? Theme.amber : Theme.panel
                border.width: selected ? 0 : 1
                border.color: Theme.rule

                Text {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.margins: 16
                    text: (index + 1).toString()
                    font.family: Theme.fontDigits
                    font.pixelSize: 22
                    color: parent.selected ? Qt.rgba(10 / 255, 14 / 255, 20 / 255, 0.55) : Theme.slate
                }
                Column {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    anchors.margins: 16
                    spacing: 6
                    Text {
                        width: parent.width
                        text: modelData.label
                        font.family: Theme.fontTextMedium
                        font.pixelSize: 27
                        color: parent.parent.selected ? Theme.asphalt : Theme.bone
                        elide: Text.ElideRight
                    }
                    Text {
                        width: parent.width
                        text: modelData.detail
                        wrapMode: Text.WordWrap
                        maximumLineCount: 2
                        lineHeight: 0.85
                        elide: Text.ElideRight
                        font.family: Theme.fontText
                        font.pixelSize: 15
                        color: parent.parent.selected ? Qt.rgba(10 / 255, 14 / 255, 20 / 255, 0.72) : Theme.slateHi
                    }
                }
            }
        }
    }
}
