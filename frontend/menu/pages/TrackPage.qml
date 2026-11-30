import QtQuick 6.8
import common 1.0
import "../components"

// One track: its map with the timing gates, what is known about it, and
// what can be done with it (rename, place the lines again, delete).
Item {
    id: root
    property var page: null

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
    }

    Column {
        id: info
        anchors.top: parent.top
        anchors.left: mapBox.right
        anchors.right: parent.right
        anchors.margins: 14
        anchors.leftMargin: 26
        spacing: 4
        Repeater {
            model: root.page ? root.page.info : []
            Item {
                required property var modelData
                width: info.width
                height: 26
                Text {
                    anchors.left: parent.left
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.label
                    font.family: Theme.fontText
                    font.pixelSize: 16
                    color: Theme.slate
                }
                Text {
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.value
                    font.family: Theme.fontText
                    font.pixelSize: 17
                    color: Theme.bone
                }
            }
        }
    }

    Column {
        anchors.left: info.left
        anchors.right: info.right
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 14
        spacing: 6
        Repeater {
            model: root.page ? root.page.actions : []
            Rectangle {
                required property int index
                required property var modelData
                readonly property bool selected: root.page && index === root.page.index
                width: parent.width
                height: 44
                radius: 4
                color: selected ? Theme.amber : Theme.panel
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.label
                    font.family: Theme.fontTextMedium
                    font.pixelSize: 19
                    color: parent.selected ? Theme.asphalt : modelData.enabled ? Theme.bone : Theme.slate
                }
            }
        }
    }
}
