import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "#0a0e14"

    // F1-style palette
    readonly property color cAccent: "#29ABE2"   // selection / data cyan
    readonly property color cBrand:  "#E10600"   // F1 signature red
    readonly property color cText:   "#FFFFFF"
    readonly property color cDim:    "#5a6b7a"
    readonly property color cLine:   "#1e2a38"

    property var menuItems: [
        "Messages",
        "Driver profile",
        "Pitstop timer reset",
        "Race timer reset",
        "Sector 1 coordinates",
        "Sector 2 coordinates",
        "Start line coordinates",
        "Sensor list"
    ]

    // Dark vertical gradient backdrop
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0b1018" }
            GradientStop { position: 1.0; color: "#11171f" }
        }
    }

    // ── Entrance animation: fade + slide-in ────────────────────────────────────
    opacity: 0
    transform: Translate { id: slideIn; x: -48 }
    // Pit-wall mirror: report exactly what is on screen (list + cursor). The
    // server only ever draws what we report — never assumes a press "worked".
    // Pit-wall reporting is only for the driver's dash; the admin window embeds a
    // second DashContent (mirrorInstance) whose copies of us must stay silent.
    function _isMirror() {
        for (var p = parent; p; p = p.parent)
            if (p.mirrorInstance !== undefined) return p.mirrorInstance
        return false
    }

    function reportUi() {
        if (_isMirror()) return
        dashboard.report_ui("settings", { "title": "SETTINGS", "items": menuItems, "index": listView.currentIndex })
    }
    Component.onCompleted: { introAnim.start(); reportUi() }
    Component.onDestruction: dashboard.report_ui("settings", null)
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

        // Skewed brand block (F1 angular)
        Rectangle {
            id: brandBlock
            anchors.left: parent.left
            anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 6; height: 22
            color: root.cBrand
            transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
        }

        Text {
            anchors.left: brandBlock.right
            anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: "SETTINGS"
            color: root.cText
            font.pixelSize: 16; font.bold: true; font.letterSpacing: 4
        }

        // Close (X) button
        Rectangle {
            anchors.right: parent.right
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 28; height: 28; radius: 4
            color: _xMa.containsMouse ? "#2a1416" : "transparent"
            border.color: _xMa.containsMouse ? root.cBrand : root.cLine; border.width: 1
            Text {
                anchors.centerIn: parent; text: "✕"
                color: _xMa.containsMouse ? root.cBrand : root.cDim; font.pixelSize: 13; font.bold: true
            }
            MouseArea {
                id: _xMa; anchors.fill: parent; anchors.margins: -6
                hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: dashboard.close_settings_menu()
            }
        }

        // Animated underline sweep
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
                    GradientStop { position: 0.5; color: root.cAccent }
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

    // ── Menu list ───────────────────────────────────────────────────────────────
    ListView {
        id: listView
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
        model: menuItems
        onCurrentIndexChanged: root.reportUi()

        highlightFollowsCurrentItem: true
        highlightMoveDuration: 160
        highlightResizeDuration: 0
        preferredHighlightBegin: 0
        highlight: Item {
            z: 0
            Rectangle {
                anchors.fill: parent
                radius: 4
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
            id: row
            required property int index
            required property string modelData
            width: ListView.view.width
            height: 38
            property bool current: ListView.isCurrentItem

            // index number (F1 list style)
            Text {
                anchors.left: parent.left; anchors.leftMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                text: (row.index + 1).toString().padStart(2, "0")
                color: row.current ? root.cAccent : "#2f3e4c"
                font.pixelSize: 11; font.bold: true; font.family: "monospace"
            }

            Text {
                anchors.left: parent.left; anchors.leftMargin: 44
                anchors.verticalCenter: parent.verticalCenter
                text: row.modelData
                color: row.current ? root.cText : root.cDim
                font.pixelSize: 14; font.bold: row.current
                font.letterSpacing: row.current ? 1 : 0
                Behavior on color { ColorAnimation { duration: 120 } }
            }

            Text {
                anchors.right: parent.right; anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                text: "›"
                color: root.cAccent
                font.pixelSize: 22; font.bold: true
                opacity: row.current ? 1 : 0
                Behavior on opacity { NumberAnimation { duration: 140 } }
            }

            MouseArea {
                anchors.fill: parent
                onClicked: { listView.currentIndex = row.index; root.activateCurrentItem() }
            }
        }
    }

    // ── Bottom hint ───────────────────────────────────────────────────────────
    Rectangle {
        id: hintBar
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: 26
        color: "transparent"
        Rectangle { anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: root.cLine }
        Text {
            anchors.centerIn: parent
            text: "▲▼  NAVIGATE      OK  SELECT      CANCEL  BACK"
            color: "#3a4a58"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
        }
    }

    function activateCurrentItem() {
        var selectedItem = menuItems[listView.currentIndex]
        if (selectedItem === "Messages") {
            dashboard.open_driver_messages()
        } else if (selectedItem === "Driver profile") {
            dashboard.open_driver_profile_menu()
        } else if (selectedItem === "Start line coordinates") {
            dashboard.openGpsMapMode("start")
        } else if (selectedItem === "Sector 1 coordinates") {
            dashboard.openGpsMapMode("s1")
        } else if (selectedItem === "Sector 2 coordinates") {
            dashboard.openGpsMapMode("s2")
        } else if (selectedItem === "Sensor list") {
            dashboard.open_sensor_list()
        } else {
            console.log("Selected:", selectedItem)
        }
    }

    function onButtonPressed(button) {
        if (dashboard.dashboardLevel !== 25) return

        switch (button) {
        case "Up":
            listView.currentIndex =
                (listView.currentIndex - 1 + menuItems.length) % menuItems.length
            break
        case "Down":
            listView.currentIndex =
                (listView.currentIndex + 1) % menuItems.length
            break
        case "OK":
            root.activateCurrentItem()
            break
        case "Cancel":
        case "Escape":
            dashboard.close_settings_menu()
            break
        }
    }

    Connections {
        target: dashboard
        function onButtonPressed(button) {
            root.onButtonPressed(button)
        }
    }
}
