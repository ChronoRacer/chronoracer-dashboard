import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "#0a0e14"

    // F1-style palette
    readonly property color cAccent: "#29ABE2"
    readonly property color cBrand:  "#E10600"
    readonly property color cOk:     "#2ECC71"
    readonly property color cAlarm:  "#E74C3C"
    readonly property color cText:   "#FFFFFF"
    readonly property color cDim:    "#5a6b7a"
    readonly property color cLine:   "#1e2a38"

    property int mode: 0  // 0=list, 1=confirm delete, 2=create new, 3=config list
    property string pendingDeleteName: ""
    property string newProfileName: ""
    property var profileChars: "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 "
    property int charIndex: 0

    ListModel { id: profileModel }

    // Pit-wall mirror: list/cursor/mode + the in-progress name/char so the
    // operator sees the same screen as the driver (reported, not assumed).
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
        for (var i = 0; i < profileModel.count; i++) items.push(profileModel.get(i).profileName)
        var cfgs = []
        var dc = dashboard.driverConfigs || []
        for (var j = 0; j < dc.length; j++) cfgs.push(dc[j].name || ("Config " + (j + 1)))
        dashboard.report_ui("driver_profile", {
            "title": mode === 3 ? "LOAD CONFIG" : mode === 2 ? "NEW PROFILE" : mode === 1 ? "CONFIRM DELETE" : "DRIVER PROFILES",
            "mode": mode,
            "items": items, "index": profileListView.currentIndex,
            "activeProfile": dashboard.activeProfileName,
            "configs": cfgs, "configIndex": configListView.currentIndex, "activeConfigIndex": dashboard.activeConfigIndex,
            "pendingDeleteName": pendingDeleteName,
            "newProfileName": newProfileName, "char": profileChars[charIndex]
        })
    }
    onModeChanged: reportUi()
    onCharIndexChanged: reportUi()
    onNewProfileNameChanged: reportUi()
    onPendingDeleteNameChanged: reportUi()
    Component.onDestruction: dashboard.report_ui("driver_profile", null)

    Component.onCompleted: { refreshModel(); introAnim.start(); reportUi() }

    function refreshModel() {
        profileModel.clear()
        var profiles = dashboard.driverProfiles
        for (var i = 0; i < profiles.length; i++) {
            profileModel.append({
                "profileName": profiles[i],
                "isActive": profiles[i] === dashboard.activeProfileName
            })
        }
        profileModel.append({"profileName": "Load Config...", "isActive": false})
        profileModel.append({"profileName": "+ Create New",  "isActive": false})
        profileModel.append({"profileName": "Save Current Layout", "isActive": false})
        reportUi()
    }

    // Gradient backdrop
    Rectangle {
        anchors.fill: parent
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#0b1018" }
            GradientStop { position: 1.0; color: "#11171f" }
        }
    }

    // Entrance animation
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
        height: 44

        Rectangle {
            id: brandBlock
            anchors.left: parent.left; anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            width: 6; height: 20; color: root.cBrand
            transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
        }
        Text {
            anchors.left: brandBlock.right; anchors.leftMargin: 14
            anchors.verticalCenter: parent.verticalCenter
            text: {
                if (mode === 3) return "LOAD CONFIG"
                if (mode === 2) return "NEW PROFILE"
                if (mode === 1) return "CONFIRM DELETE"
                return "DRIVER PROFILES"
            }
            color: root.cText; font.pixelSize: 15; font.bold: true; font.letterSpacing: 4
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
                    GradientStop { position: 0.5; color: mode === 1 ? root.cAlarm : root.cAccent }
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

    // Reusable animated highlight
    Component {
        id: rowHighlight
        Item {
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
    }

    // === PROFILE LIST ===
    ListView {
        id: profileListView
        visible: mode === 0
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
        model: profileModel
        onCurrentIndexChanged: root.reportUi()
        highlightFollowsCurrentItem: true
        highlightMoveDuration: 160
        highlightResizeDuration: 0
        highlight: rowHighlight

        delegate: Item {
            id: delegateRoot
            width: ListView.view.width
            height: 38
            property bool current: ListView.isCurrentItem

            Text {
                text: model.profileName
                color: model.isActive ? root.cOk : (delegateRoot.current ? root.cText : root.cDim)
                font.pixelSize: 13; font.bold: model.isActive || delegateRoot.current
                anchors.left: parent.left; anchors.leftMargin: 16
                anchors.verticalCenter: parent.verticalCenter
                Behavior on color { ColorAnimation { duration: 120 } }
            }
            Text {
                visible: model.isActive
                text: "● ACTIVE"; color: root.cOk; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1
                anchors.right: parent.right; anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: "›"; color: root.cAccent; font.pixelSize: 20; font.bold: true
                anchors.right: parent.right; anchors.rightMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                visible: delegateRoot.current && !model.isActive
            }
            MouseArea { anchors.fill: parent; onClicked: profileListView.currentIndex = delegateRoot.index }
        }
    }

    // === CONFIG LIST ===
    Item {
        id: configPanel
        visible: mode === 3
        anchors.top: header.bottom; anchors.topMargin: 6
        anchors.left: parent.left; anchors.right: parent.right
        anchors.bottom: hintBar.top

        Text {
            id: configDriverLabel
            anchors.top: parent.top; anchors.topMargin: 6
            anchors.left: parent.left; anchors.leftMargin: 16
            text: dashboard.activeProfileName
            color: root.cAccent; font.pixelSize: 12; font.bold: true; font.letterSpacing: 1
        }

        ListView {
            id: configListView
            anchors.top: configDriverLabel.bottom; anchors.topMargin: 6
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.leftMargin: 8; anchors.rightMargin: 8
            spacing: 2; clip: true
            currentIndex: dashboard.activeConfigIndex
            model: dashboard.driverConfigs
            onCurrentIndexChanged: root.reportUi()
            highlightFollowsCurrentItem: true
            highlightMoveDuration: 160
            highlightResizeDuration: 0
            highlight: rowHighlight

            delegate: Item {
                required property int index
                required property var modelData
                property bool isCurrent: index === dashboard.activeConfigIndex
                width: ListView.view.width; height: 38

                Text {
                    text: (index + 1) + ".  " + (modelData.name || "Config " + (index + 1))
                    color: configListView.currentIndex === index ? root.cText : root.cDim
                    font.pixelSize: 13; font.bold: isCurrent
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    Behavior on color { ColorAnimation { duration: 120 } }
                }
                Text {
                    visible: isCurrent
                    text: "● ACTIVE"; color: root.cOk; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1
                    anchors.right: parent.right; anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                }
                MouseArea { anchors.fill: parent; onClicked: configListView.currentIndex = parent.index }
            }
        }
    }

    // === CREATE NEW PANEL ===
    Item {
        id: createPanel
        visible: mode === 2
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: hintBar.top

        Column {
            anchors.centerIn: parent
            spacing: 16

            Text {
                text: "PROFILE NAME"
                color: root.cDim; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2
                anchors.horizontalCenter: parent.horizontalCenter
            }

            Rectangle {
                width: 280; height: 52; radius: 6
                color: "#1c2129"
                border.color: root.cAccent; border.width: 2
                anchors.horizontalCenter: parent.horizontalCenter

                Text {
                    text: newProfileName + (newProfileName.length < 15 ? "_" : "")
                    color: root.cText; font.pixelSize: 22; font.bold: true; font.letterSpacing: 1
                    anchors.centerIn: parent
                    // blinking caret feel via opacity pulse on whole text tail is overkill;
                    // keep static underscore which reads as a cursor
                }
            }

            Rectangle {
                width: 120; height: 40; radius: 6
                color: "#11171f"; border.color: root.cLine; border.width: 1
                anchors.horizontalCenter: parent.horizontalCenter
                Text {
                    anchors.centerIn: parent
                    text: profileChars[charIndex] === " " ? "␣" : profileChars[charIndex]
                    color: root.cAccent; font.pixelSize: 22; font.bold: true; font.family: "monospace"
                }
            }

            Text {
                text: "▲▼ LETTER   OK ADD   CANCEL SAVE"
                color: "#3a4a58"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
                anchors.horizontalCenter: parent.horizontalCenter
            }
        }
    }

    // === CONFIRM DELETE PANEL ===
    Item {
        id: deletePanel
        visible: mode === 1
        anchors.top: header.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: hintBar.top

        Column {
            anchors.centerIn: parent
            spacing: 14

            Text {
                text: "DELETE PROFILE"
                color: root.cDim; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2
                anchors.horizontalCenter: parent.horizontalCenter
            }
            Rectangle {
                width: Math.min(300, root.width - 60); height: 56; radius: 6
                color: "#241417"
                border.color: root.cAlarm; border.width: 2
                anchors.horizontalCenter: parent.horizontalCenter
                Text {
                    text: pendingDeleteName
                    color: root.cAlarm; font.pixelSize: 22; font.bold: true; font.letterSpacing: 1
                    anchors.centerIn: parent
                }
                SequentialAnimation on opacity {
                    running: deletePanel.visible; loops: Animation.Infinite
                    NumberAnimation { to: 1.0; duration: 700 }
                    NumberAnimation { to: 0.6; duration: 700 }
                }
            }
            Text {
                text: "OK CONFIRM   ·   CANCEL BACK"
                color: "#3a4a58"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                anchors.horizontalCenter: parent.horizontalCenter
            }
        }
    }

    // Bottom hint bar
    Rectangle {
        id: hintBar
        anchors.bottom: parent.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: 24
        color: "transparent"
        Rectangle { anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: root.cLine }
        Text {
            text: {
                if (mode === 0) return "▲▼ NAVIGATE   OK SELECT   ◀ DELETE   CANCEL BACK"
                if (mode === 1) return "OK CONFIRM   ·   CANCEL BACK"
                if (mode === 2) return "▲▼ LETTER   OK ADD   CANCEL SAVE"
                if (mode === 3) return "▲▼ NAVIGATE   OK LOAD   CANCEL BACK"
                return ""
            }
            color: "#3a4a58"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
            anchors.centerIn: parent
        }
    }

    function onButtonPressed(btn) {
        if (dashboard.dashboardLevel !== 26) return

        if (mode === 0) {
            var profiles = dashboard.driverProfiles
            switch (btn) {
            case "Up":
                profileListView.currentIndex =
                    (profileListView.currentIndex - 1 + profileModel.count) % profileModel.count
                break
            case "Down":
                profileListView.currentIndex =
                    (profileListView.currentIndex + 1) % profileModel.count
                break
            case "OK":
                var idx = profileListView.currentIndex
                if (idx < profiles.length) {
                    dashboard.switch_profile(profiles[idx])
                    refreshModel()
                } else if (idx === profiles.length) {
                    configListView.currentIndex = dashboard.activeConfigIndex
                    mode = 3
                } else if (idx === profiles.length + 1) {
                    newProfileName = ""
                    charIndex = 0
                    mode = 2
                } else if (idx === profiles.length + 2) {
                    dashboard.saveCurrentConfig()
                }
                break
            case "Left":
                var delIdx = profileListView.currentIndex
                var profs = dashboard.driverProfiles
                if (delIdx < profs.length && profs[delIdx] !== "Default") {
                    pendingDeleteName = profs[delIdx]
                    mode = 1
                }
                break
            case "Cancel":
                dashboard.close_driver_profile_menu()
                break
            }
        } else if (mode === 1) {
            if (btn === "OK") {
                dashboard.delete_profile(pendingDeleteName)
                mode = 0
                refreshModel()
            } else if (btn === "Cancel") {
                mode = 0
            }
        } else if (mode === 2) {
            if (btn === "Up") {
                charIndex = (charIndex - 1 + profileChars.length) % profileChars.length
            } else if (btn === "Down") {
                charIndex = (charIndex + 1) % profileChars.length
            } else if (btn === "OK") {
                if (newProfileName.length < 15) {
                    newProfileName += profileChars[charIndex]
                }
            } else if (btn === "Cancel") {
                if (newProfileName.length > 0) {
                    var trimmed = newProfileName.trim()
                    if (trimmed.length > 0) {
                        dashboard.create_profile(trimmed)
                    }
                }
                mode = 0
                refreshModel()
            }
        } else if (mode === 3) {
            if (btn === "Up") {
                configListView.currentIndex =
                    (configListView.currentIndex - 1 + dashboard.driverConfigs.length) % dashboard.driverConfigs.length
            } else if (btn === "Down") {
                configListView.currentIndex =
                    (configListView.currentIndex + 1) % dashboard.driverConfigs.length
            } else if (btn === "OK") {
                dashboard.loadConfig(configListView.currentIndex)
                mode = 0
            } else if (btn === "Cancel") {
                mode = 0
            }
        }
    }

    Connections {
        target: dashboard
        function onButtonPressed(button) { root.onButtonPressed(button) }
        function onDriverProfilesChanged() { refreshModel() }
        function onActiveProfileChanged() { refreshModel() }
        function onConfigsChanged() { refreshModel() }
    }
}
