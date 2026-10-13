import QtQuick 6.8
import console 1.0

// The race strip above the gauges in Wyścig (`timing`,
// backend/app/timing_bridge.py): lap, the running lap clock, last and best
// lap, delta, and the sectors. Read while driving, so it stays calm — no
// colour except a short green on a new best lap (the console's colour rule).
Rectangle {
    id: root
    height: 52
    color: Theme.panel
    readonly property bool hasTiming: typeof timing !== "undefined" && timing !== null
    readonly property bool waiting: hasTiming && timing.armed && timing.lap === 0

    Rectangle {
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: 1
        color: Theme.ruleHi
    }

    Row {
        id: left
        anchors.left: parent.left
        anchors.leftMargin: 16
        anchors.verticalCenter: parent.verticalCenter
        spacing: 22

        Row {
            spacing: 6
            anchors.verticalCenter: parent.verticalCenter
            Text {
                anchors.baseline: lapNo.baseline
                text: "okr."
                font.family: Theme.fontText
                font.pixelSize: 15
                color: Theme.slate
            }
            Text {
                id: lapNo
                text: root.hasTiming && timing.lap > 0 ? timing.lap : "—"
                font.family: Theme.fontDigitsBold
                font.pixelSize: 30
                color: Theme.bone
            }
        }

        Text {
            visible: !root.waiting
            anchors.verticalCenter: parent.verticalCenter
            width: 150
            text: root.hasTiming ? timing.lapTimeText : "—"
            font.family: Theme.fontDigitsBold
            font.pixelSize: 40
            color: Theme.bone
        }

        Text {
            visible: root.waiting
            anchors.verticalCenter: parent.verticalCenter
            text: "Przejedź linię start/meta"
            font.family: Theme.fontText
            font.pixelSize: 20
            color: Theme.slateHi
        }

        Repeater {
            model: [
                {label: "ostatnie", value: root.hasTiming ? timing.lastLapText : "—", best: false},
                {label: "najlepsze", value: root.hasTiming ? timing.bestLapText : "—", best: true},
                {label: "delta", value: root.hasTiming ? timing.deltaText : "—", best: false}
            ]
            Column {
                required property var modelData
                visible: !root.waiting
                anchors.verticalCenter: parent.verticalCenter
                spacing: -4
                Text {
                    text: modelData.label
                    font.family: Theme.fontText
                    font.pixelSize: 12
                    color: Theme.slate
                }
                Text {
                    text: modelData.value
                    font.family: Theme.fontDigits
                    font.pixelSize: 25
                    color: modelData.best && root.hasTiming && timing.newBest ? Theme.fresh : Theme.bone
                }
            }
        }
    }

    Row {
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        spacing: 6
        Repeater {
            model: root.hasTiming ? timing.sectors : []
            Rectangle {
                required property var modelData
                width: 104
                height: 42
                radius: 4
                color: modelData.state === "done" ? Theme.panel2 : "transparent"
                border.width: modelData.state === "current" ? 2 : 1
                border.color: modelData.state === "current" ? Theme.bone : Theme.rule
                Text {
                    anchors.left: parent.left
                    anchors.leftMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.label
                    font.family: Theme.fontText
                    font.pixelSize: 14
                    color: Theme.slate
                }
                Text {
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    text: modelData.time
                    font.family: Theme.fontDigits
                    font.pixelSize: 22
                    color: modelData.state === "done" || modelData.state === "current" ? Theme.bone : Theme.slate
                }
            }
        }
    }
}
