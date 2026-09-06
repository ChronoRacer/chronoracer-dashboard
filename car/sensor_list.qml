import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "#0a0e14"

    // F1-style palette
    readonly property color cAccent: "#29ABE2"
    readonly property color cBrand:  "#E10600"
    readonly property color cWarn:   "#F39C12"
    readonly property color cAlarm:  "#E74C3C"
    readonly property color cText:   "#FFFFFF"
    readonly property color cDim:    "#5a6b7a"
    readonly property color cLine:   "#1e2a38"

    property bool editMode: false
    property string editKey: ""
    property string editName: ""
    property real editWarning: 0
    property real editAlarm: 0
    property int editField: 0  // 0 = warning, 1 = alarm

    ListModel { id: sensorModel }

    // Pit-wall mirror: the list (name/unit/W/A), cursor and the edit form.
    // Pit-wall reporting is only for the driver's dash; the admin window embeds a
    // second DashContent (mirrorInstance) whose copies of us must stay silent.
    function _isMirror() {
        for (var p = parent; p; p = p.parent)
            if (p.mirrorInstance !== undefined) return p.mirrorInstance
        return false
    }

    function reportUi() {
        if (_isMirror()) return
        var items = []
        for (var i = 0; i < sensorModel.count; i++) {
            var it = sensorModel.get(i)
            items.push({ "name": formatName(it.sensorName), "unit": it.sensorUnit || "", "w": it.sensorWarning, "a": it.sensorAlarm })
        }
        dashboard.report_ui("sensor_list", {
            "title": editMode ? "EDIT SENSOR" : "SENSOR LIST",
            "items": items, "index": sensorListView.currentIndex,
            "editMode": editMode, "editName": formatName(editName), "editField": editField,
            "editWarning": editWarning, "editAlarm": editAlarm
        })
    }
    onEditModeChanged: reportUi()
    onEditFieldChanged: reportUi()
    onEditWarningChanged: reportUi()
    onEditAlarmChanged: reportUi()
    Component.onDestruction: dashboard.report_ui("sensor_list", null)

    Component.onCompleted: { refreshModel(); introAnim.start(); reportUi() }

    Connections {
        target: dashboard
        function onSensorProfilesChanged() { refreshModel() }
    }

    function refreshModel() {
        var idx = sensorListView.currentIndex
        sensorModel.clear()
        var profiles = dashboard.sensorProfiles
        var keys = Object.keys(profiles)
        for (var i = 0; i < keys.length; i++) {
            var key = keys[i]
            var p = profiles[key]
            sensorModel.append({
                sensorKey: key,
                sensorName: p.displayName || p.name || key,
                sensorUnit: p.unit || "",
                sensorWarning: p.warning,
                sensorAlarm: p.alarm
            })
        }
        if (idx >= 0 && idx < sensorModel.count)
            sensorListView.currentIndex = idx
        reportUi()
    }

    function formatName(name) {
        return name.split("_").map(function(w) {
            if (w.length <= 2) return w.toUpperCase()
            return w.charAt(0).toUpperCase() + w.slice(1)
        }).join(" ")
    }

    // Dark gradient backdrop
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0b1018" }
            GradientStop { position: 1.0; color: "#11171f" }
        }
    }

    // Entrance animation: fade + slide
    opacity: 0
    transform: Translate { id: slideIn; x: -48 }
    ParallelAnimation {
        id: introAnim
        NumberAnimation { target: root;    property: "opacity"; from: 0; to: 1;  duration: 200; easing.type: Easing.OutCubic }
        NumberAnimation { target: slideIn; property: "x";       from: -48; to: 0; duration: 320; easing.type: Easing.OutCubic }
    }

    // ── Header ─────────────────────────────────────────────────────────────────
    Item {
        id: header
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 46

        Rectangle {
            id: brandBlock
            anchors.left: parent.left; anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 6; height: 22; color: root.cBrand
            transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
        }
        Text {
            anchors.left: brandBlock.right; anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: editMode ? "EDIT SENSOR" : "SENSOR LIST"
            color: root.cText; font.pixelSize: 16; font.bold: true; font.letterSpacing: 4
        }
        Rectangle {
            anchors.bottom: parent.bottom
            anchors.left: parent.left; anchors.leftMargin: 12
            anchors.right: parent.right; anchors.rightMargin: 12
            height: 2; color: root.cLine
            Rectangle {
                height: parent.height; width: parent.width * 0.34
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "transparent" }
                    GradientStop { position: 0.5; color: editMode ? root.cWarn : root.cAccent }
                    GradientStop { position: 1.0; color: "transparent" }
                }
                SequentialAnimation on x {
                    running: true; loops: Animation.Infinite
                    NumberAnimation { from: 0; to: parent.width - (parent.width * 0.34); duration: 2600; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0; duration: 2600; easing.type: Easing.InOutSine }
                }
            }
        }
    }

    // === LIST VIEW ===
    ListView {
        id: sensorListView
        visible: !editMode
        anchors.top: header.bottom
        anchors.topMargin: 6
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: hintBar.top
        anchors.leftMargin: 8
        anchors.rightMargin: 8
        spacing: 2
        clip: true
        currentIndex: 0
        model: sensorModel
        onCurrentIndexChanged: root.reportUi()

        highlightFollowsCurrentItem: true
        highlightMoveDuration: 160
        highlightResizeDuration: 0
        highlight: Item {
            z: 0
            Rectangle {
                anchors.fill: parent; radius: 4
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: "#16334a" }
                    GradientStop { position: 1.0; color: "transparent" }
                }
            }
            Rectangle {
                anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                width: 4; radius: 2; color: root.cAccent
                SequentialAnimation on opacity {
                    running: true; loops: Animation.Infinite
                    NumberAnimation { to: 1.0;  duration: 650; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0.35; duration: 650; easing.type: Easing.InOutSine }
                }
            }
        }

        delegate: Item {
            id: delegateRoot
            width: ListView.view.width
            height: 42
            property bool current: ListView.isCurrentItem

            Text {
                text: model.sensorName
                color: delegateRoot.current ? root.cText : root.cDim
                font.pixelSize: 13; font.bold: delegateRoot.current
                anchors.left: parent.left; anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                Behavior on color { ColorAnimation { duration: 120 } }
            }
            Text {
                text: model.sensorUnit || ""
                color: "#3a4a58"; font.pixelSize: 10
                anchors.left: parent.left; anchors.leftMargin: 168
                anchors.verticalCenter: parent.verticalCenter
            }

            Row {
                anchors.right: parent.right; anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                spacing: 16

                Row {
                    spacing: 5
                    Text { text: "W"; color: root.cWarn; font.pixelSize: 11; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
                    Text {
                        text: model.sensorWarning.toFixed(0)
                        color: delegateRoot.current ? "#fff" : "#566776"
                        font.pixelSize: 13; font.bold: delegateRoot.current; font.family: "monospace"
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                Row {
                    spacing: 5
                    Text { text: "A"; color: root.cAlarm; font.pixelSize: 11; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
                    Text {
                        text: model.sensorAlarm.toFixed(0)
                        color: delegateRoot.current ? "#fff" : "#566776"
                        font.pixelSize: 13; font.bold: delegateRoot.current; font.family: "monospace"
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
            }

            MouseArea {
                anchors.fill: parent
                onClicked: sensorListView.currentIndex = delegateRoot.index
            }
        }
    }

    // === EDIT PANEL ===
    Item {
        id: editPanel
        visible: editMode
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: hintBar.top

        Column {
            anchors.centerIn: parent
            spacing: 16

            Text {
                text: formatName(editName)
                color: root.cText; font.pixelSize: 17; font.bold: true; font.letterSpacing: 2
                anchors.horizontalCenter: parent.horizontalCenter
            }

            Item { width: 1; height: 6 }

            // Warning field
            Rectangle {
                width: Math.min(320, root.width - 40)
                height: 58; radius: 6
                color: editField === 0 ? "#1c2129" : "#0f141b"
                border.color: editField === 0 ? root.cWarn : root.cLine
                border.width: editField === 0 ? 2 : 1
                anchors.horizontalCenter: parent.horizontalCenter
                scale: editField === 0 ? 1.0 : 0.97
                Behavior on scale { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
                Behavior on border.color { ColorAnimation { duration: 130 } }

                Rectangle {
                    visible: editField === 0
                    anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                    width: 4; radius: 2; color: root.cWarn
                    SequentialAnimation on opacity {
                        running: editField === 0; loops: Animation.Infinite
                        NumberAnimation { to: 1.0; duration: 600 }
                        NumberAnimation { to: 0.4; duration: 600 }
                    }
                }
                Text {
                    text: "WARNING"; color: root.cWarn; font.pixelSize: 13; font.bold: true; font.letterSpacing: 2
                    anchors.left: parent.left; anchors.leftMargin: 18; anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: editWarning.toFixed(0)
                    color: editField === 0 ? root.cText : "#566776"
                    font.pixelSize: 30; font.bold: true; font.family: "monospace"
                    anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter
                }
            }

            // Alarm field
            Rectangle {
                width: Math.min(320, root.width - 40)
                height: 58; radius: 6
                color: editField === 1 ? "#1c2129" : "#0f141b"
                border.color: editField === 1 ? root.cAlarm : root.cLine
                border.width: editField === 1 ? 2 : 1
                anchors.horizontalCenter: parent.horizontalCenter
                scale: editField === 1 ? 1.0 : 0.97
                Behavior on scale { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
                Behavior on border.color { ColorAnimation { duration: 130 } }

                Rectangle {
                    visible: editField === 1
                    anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                    width: 4; radius: 2; color: root.cAlarm
                    SequentialAnimation on opacity {
                        running: editField === 1; loops: Animation.Infinite
                        NumberAnimation { to: 1.0; duration: 600 }
                        NumberAnimation { to: 0.4; duration: 600 }
                    }
                }
                Text {
                    text: "ALARM"; color: root.cAlarm; font.pixelSize: 13; font.bold: true; font.letterSpacing: 2
                    anchors.left: parent.left; anchors.leftMargin: 18; anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: editAlarm.toFixed(0)
                    color: editField === 1 ? root.cText : "#566776"
                    font.pixelSize: 30; font.bold: true; font.family: "monospace"
                    anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }

    // Bottom hint bar
    Rectangle {
        id: hintBar
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: 26
        color: "transparent"
        Rectangle { anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: root.cLine }
        Text {
            text: editMode
                ? "▲▼  ADJUST      ◀▶  SWITCH      OK  SAVE      CANCEL  BACK"
                : "▲▼  NAVIGATE      OK  EDIT      CANCEL  BACK"
            color: "#3a4a58"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
            anchors.centerIn: parent
        }
    }

    // Button handling
    function onButtonPressed(btn) {
        if (dashboard.dashboardLevel !== 5) return

        if (editMode) {
            switch (btn) {
            case "Up":
                if (editField === 0) editWarning += 1
                else editAlarm += 1
                break
            case "Down":
                if (editField === 0) editWarning -= 1
                else editAlarm -= 1
                break
            case "Left":
            case "Right":
                editField = (editField + 1) % 2
                break
            case "OK":
                dashboard.update_sensor_thresholds(editKey, editWarning, editAlarm)
                editMode = false
                refreshModel()
                break
            case "Cancel":
                editMode = false
                break
            }
        } else {
            switch (btn) {
            case "Up":
                sensorListView.currentIndex =
                    (sensorListView.currentIndex - 1 + sensorModel.count) % sensorModel.count
                break
            case "Down":
                sensorListView.currentIndex =
                    (sensorListView.currentIndex + 1) % sensorModel.count
                break
            case "OK":
                if (sensorModel.count > 0) {
                    var item = sensorModel.get(sensorListView.currentIndex)
                    editKey = item.sensorKey
                    editName = item.sensorName
                    editWarning = item.sensorWarning
                    editAlarm = item.sensorAlarm
                    editField = 0
                    editMode = true
                }
                break
            case "Cancel":
                dashboard.close_sensor_list()
                break
            }
        }
    }

    Connections {
        target: dashboard
        function onButtonPressed(button) {
            root.onButtonPressed(button)
        }
    }
}
