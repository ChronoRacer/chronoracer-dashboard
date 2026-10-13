import QtQuick 6.8
import console 1.0

// Information the driver has to acknowledge ("Za krótki przejazd…").
Item {
    id: root
    property var page: null
    readonly property bool error: page && page.level === "error"

    Rectangle {
        anchors.fill: parent
        color: Theme.asphalt
        opacity: 0.78
    }

    Rectangle {
        anchors.centerIn: parent
        width: 620
        height: 230
        radius: 8
        color: Theme.panel2
        border.width: root.error ? 2 : 1
        border.color: root.error ? Theme.redline : Theme.ruleHi

        Column {
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: 26
            spacing: 10
            Text {
                text: root.page ? root.page.title : ""
                font.family: Theme.fontTextMedium
                font.pixelSize: 27
                color: root.error ? Theme.redline : Theme.bone
            }
            Text {
                width: parent.width
                text: root.page ? root.page.message : ""
                wrapMode: Text.WordWrap
                font.family: Theme.fontText
                font.pixelSize: 18
                color: Theme.slateHi
            }
        }

        Rectangle {
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: 24
            width: 170
            height: 52
            radius: 6
            color: Theme.amber
            Text {
                anchors.centerIn: parent
                text: "OK"
                font.family: Theme.fontTextMedium
                font.pixelSize: 21
                color: Theme.asphalt
            }
        }
    }
}
