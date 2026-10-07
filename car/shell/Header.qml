import QtQuick 6.8
import console 1.0

// Page header: where the driver is ("Menu › Tory › Nowy tor") and the time.
Item {
    id: root
    height: 44
    property var crumbs: []

    Row {
        anchors.left: parent.left
        anchors.leftMargin: 22
        anchors.verticalCenter: parent.verticalCenter
        spacing: 10
        Repeater {
            model: root.crumbs
            Row {
                required property int index
                required property string modelData
                spacing: 10
                Text {
                    visible: index > 0
                    text: "›"
                    font.family: Theme.fontText
                    font.pixelSize: 18
                    color: Theme.slate
                }
                Text {
                    text: modelData
                    font.family: index === root.crumbs.length - 1 ? Theme.fontTextMedium : Theme.fontText
                    font.pixelSize: 18
                    color: index === root.crumbs.length - 1 ? Theme.bone : Theme.slate
                }
            }
        }
    }

    Text {
        id: clock
        anchors.right: parent.right
        anchors.rightMargin: 22
        anchors.verticalCenter: parent.verticalCenter
        font.family: Theme.fontDigits
        font.pixelSize: 19
        color: Theme.slateHi
        function refresh() { text = Qt.formatTime(new Date(), "HH:mm") }
        Component.onCompleted: refresh()
        Timer { interval: 10000; running: root.visible; repeat: true; onTriggered: clock.refresh() }
    }

    Rectangle {
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: 1
        color: Theme.rule
    }
}
