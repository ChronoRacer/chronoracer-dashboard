import QtQuick 6.8
import console 1.0

// A few numbers edited with the arrows (alarm thresholds): ↑↓ pick a field,
// ←→ change it; "brak" means no threshold.
Item {
    id: root
    property var page: null
    readonly property var fields: page ? page.fields : []

    Column {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.leftMargin: 160
        anchors.rightMargin: 160
        spacing: 12

        Repeater {
            model: root.fields
            Rectangle {
                required property int index
                required property var modelData
                readonly property bool selected: root.page && index === root.page.index
                width: parent.width
                height: 74
                radius: 6
                color: selected ? Theme.amber : Theme.panel

                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 24
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.label
                    font.family: Theme.fontTextMedium
                    font.pixelSize: 22
                    color: parent.selected ? Theme.asphalt : Theme.bone
                }
                Row {
                    anchors.right: parent.right
                    anchors.rightMargin: 24
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 14
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "◀"
                        visible: parent.parent.selected
                        font.pixelSize: 18
                        color: Theme.asphalt
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.value
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 40
                        color: parent.parent.selected ? Theme.asphalt : Theme.bone
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.value === "brak" ? "" : modelData.unit
                        font.family: Theme.fontText
                        font.pixelSize: 20
                        color: parent.parent.selected ? Theme.asphalt : Theme.slateHi
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: "▶"
                        visible: parent.parent.selected
                        font.pixelSize: 18
                        color: Theme.asphalt
                    }
                }
            }
        }

        Text {
            height: 26
            text: root.page && root.page.error ? root.page.error : ""
            font.family: Theme.fontText
            font.pixelSize: 18
            color: Theme.redline
        }
    }
}
