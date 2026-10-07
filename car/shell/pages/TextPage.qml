import QtQuick 6.8
import console 1.0

// One text field. Letters come from a keyboard; with the numpad alone ↑↓
// change the grey candidate character after the cursor and → adds it.
Item {
    id: root
    property var page: null
    readonly property string text: page ? page.text : ""

    Column {
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        anchors.leftMargin: 90
        anchors.rightMargin: 90
        spacing: 14

        Text {
            text: root.page ? root.page.prompt : ""
            font.family: Theme.fontText
            font.pixelSize: 20
            color: Theme.slateHi
        }

        Rectangle {
            width: parent.width
            height: 76
            radius: 6
            color: Theme.panel
            border.width: 2
            border.color: root.page && root.page.error ? Theme.redline : Theme.ruleHi

            Row {
                anchors.left: parent.left
                anchors.leftMargin: 22
                anchors.verticalCenter: parent.verticalCenter
                spacing: 2
                Text {
                    id: typed
                    text: root.text
                    font.family: Theme.fontText
                    font.pixelSize: 36
                    color: Theme.bone
                }
                Rectangle {
                    id: caret
                    width: 3
                    height: 40
                    anchors.verticalCenter: parent.verticalCenter
                    color: Theme.amber
                    SequentialAnimation on opacity {
                        loops: Animation.Infinite
                        running: root.visible
                        NumberAnimation { to: 0.15; duration: 500 }
                        NumberAnimation { to: 1.0; duration: 500 }
                    }
                }
                Text {
                    text: root.page ? root.page.picker : ""
                    font.family: Theme.fontText
                    font.pixelSize: 36
                    color: Theme.slate
                    opacity: 0.7
                }
            }

            Text {
                anchors.right: parent.right
                anchors.rightMargin: 18
                anchors.verticalCenter: parent.verticalCenter
                text: root.text.length + " / " + (root.page ? root.page.maxLength : 0)
                font.family: Theme.fontDigits
                font.pixelSize: 18
                color: Theme.slate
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
