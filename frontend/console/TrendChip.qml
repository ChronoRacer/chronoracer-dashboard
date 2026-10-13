import QtQuick 6.8
import console 1.0

// Rate-of-change pill shared by all three Jeden styles (mockup fragments
// 7C/7D/7E all show the identical pill under/below the value) — see
// task-5-brief.md Interfaces: 108×26 pastylka, 1.5px outline in the state
// colour at opacity .55, 15px text in the (full-opacity) state colour.
Item {
    id: root
    property string state: "calm"   // calm | warn | alarm
    property string text: ""
    readonly property color stateColor: state === "alarm" ? Theme.redline : state === "warn" ? Theme.amber : Theme.bone

    implicitWidth: 108
    implicitHeight: 26

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: "transparent"
        border.width: 1.5
        border.color: Qt.rgba(root.stateColor.r, root.stateColor.g, root.stateColor.b, 0.55)
    }
    Text {
        anchors.centerIn: parent
        text: root.text
        font.family: Theme.fontDigitsBold
        font.pixelSize: 15
        color: root.stateColor
    }
}
