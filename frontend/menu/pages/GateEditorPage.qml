import QtQuick 6.8
import common 1.0
import "../components"

// Placing the timing gates on a recorded trace: the trace with the gates
// already set, the amber marker being moved, where it is and the step.
Item {
    id: root
    property var page: null

    Rectangle {
        id: mapBox
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.margins: 14
        width: parent.width * 0.62
        radius: 6
        color: Theme.panel
        TrackMap {
            anchors.fill: parent
            anchors.margins: 6
            map: root.page ? root.page.map : null
        }
    }

    Column {
        anchors.top: parent.top
        anchors.left: mapBox.right
        anchors.right: parent.right
        anchors.margins: 14
        anchors.leftMargin: 26
        spacing: 14

        Text {
            width: parent.width
            text: root.page ? root.page.step : ""
            font.family: Theme.fontTextMedium
            font.pixelSize: 24
            color: Theme.amber
            elide: Text.ElideRight
        }

        Repeater {
            model: [
                {label: "położenie znacznika", value: root.page ? root.page.position : ""},
                {label: "krok", value: root.page ? root.page.stepSize : ""},
                {label: "ustawione bramki", value: root.page ? String(root.page.gates) : ""}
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
                    font.pixelSize: 28
                    color: Theme.bone
                }
            }
        }

        Text {
            width: parent.width
            text: root.page && root.page.error ? root.page.error : ""
            wrapMode: Text.WordWrap
            font.family: Theme.fontText
            font.pixelSize: 16
            color: Theme.redline
        }
    }
}
