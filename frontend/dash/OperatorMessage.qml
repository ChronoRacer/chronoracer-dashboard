import QtQuick 6.8
import common 1.0
import "operator_palette.js" as Palette

// The operator's flag or message that covers the gauges (`message` is
// operatorMessages.fullscreen: {type, group, label, text}, or {} for none).
// A flag is its colour: there is no flag name on screen, only the operator's
// text, and a flag sent without text is a plain field (the safety car flag
// then says SAFETY CAR). The three message
// kinds carry a small caption over the text. How long it stays is the
// operator's business and is not shown.
Rectangle {
    id: root
    objectName: "operatorMessage"

    property var message: ({})
    readonly property string type: (message && message.type) ? message.type : ""
    readonly property string label: (message && message.label) ? message.label : ""
    readonly property string body: (message && message.text) ? message.text : ""
    readonly property color ink: Palette.foreground(type)

    visible: type !== ""
    color: Palette.background(type)

    OperatorChequer {
        anchors.fill: parent
        visible: root.type === "checkered"
        cell: 50
    }

    // The edge bars of a flag marshal's board; not on the chequered flag.
    Rectangle {
        anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
        width: 18; color: root.ink; opacity: 0.85
        visible: root.type !== "checkered"
    }
    Rectangle {
        anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
        width: 18; color: root.ink; opacity: 0.85
        visible: root.type !== "checkered"
    }

    // On the chequered flag the text needs a plate to be readable.
    Rectangle {
        anchors.centerIn: mainText
        width: mainText.contentWidth + 48
        height: mainText.contentHeight + (caption.visible ? caption.height + 26 : 20)
        radius: 6
        color: "#111111"
        visible: root.type === "checkered" && root.body !== ""
    }

    Text {
        id: caption
        objectName: "operatorMessageLabel"
        text: root.label
        visible: text !== ""
        color: root.ink
        opacity: 0.8
        font.family: Theme.fontText
        font.pixelSize: 18
        font.letterSpacing: 5
        anchors.horizontalCenter: parent.horizontalCenter
        // Just over the painted text, wherever fitting put it.
        y: mainText.y + (mainText.height - mainText.contentHeight) / 2 - height - 2
    }

    Text {
        id: mainText
        objectName: "operatorMessageText"
        text: root.body
        color: root.ink
        font.family: Theme.fontDigitsBold
        font.pixelSize: 68
        font.capitalization: Font.AllUppercase
        font.letterSpacing: 2
        // Up to two lines, shrunk to fit the 1280×400 panel; the rest is cut.
        fontSizeMode: Text.Fit
        minimumPixelSize: 26
        wrapMode: Text.WordWrap
        maximumLineCount: 2
        elide: Text.ElideRight
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        anchors.fill: parent
        anchors.leftMargin: 60; anchors.rightMargin: 60
        anchors.topMargin: 34; anchors.bottomMargin: 24
    }
}
