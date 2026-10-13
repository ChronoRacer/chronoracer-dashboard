import QtQuick 6.8
import console 1.0

// A table with a cursor row (amber, as in the console's module menu) for
// list pages. Column widths are fractions of the table; 0 shares what the
// other columns leave. Row tags: "active" / "best" green (a stopped-car
// screen may use colour), "action" amber, "dim" grey.
Item {
    id: root
    property var columns: []
    property var rows: []
    property int index: -1
    property string empty: ""
    readonly property int rowH: 40
    readonly property real inner: width - 32
    readonly property var widths: _widths(columns, inner)

    function _widths(cols, total) {
        var fixed = 0, free = 0
        for (var i = 0; i < cols.length; i++) {
            if (cols[i].width > 0) fixed += cols[i].width; else free++
        }
        var rest = free > 0 ? Math.max(0, 1 - fixed) / free : 0
        var out = []
        for (var j = 0; j < cols.length; j++) out.push((cols[j].width > 0 ? cols[j].width : rest) * total)
        return out
    }

    function tagColor(tag) {
        return tag === "active" || tag === "best" ? Theme.fresh
             : tag === "action" ? Theme.amber
             : tag === "dim" ? Theme.slate : Theme.bone
    }

    Row {
        id: head
        x: 16
        height: 30
        Repeater {
            model: root.columns
            Text {
                required property int index
                required property var modelData
                width: root.widths[index] || 0
                height: head.height
                verticalAlignment: Text.AlignVCenter
                horizontalAlignment: modelData.align === "right" ? Text.AlignRight
                                   : modelData.align === "center" ? Text.AlignHCenter : Text.AlignLeft
                rightPadding: modelData.align === "right" ? 12 : 0
                leftPadding: modelData.align === "left" && index > 0 ? 14 : 0
                text: modelData.label
                font.family: Theme.fontText
                font.pixelSize: 14
                color: Theme.slate
                elide: Text.ElideRight
            }
        }
    }

    Rectangle {
        id: headRule
        anchors.top: head.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.leftMargin: 16
        anchors.rightMargin: 16
        height: 1
        color: Theme.rule
    }

    ListView {
        id: list
        anchors.top: headRule.bottom
        anchors.topMargin: 4
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        clip: true
        interactive: false
        model: root.rows
        currentIndex: root.index
        highlightMoveDuration: 0
        onCurrentIndexChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)
        onCountChanged: if (currentIndex >= 0) positionViewAtIndex(currentIndex, ListView.Contain)

        delegate: Rectangle {
            id: rowItem
            required property int index
            required property var modelData
            readonly property bool selected: index === root.index
            readonly property var row: modelData
            width: list.width
            height: root.rowH
            radius: 4
            color: selected ? Theme.amber : "transparent"

            Row {
                x: 8
                height: parent.height
                Repeater {
                    model: root.columns
                    Text {
                        required property int index
                        required property var modelData
                        width: root.widths[index] || 0
                        height: rowItem.height
                        verticalAlignment: Text.AlignVCenter
                        horizontalAlignment: modelData.align === "right" ? Text.AlignRight
                                           : modelData.align === "center" ? Text.AlignHCenter : Text.AlignLeft
                        rightPadding: modelData.align === "right" ? 12 : 0
                        leftPadding: modelData.align === "left" && index > 0 ? 14 : 0
                        text: rowItem.row.cells[modelData.key] !== undefined ? rowItem.row.cells[modelData.key] : ""
                        font.family: modelData.align === "right" ? Theme.fontDigits : Theme.fontText
                        font.pixelSize: modelData.align === "right" ? 21 : 19
                        color: rowItem.selected ? Theme.asphalt : root.tagColor(rowItem.row.tag)
                        elide: Text.ElideRight
                    }
                }
            }
        }
    }

    Text {
        visible: root.rows.length === 0
        anchors.centerIn: parent
        width: parent.width - 80
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: root.empty
        font.family: Theme.fontText
        font.pixelSize: 20
        color: Theme.slateHi
    }
}
