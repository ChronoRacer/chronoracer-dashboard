import QtQuick 6.8
import common 1.0
import "operator_palette.js" as Palette

// The operator's messages that are not on the whole screen (`messages` is
// operatorMessages.strip), above the gauges: one equal part each, the oldest
// on the left. A part is the message's colour with its text; a flag sent
// without text is just its colour (the safety car flag then says SAFETY CAR).
Item {
    id: root
    objectName: "operatorStrip"

    property var messages: []
    readonly property int count: messages ? messages.length : 0

    height: 44

    Row {
        anchors.fill: parent

        Repeater {
            model: root.messages

            delegate: Rectangle {
                id: part
                required property var modelData
                required property int index
                readonly property color ink: Palette.foreground(modelData.type)

                width: root.width / Math.max(1, root.count)
                height: root.height
                color: Palette.background(modelData.type)
                clip: true

                // The chequered flag keeps its pattern at the left edge and
                // leaves the rest dark, so its text stays readable.
                OperatorChequer {
                    id: chequer
                    anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                    width: visible ? 66 : 0
                    visible: part.modelData.type === "checkered"
                    cell: 11
                }

                // A dark seam between two parts, so two of one colour stay two.
                Rectangle {
                    anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
                    width: 3; color: Theme.asphalt
                    visible: part.index < root.count - 1
                }

                Row {
                    anchors.left: chequer.right; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 10

                    Text {
                        id: kind
                        text: part.modelData.label
                        visible: text !== ""
                        color: part.ink
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 19
                        font.letterSpacing: 1
                        anchors.verticalCenter: parent.verticalCenter
                    }

                    Text {
                        id: words
                        text: part.modelData.text
                        color: part.ink
                        font.family: Theme.fontTextMedium
                        font.pixelSize: 18
                        elide: Text.ElideRight
                        width: parent.width - (kind.visible ? kind.width + parent.spacing : 0)
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }
        }
    }
}
