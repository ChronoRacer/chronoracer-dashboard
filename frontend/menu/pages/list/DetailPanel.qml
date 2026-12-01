import QtQuick 6.8
import common 1.0
import "../../components"

// Side panel of a list page: a map of the selected track (when there is
// one) and label/value lines about the selected row. The lines always fit:
// the map takes what they leave (at most 60 % of the panel) and is left out
// when that is too little to read. A line without a value is a sentence
// (a step, a note): full width, wrapped.
Rectangle {
    id: root
    property var detail: null       // {title, lines: [{label, value}]}
    property var preview: null      // a TrackMap map, or null
    readonly property real mapRoom: height - info.height - 8 - 12 - 12
    radius: 6
    color: Theme.panel
    clip: true

    TrackMap {
        id: map
        visible: root.preview !== null && root.preview !== undefined && root.mapRoom >= 70
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 8
        height: visible ? Math.min(parent.height * 0.6, root.mapRoom) : 0
        map: root.preview
    }

    Column {
        id: info
        anchors.top: map.visible ? map.bottom : parent.top
        anchors.topMargin: 12
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        spacing: 6

        Text {
            width: parent.width
            text: root.detail ? root.detail.title : ""
            visible: text !== ""
            font.family: Theme.fontTextMedium
            font.pixelSize: 19
            color: Theme.bone
            elide: Text.ElideRight
        }
        Repeater {
            model: root.detail ? root.detail.lines : []
            Item {
                required property var modelData
                readonly property bool sentence: !modelData.value
                width: parent.width
                height: Math.max(24, sentence ? lineLabel.implicitHeight + 2 : lineValue.implicitHeight)
                Text {
                    id: lineLabel
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.topMargin: 2
                    width: parent.sentence ? parent.width : implicitWidth
                    text: modelData.label
                    font.family: Theme.fontText
                    font.pixelSize: 15
                    color: parent.sentence ? Theme.bone : Theme.slate
                    wrapMode: parent.sentence ? Text.WordWrap : Text.NoWrap
                }
                Text {
                    id: lineValue
                    visible: !parent.sentence
                    anchors.left: lineLabel.right
                    anchors.leftMargin: 14
                    anchors.right: parent.right
                    anchors.top: parent.top
                    horizontalAlignment: Text.AlignRight
                    text: modelData.value
                    font.family: Theme.fontText
                    font.pixelSize: 16
                    lineHeight: 0.9
                    color: Theme.bone
                    wrapMode: Text.WordWrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                }
            }
        }
    }
}
