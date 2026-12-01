import QtQuick 6.8
import common 1.0
import "../components"

// Recording a track by driving it: the trace growing on the map, GPS state,
// distance and time. OK starts and stops; ESC abandons.
Item {
    id: root
    property var page: null
    readonly property bool recording: page && page.state === "recording"

    Rectangle {
        id: mapBox
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.margins: 14
        width: parent.width * 0.56
        radius: 6
        color: Theme.panel
        TrackMap {
            anchors.fill: parent
            anchors.margins: 6
            map: root.page ? root.page.map : null
        }
        Text {
            anchors.centerIn: parent
            visible: !root.recording
            text: "Ślad pojawi się tu w trakcie jazdy"
            font.family: Theme.fontText
            font.pixelSize: 17
            color: Theme.slate
        }
    }

    Column {
        anchors.top: parent.top
        anchors.left: mapBox.right
        anchors.right: parent.right
        anchors.margins: 14
        anchors.leftMargin: 26
        spacing: 12

        Row {
            spacing: 12
            Rectangle {
                width: 16; height: 16; radius: 8
                anchors.verticalCenter: parent.verticalCenter
                color: root.recording ? Theme.redline : Theme.slate
                SequentialAnimation on opacity {
                    running: root.recording
                    loops: Animation.Infinite
                    NumberAnimation { to: 0.25; duration: 600 }
                    NumberAnimation { to: 1.0; duration: 600 }
                }
            }
            Text {
                text: root.recording ? "Nagrywanie — przejedź całe okrążenie" : "Gotowe do nagrywania"
                font.family: Theme.fontTextMedium
                font.pixelSize: 22
                color: Theme.bone
            }
        }

        Row {
            spacing: 10
            Rectangle {
                width: 12; height: 12; radius: 6
                anchors.verticalCenter: parent.verticalCenter
                color: root.page && root.page.gpsFix ? Theme.fresh : Theme.redline
            }
            Text {
                text: root.page ? ((root.page.gpsFix ? "GPS fix · " : "Czekam na GPS fix · ") + root.page.gpsSats + " sat.") : ""
                font.family: Theme.fontText
                font.pixelSize: 17
                color: Theme.slateHi
            }
        }

        Grid {
            columns: 2
            columnSpacing: 30
            rowSpacing: 2
            Repeater {
                model: [
                    {label: "dystans", value: root.page ? root.page.distance : ""},
                    {label: "czas", value: root.page ? root.page.elapsed : ""},
                    {label: "punkty", value: root.page ? String(root.page.points) : ""}
                ]
                Column {
                    required property var modelData
                    Text {
                        text: modelData.label
                        font.family: Theme.fontText
                        font.pixelSize: 14
                        color: Theme.slate
                    }
                    Text {
                        text: modelData.value
                        font.family: Theme.fontDigits
                        font.pixelSize: 34
                        color: Theme.bone
                    }
                }
            }
        }
    }
}
