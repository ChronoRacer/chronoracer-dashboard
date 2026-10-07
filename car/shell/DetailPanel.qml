import QtQuick 6.8
import console 1.0

// Side panel of a list page: a map of the selected track (when there is
// one) and label/value lines about the selected row.
Rectangle {
    id: root
    property var detail: null       // {title, lines: [{label, value}]}
    property var preview: null      // a TrackMap map, or null
    radius: 6
    color: Theme.panel

    TrackMap {
        id: map
        visible: root.preview !== null && root.preview !== undefined
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.margins: 8
        height: visible ? Math.min(parent.height * 0.48, 150) : 0
        map: root.preview
    }

    Column {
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
                width: parent.width
                height: Math.max(24, lineValue.implicitHeight)
                Text {
                    id: lineLabel
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.topMargin: 2
                    text: modelData.label
                    font.family: Theme.fontText
                    font.pixelSize: 15
                    color: Theme.slate
                }
                Text {
                    id: lineValue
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
