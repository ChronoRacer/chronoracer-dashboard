import QtQuick 6.8
import console 1.0

// The key-hint line under every page — the screen is not a touch screen, so
// this is how the driver learns what each key does here.
Item {
    id: root
    height: 26
    property string text: ""

    Rectangle {
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 1
        color: Theme.rule
    }
    Text {
        anchors.centerIn: parent
        text: root.text
        font.family: Theme.fontText
        font.pixelSize: 13
        color: Theme.slateHi
    }
}
