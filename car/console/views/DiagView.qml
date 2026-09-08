pragma ComponentBehavior: Bound
import QtQuick 6.8
import console 1.0

// Diagnostyka — a list nobody reads while driving, answering one question
// before leaving the paddock: is every channel actually alive. Two columns
// of four rows from `dashboard.diagRows` (backend/diag.py, refreshed every
// 2 s). See task-11-brief.md Interfaces, spec R39,
// docs/design/console-mockup.html `<!-- ══ DIAGNOSTYKA -->`.
Item {
    id: root
    property string name: ""

    readonly property var rows: dashboard.diagRows
    readonly property var leftRows: root.rows.slice(0, 4)
    readonly property var rightRows: root.rows.slice(4, 8)

    function pipColor(state) {
        if (state === "bad") return Theme.redline
        if (state === "off") return Theme.pipOff
        return Theme.fresh
    }

    // OK opens the full channel list overlay (dashboard.open_sensor_list) —
    // Rail.qml's hint for this view: "OK — lista kanałów".
    Connections {
        target: dashboard
        function onButtonPressed(btn) {
            if (btn === "OK") dashboard.open_sensor_list()
        }
    }

    Item {
        id: leftCol
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: Math.round((parent.width - 1) / 2)

        Column {
            anchors.left: parent.left; anchors.leftMargin: 24
            anchors.right: parent.right; anchors.rightMargin: 24
            anchors.verticalCenter: parent.verticalCenter
            spacing: 13

            Repeater {
                model: root.leftRows
                delegate: DiagRow { required property var modelData; row: modelData }
            }
        }
    }

    Rectangle {
        anchors.left: leftCol.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        width: 1
        color: Theme.rule
    }

    Item {
        id: rightCol
        anchors.left: leftCol.right
        anchors.leftMargin: 1
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom

        Column {
            anchors.left: parent.left; anchors.leftMargin: 24
            anchors.right: parent.right; anchors.rightMargin: 24
            anchors.verticalCenter: parent.verticalCenter
            spacing: 13

            Repeater {
                model: root.rightRows
                delegate: DiagRow { required property var modelData; row: modelData }
            }
        }
    }

    // Local delegate component (not a shared file — only DiagView uses this
    // exact `{name, state, detail}` row layout).
    component DiagRow: Item {
        id: drow
        required property var row
        width: parent ? parent.width : 0
        height: Math.max(pip.height, nm.implicitHeight, det.implicitHeight)

        Rectangle {
            id: pip
            width: 13; height: 13
            anchors.verticalCenter: parent.verticalCenter
            color: root.pipColor(drow.row.state)
        }
        Text {
            id: nm
            text: drow.row.name
            font.family: Theme.fontText
            font.pixelSize: 20
            color: drow.row.state === "off" ? Theme.slateHi : Theme.bone
            anchors.left: pip.right; anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            anchors.right: det.left; anchors.rightMargin: 14
            elide: Text.ElideRight
        }
        Text {
            id: det
            text: drow.row.detail
            font.family: Theme.fontDigits
            font.pixelSize: 18
            color: drow.row.state === "off" ? Theme.slate : Theme.slateHi
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            horizontalAlignment: Text.AlignRight
        }
    }
}
