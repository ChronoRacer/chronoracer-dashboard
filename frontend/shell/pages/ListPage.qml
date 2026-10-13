import QtQuick 6.8
import console 1.0
import shell 1.0

// A data list (tracks, sessions, cars, layouts…): the table on the left and,
// when the screen gives one, a side panel about the selected row with a map
// of the track.
Item {
    id: root
    property var page: null
    readonly property bool hasSide: page !== null && (page.detail || page.preview) ? true : false

    DataTable {
        id: table
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.topMargin: 10
        anchors.bottomMargin: 6
        width: root.hasSide ? parent.width - side.width - 30 : parent.width
        columns: root.page ? root.page.columns : []
        rows: root.page ? root.page.rows : []
        index: root.page ? root.page.index : -1
        empty: root.page ? root.page.empty : ""
    }

    DetailPanel {
        id: side
        visible: root.hasSide
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.right: parent.right
        anchors.margins: 14
        width: 380
        detail: root.page ? root.page.detail : null
        preview: root.page ? root.page.preview : null
    }
}
