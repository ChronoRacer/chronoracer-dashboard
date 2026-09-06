import QtQuick 6.8
import QtQuick.Controls 6.8
import QtQuick.Layouts 6.8
import QtCharts

Window {
    id: root
    visible: false
    title: "Pit Wall Admin"
    color: "#13161d"
    width: 1920
    height: 1080
    minimumWidth: 1920
    minimumHeight: 1080

    property var cachedSensorValues: []

    onClosing: function(event) {
        event.accepted = false
        root.hide()
    }

    readonly property var moduleFiles: [
        "../car/single_gauge.qml", "../car/tire_pressure.qml",
        "../car/temp_bars.qml", "../car/six_data.qml", "../car/QML/LiveChart.qml",
        "../car/race_info.qml", "../car/four_gauges.qml",
        "../car/single_gauge_v2.qml", "../car/two_slot.qml"
    ]

    readonly property var tabLabels: [
        "Overview", "Communication", "Pit", "Team", "Race", "Analytics", "Settings", "Diag", "GPS"
    ]

    property int activeTab: 0
    property bool mirrorCollapsed: false

    // Layout constants
    readonly property real _rightPanelW:  170
    readonly property real _divW:         2
    readonly property real _mirrorXScale: 1.035
    readonly property real _scaledMirrorW: Math.round(1280 * _mirrorXScale)
    readonly property real _mirrorFullH:   Math.round(400  * _mirrorXScale)
    readonly property real _mirrorSmallH:  Math.round(_mirrorFullH / 4)
    readonly property real _leftPanelW: root.width - _rightPanelW - 2 * _divW - _scaledMirrorW

    function fmtTime(secs) {
        var h  = Math.floor(secs / 3600)
        var m  = Math.floor((secs % 3600) / 60)
        var s  = Math.floor(secs % 60)
        var t  = Math.floor((secs % 1) * 10)
        var mm = (m < 10 ? "0" : "") + m
        var ss = (s < 10 ? "0" : "") + s
        return (h > 0 ? (h + ":") : "") + mm + ":" + ss + "." + t
    }

    function flagColor(f) {
        switch (f) {
            case "safety":    return "#FFF200"
            case "yellow":    return "#FFD700"
            case "green":     return "#27AE60"
            case "red":       return "#E74C3C"
            case "blue":      return "#2980B9"
            case "checkered": return "#EEEEEE"
            case "pit":       return "#D35400"
            case "info":      return "#1A2744"
            default:          return "#333333"
        }
    }

    function flagTextColor(f) {
        switch (f) {
            case "green": case "blue": case "pit": case "info": return "#ffffff"
            default: return "#111111"
        }
    }

    function hasAdmin()  { return typeof admin !== "undefined" && admin !== null }
    function isDriving() { return root.hasAdmin() && admin.adminMode === "driving" }
    function canRisk()   { return !root.isDriving() || (root.hasAdmin() && admin.adminUnlocked) }

    // Alarm notification tracking
    property var _adminAckedAlarmKeys: ({})
    property var _adminAlarmCooldowns: ({})   // sensorName → expiry ms; 60 s re-alarm suppression
    property var _pendingAdminAlarm: null

    function _checkNewAlarms() {
        var now = Date.now()
        if (!dashboard.hasAlarms) {
            var active = dashboard.activeWarnings
            var activeKeys = ({})
            for (var i = 0; i < active.length; i++) activeKeys[active[i].name] = true
            var newAcked = ({})
            var cooldowns = Object.assign({}, root._adminAlarmCooldowns)
            for (var k in root._adminAckedAlarmKeys) {
                if (activeKeys[k]) {
                    newAcked[k] = true            // still active — keep acked
                } else {
                    cooldowns[k] = now + 60000    // just cleared after ack — start 60 s window
                }
            }
            root._adminAckedAlarmKeys = newAcked
            root._adminAlarmCooldowns = cooldowns
            root._pendingAdminAlarm = null
            return
        }
        var warnings = dashboard.activeWarnings
        for (var j = 0; j < warnings.length; j++) {
            var w = warnings[j]
            if (!root._adminAckedAlarmKeys[w.name]) {
                var expiry = root._adminAlarmCooldowns[w.name]
                if (expiry && now < expiry) continue   // within 60 s cooldown — skip
                root._pendingAdminAlarm = w
                return
            }
        }
        root._pendingAdminAlarm = null
    }

    Connections {
        target: dashboard
        function onWarningStatusChanged() { root._checkNewAlarms() }
    }

    // Inline components (used in header/right panel only)
    component ABtn: Rectangle {
        id: _ab
        property string label: ""
        property color btnColor: "#1e2535"
        property bool active: false
        signal clicked()
        height: 34; radius: 8
        color: _abMa.containsMouse ? Qt.lighter(btnColor, 1.5) : (active ? "#1e3a52" : btnColor)
        border.color: active ? "#29ABE2" : "#2a3347"; border.width: 1
        Text { text: parent.label; color: parent.active ? "#29ABE2" : "#9aabb8"; font.pixelSize: 12; font.bold: parent.active; anchors.centerIn: parent }
        MouseArea { id: _abMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: _ab.clicked() }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // 1. MODE HEADER  (36 px)
    // ═══════════════════════════════════════════════════════════════════════════
    Rectangle {
        id: modeHeader
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 36
        color: "#0d1017"

        Row {
            anchors.left: parent.left; anchors.leftMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 8

            Rectangle {
                width: 10; height: 10; radius: 5
                anchors.verticalCenter: parent.verticalCenter
                color: root.isDriving() ? "#E74C3C" : "#2ECC71"
            }
            Text {
                text: root.hasAdmin() ? admin.adminMode.toUpperCase() + " MODE" : "PIT MODE"
                color: root.isDriving() ? "#E74C3C" : "#2ECC71"
                font.pixelSize: 11; font.bold: true; font.letterSpacing: 2
                anchors.verticalCenter: parent.verticalCenter
            }

            Rectangle {
                id: holdUnlockBtn
                visible: root.isDriving() && root.hasAdmin() && !admin.adminUnlocked
                onVisibleChanged: if (!visible) { holdAnim.stop(); holdFill.width = 0 }
                width: 128; height: 24; radius: 4; clip: true
                color: "#1e1e1e"; border.color: "#555"; border.width: 1
                anchors.verticalCenter: parent.verticalCenter
                Rectangle {
                    id: holdFill
                    width: 0; height: parent.height; radius: parent.radius; color: "#7a4a10"
                    NumberAnimation {
                        id: holdAnim
                        target: holdFill; property: "width"
                        from: 0; to: holdUnlockBtn.width; duration: 2000
                        onFinished: if (root.hasAdmin()) admin.unlockTemporarily()
                    }
                }
                Text { anchors.centerIn: parent; text: "HOLD TO UNLOCK"; color: "#aaa"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1 }
                MouseArea {
                    anchors.fill: parent
                    onPressed:  { holdFill.width = 0; holdAnim.start() }
                    onReleased: { holdAnim.stop(); holdFill.width = 0 }
                    onCanceled: { holdAnim.stop(); holdFill.width = 0 }
                }
            }

            Text {
                visible: root.isDriving() && root.hasAdmin() && admin.adminUnlocked
                text: "UNLOCKED · " + Math.max(0, Math.ceil(admin.unlockExpiresAt - admin.now)) + "s"
                color: "#F39C12"; font.pixelSize: 10; font.bold: true
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        // ── Hamburger menu button — far right ───────────────────────────────
        Rectangle {
            id: headerMenuBtn
            anchors.right: parent.right; anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 32; height: 24; radius: 6
            color: _hmMa.containsMouse ? "#1e2a38" : "transparent"
            border.color: _hmMa.containsMouse ? "#29ABE2" : "transparent"; border.width: 1

            Column {
                anchors.centerIn: parent; spacing: 4
                Repeater {
                    model: 3
                    Rectangle { width: 16; height: 2; radius: 1; color: headerMenuPopup.visible ? "#29ABE2" : "#6a7a8a" }
                }
            }

            MouseArea {
                id: _hmMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onClicked: headerMenuPopup.visible = !headerMenuPopup.visible
            }
        }

        // Session info — centre
        Row {
            anchors.centerIn: parent; spacing: 24
            Column {
                spacing: 1; anchors.verticalCenter: parent.verticalCenter
                Text { text: "DRIVER"; color: "#3a4a5a"; font.pixelSize: 8; font.letterSpacing: 1; anchors.horizontalCenter: parent.horizontalCenter }
                Text { text: dashboard.activeProfileName; color: "#ccd6e0"; font.pixelSize: 12; font.bold: true }
            }
            Column {
                spacing: 1; anchors.verticalCenter: parent.verticalCenter; visible: root.hasAdmin()
                Text { text: "RACE"; color: "#3a4a5a"; font.pixelSize: 8; font.letterSpacing: 1; anchors.horizontalCenter: parent.horizontalCenter }
                Text { text: root.hasAdmin() ? root.fmtTime(admin.raceElapsed) : "--"; color: root.hasAdmin() && admin.raceRunning ? "#2ECC71" : "#4a5a6a"; font.pixelSize: 12; font.bold: true; font.family: "monospace" }
            }

            Column {
                spacing: 1; anchors.verticalCenter: parent.verticalCenter; visible: root.hasAdmin()
                Text { text: "STINT"; color: "#3a4a5a"; font.pixelSize: 8; font.letterSpacing: 1; anchors.horizontalCenter: parent.horizontalCenter }
                Text { text: root.hasAdmin() ? root.fmtTime(admin.stintElapsed) : "--"; color: root.hasAdmin() && admin.stintRunning ? "#29ABE2" : "#4a5a6a"; font.pixelSize: 12; font.bold: true; font.family: "monospace" }
            }
            Column {
                spacing: 1; anchors.verticalCenter: parent.verticalCenter
                Text { text: "FLAG"; color: "#3a4a5a"; font.pixelSize: 8; font.letterSpacing: 1; anchors.horizontalCenter: parent.horizontalCenter }
                Rectangle {
                    id: flagPill
                    property bool hf: dashboard.hasFlagOverlay
                    property string ft: hf && dashboard.activeFlagOverlay ? (dashboard.activeFlagOverlay.flag_type || "") : ""
                    width: 52; height: 16; radius: 3
                    color: hf ? root.flagColor(ft) : "#161616"
                    Text { anchors.centerIn: flagPill; font.pixelSize: 9; font.bold: true; text: flagPill.hf ? flagPill.ft.toUpperCase() : "NONE"; color: flagPill.hf ? root.flagTextColor(flagPill.ft) : "#444" }
                }
            }
            Row {
                spacing: 6; anchors.verticalCenter: parent.verticalCenter; visible: dashboard.hasAlarms
                Text { text: "⚠"; color: "#E74C3C"; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                Text { text: dashboard.activeWarnings.length + " ALARM" + (dashboard.activeWarnings.length !== 1 ? "S" : ""); color: "#FF8080"; font.pixelSize: 11; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // 2. MIRROR SECTION
    // ═══════════════════════════════════════════════════════════════════════════
    Item {
        id: mirrorContainer
        anchors.top: modeHeader.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        height: root.mirrorCollapsed ? root._mirrorSmallH : root._mirrorFullH
        clip: true
        Behavior on height { NumberAnimation { duration: 280; easing.type: Easing.OutCubic } }

        // Left panel — Alarms + Quick Actions
        Rectangle {
            id: leftPanelRect
            width: root._leftPanelW
            anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.left: parent.left
            color: "#0d1017"; clip: true

            Loader {
                anchors.fill: parent
                source: "LeftPanel.qml"
                onLoaded: if (item) item.win = root
            }
        }

        // Gradient divider
        Rectangle {
            anchors.left: leftPanelRect.right
            anchors.top: parent.top; anchors.bottom: parent.bottom
            width: 2
            gradient: Gradient {
                GradientStop { position: 0.00; color: "transparent" }
                GradientStop { position: 0.18; color: "#152030" }
                GradientStop { position: 0.50; color: "#1e3a55" }
                GradientStop { position: 0.82; color: "#152030" }
                GradientStop { position: 1.00; color: "transparent" }
            }
        }

        // Centre: Driver dash mirror — true 1:1 clone via shared DashContent component
        Item {
            id: mirrorInner
            width: 1280; height: 400
            transformOrigin: Item.TopLeft
            scale: root._mirrorXScale
            x: root.width - root._rightPanelW - root._divW - root._scaledMirrorW

            Loader {
                anchors.fill: parent
                // Only instantiate the 1:1 dash clone while the admin window is actually
                // shown (single-screen cars never show it — the copy would just burn CPU
                // and double every QML log line). It's a mirror: it must not report
                // layout/menu state to the pit wall — the driver's instance does that.
                active: root.visible
                source: "../car/DashContent.qml"
                onLoaded: item.mirrorInstance = true
            }
        }

        // Right divider
        Rectangle {
            anchors.right: rightPanel.left
            anchors.top: parent.top; anchors.bottom: parent.bottom
            width: 1; color: "#222"
        }

        // Right panel: controls
        Rectangle {
            id: rightPanel
            width: root._rightPanelW
            anchors.top: parent.top; anchors.bottom: parent.bottom; anchors.right: parent.right
            color: "#0d1017"

            Column {
                anchors.centerIn: parent; spacing: 10

                Rectangle {
                    width: 130; height: 28; radius: 8
                    color: root.mirrorCollapsed ? "#152030" : "#161e2a"
                    border.color: root.mirrorCollapsed ? "#29ABE2" : "#2a3347"; border.width: 1
                    anchors.horizontalCenter: parent.horizontalCenter
                    Text { anchors.centerIn: parent; text: root.mirrorCollapsed ? "▼ MIRROR" : "▲ MIRROR"; color: root.mirrorCollapsed ? "#29ABE2" : "#6a7a8a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.mirrorCollapsed = !root.mirrorCollapsed }
                }

                Rectangle {
                    width: 130; height: 28; radius: 8
                    color: root.isDriving() ? "#1e1015" : "#0f1a10"
                    border.color: root.isDriving() ? "#E74C3C" : "#2ECC71"; border.width: 1
                    anchors.horizontalCenter: parent.horizontalCenter
                    Text { anchors.centerIn: parent; text: root.isDriving() ? "→ PIT" : "→ DRIVING"; color: root.isDriving() ? "#E74C3C" : "#2ECC71"; font.pixelSize: 10; font.bold: true; font.letterSpacing: 1 }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: if (root.hasAdmin()) admin.toggleMode() }
                }

                Rectangle { width: 130; height: 1; color: "#1e2535"; anchors.horizontalCenter: parent.horizontalCenter }

                Text { text: "REMOTE"; color: "#2a3a4a"; font.pixelSize: 8; font.letterSpacing: 1; font.bold: true; anchors.horizontalCenter: parent.horizontalCenter }

                Grid {
                    columns: 3; spacing: 4; anchors.horizontalCenter: parent.horizontalCenter
                    Item { width: 38; height: 38 }
                    ABtn { label: "▲"; width: 38; height: 38; onClicked: dashboard.handle_button("Up") }
                    Item { width: 38; height: 38 }
                    ABtn { label: "◄"; width: 38; height: 38; onClicked: dashboard.handle_button("Left") }
                    ABtn { label: "·"; width: 38; height: 38; onClicked: dashboard.handle_button("OK") }
                    ABtn { label: "►"; width: 38; height: 38; onClicked: dashboard.handle_button("Right") }
                    Item { width: 38; height: 38 }
                    ABtn { label: "▼"; width: 38; height: 38; onClicked: dashboard.handle_button("Down") }
                    Item { width: 38; height: 38 }
                }

                Row {
                    spacing: 4; anchors.horizontalCenter: parent.horizontalCenter
                    ABtn { label: "OK";   width: 44; height: 30; btnColor: "#0f2010"; onClicked: dashboard.handle_button("OK") }
                    ABtn { label: "✕";    width: 44; height: 30; btnColor: "#20100f"; onClicked: dashboard.handle_button("Cancel") }
                    ABtn { label: "Menu"; width: 38; height: 30; onClicked: dashboard.handle_button("Menu") }
                }

                Rectangle { width: 130; height: 1; color: "#1e2535"; anchors.horizontalCenter: parent.horizontalCenter }

                Rectangle {
                    id: endSessionBtn
                    width: 130; height: 30; radius: 8
                    color: _esMa.containsMouse ? "#2a1010" : "#1a0a0a"
                    border.color: "#7a1515"; border.width: 1
                    anchors.horizontalCenter: parent.horizontalCenter
                    Text { anchors.centerIn: parent; text: "END SESSION"; color: "#cc3333"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1 }
                    MouseArea { id: _esMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: endSessionConfirm.visible = true }
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // 3. TAB BAR
    // ═══════════════════════════════════════════════════════════════════════════
    Rectangle {
        id: tabBar
        anchors.top: mirrorContainer.bottom
        anchors.left: parent.left; anchors.right: parent.right
        height: 50; color: "#0d1017"

        // Top separator
        Rectangle { anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: "#1e2535" }
        // Bottom separator
        Rectangle { anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: "#1e2535" }

        Row {
            anchors.fill: parent; spacing: 0
            Repeater {
                model: root.tabLabels
                Item {
                    required property int index
                    required property string modelData

                    property bool isActive: root.activeTab === index
                    property bool hovered: _tma.containsMouse

                    width: tabBar.width / root.tabLabels.length
                    height: tabBar.height

                    // Active tab filled background pill
                    Rectangle {
                        anchors.fill: parent
                        anchors.topMargin: 6; anchors.bottomMargin: 6
                        anchors.leftMargin: 3; anchors.rightMargin: 3
                        radius: 8
                        color: isActive ? "#162030" : (hovered ? "#131a25" : "transparent")
                        border.color: isActive ? "#29ABE2" : "transparent"
                        border.width: 1
                        Behavior on color { ColorAnimation { duration: 100 } }

                        // Cyan glow stripe at top of active pill
                        Rectangle {
                            visible: isActive
                            anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
                            anchors.leftMargin: 20; anchors.rightMargin: 20
                            height: 2; radius: 1
                            color: "#29ABE2"
                            opacity: 0.9
                        }

                        Text {
                            anchors.centerIn: parent
                            text: parent.parent.modelData
                            color: isActive ? "#29ABE2" : (hovered ? "#ccd6e0" : "#6a7a8a")
                            font.pixelSize: 12
                            font.bold: isActive
                            font.letterSpacing: isActive ? 0.8 : 0
                            Behavior on color { ColorAnimation { duration: 100 } }
                        }
                    }

                    // Subtle separator line between tabs
                    Rectangle {
                        visible: index > 0 && !isActive && root.activeTab !== index - 1
                        anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                        width: 1; height: 20
                        color: "#1e2535"
                    }

                    MouseArea {
                        id: _tma
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: root.activeTab = index
                    }
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // 4. TAB CONTENT
    // ═══════════════════════════════════════════════════════════════════════════
    Item {
        id: tabContent
        anchors.top: tabBar.bottom
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom

        Loader {
            anchors.fill: parent; active: true; visible: root.activeTab === 0
            source: "tabs/OverviewTab.qml"
            onLoaded: if (item) item.win = root
        }
        Loader {
            anchors.fill: parent; active: true; visible: root.activeTab === 1
            source: "tabs/CommunicationTab.qml"
            onLoaded: if (item) item.win = root
        }
        Loader {
            anchors.fill: parent; active: true; visible: root.activeTab === 2
            source: "tabs/PitTab.qml"
            onLoaded: if (item) item.win = root
        }
        Loader {
            anchors.fill: parent; active: true; visible: root.activeTab === 3
            source: "tabs/TeamTab.qml"
            onLoaded: if (item) item.win = root
        }
        Loader {
            anchors.fill: parent; active: true; visible: root.activeTab === 4
            source: "tabs/RaceTab.qml"
            onLoaded: if (item) item.win = root
        }
        Loader {
            anchors.fill: parent; active: true; visible: root.activeTab === 5
            source: "tabs/AnalyticsTab.qml"
            onLoaded: if (item) item.win = root
        }
        Loader {
            anchors.fill: parent; active: true; visible: root.activeTab === 6
            source: "tabs/SettingsTab.qml"
            onLoaded: if (item) item.win = root
        }
        Loader {
            anchors.fill: parent; active: true; visible: root.activeTab === 7
            source: "tabs/DiagTab.qml"
            onLoaded: if (item) item.win = root
        }
        Loader {
            anchors.fill: parent; active: root.activeTab === 8; visible: root.activeTab === 8
            source: active ? "tabs/GpsTab.qml" : ""
            onLoaded: if (item) item.win = root
        }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // ADMIN ALARM NOTIFICATION OVERLAY
    // ═══════════════════════════════════════════════════════════════════════════
    Rectangle {
        id: adminAlarmNotification
        anchors.fill: parent
        visible: root._pendingAdminAlarm !== null
        z: 9990; color: "#cc0a0a0a"

        Rectangle {
            anchors.centerIn: parent
            width: 480; height: 240; radius: 10
            color: "#0e0e0e"; border.color: "#E74C3C"; border.width: 2

            SequentialAnimation on border.color {
                running: adminAlarmNotification.visible; loops: Animation.Infinite
                ColorAnimation { to: "#E74C3C"; duration: 500 }
                ColorAnimation { to: "#6a0a0a"; duration: 500 }
            }

            Column {
                anchors.centerIn: parent; spacing: 16

                Row {
                    anchors.horizontalCenter: parent.horizontalCenter; spacing: 10
                    Text { text: "⚠"; color: "#E74C3C"; font.pixelSize: 28; anchors.verticalCenter: parent.verticalCenter }
                    Text { text: "ALARM"; color: "#E74C3C"; font.pixelSize: 22; font.bold: true; font.letterSpacing: 6; anchors.verticalCenter: parent.verticalCenter }
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: root._pendingAdminAlarm ? root._pendingAdminAlarm.name : ""
                    color: "#FF8080"; font.pixelSize: 16; font.bold: true; font.letterSpacing: 2
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter; spacing: 8
                    Text {
                        text: root._pendingAdminAlarm ? (root._pendingAdminAlarm.offline ? "OFFLINE" : root._pendingAdminAlarm.value.toFixed(1)) : ""
                        color: "#E74C3C"; font.pixelSize: 28; font.bold: true; font.family: "monospace"
                    }
                    Text {
                        visible: root._pendingAdminAlarm && !root._pendingAdminAlarm.offline
                        text: root._pendingAdminAlarm ? ("(limit " + root._pendingAdminAlarm.alarm + ")") : ""
                        color: "#555"; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter
                    }
                }
                Rectangle {
                    width: 160; height: 46; radius: 7; anchors.horizontalCenter: parent.horizontalCenter
                    color: _ackMa.containsMouse ? "#2a5a2a" : "#1a4a1a"; border.color: "#2ECC71"; border.width: 2
                    Text { anchors.centerIn: parent; text: "OK"; color: "#2ECC71"; font.pixelSize: 18; font.bold: true; font.letterSpacing: 4 }
                    MouseArea {
                        id: _ackMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (root._pendingAdminAlarm) {
                                var copy = Object.assign({}, root._adminAckedAlarmKeys)
                                copy[root._pendingAdminAlarm.name] = true
                                root._adminAckedAlarmKeys = copy
                                root._pendingAdminAlarm = null
                            }
                        }
                    }
                }
            }
        }
    }

    // Catch-all dismiss layer for header menu popup
    MouseArea {
        anchors.fill: parent
        z: 9991
        enabled: headerMenuPopup.visible
        onClicked: headerMenuPopup.visible = false
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // HEADER MENU POPUP
    // ═══════════════════════════════════════════════════════════════════════════
    Rectangle {
        id: headerMenuPopup
        visible: false
        z: 9992

        // Position: top-right, just below the header button
        anchors.right: parent.right; anchors.rightMargin: 8
        anchors.top: parent.top; anchors.topMargin: 40   // below 36px header

        width: 220
        height: menuCol.implicitHeight + 16
        radius: 10
        color: "#161d28"
        border.color: "#29ABE2"; border.width: 1

        // Absorb clicks inside the popup
        MouseArea {
            anchors.fill: parent
            onClicked: {} // prevent propagation
        }

        Column {
            id: menuCol
            anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
            anchors.margins: 8
            spacing: 4
            topPadding: 4; bottomPadding: 4

            // Section label
            Text {
                text: "SYSTEM"
                color: "#3a4a5a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
                leftPadding: 8; topPadding: 4; bottomPadding: 2
            }

            // Restart App
            Rectangle {
                width: parent.width; height: 40; radius: 8
                color: _rMa.containsMouse ? "#1e2f45" : "transparent"
                border.color: _rMa.containsMouse ? "#29ABE2" : "transparent"; border.width: 1

                Row {
                    anchors.fill: parent; anchors.leftMargin: 12; spacing: 10
                    Text { text: "↺"; color: "#29ABE2"; font.pixelSize: 16; anchors.verticalCenter: parent.verticalCenter }
                    Column {
                        anchors.verticalCenter: parent.verticalCenter; spacing: 1
                        Text { text: "Restart App"; color: "#ccd6e0"; font.pixelSize: 13; font.bold: true }
                        Text { text: "Restarts both dash and admin"; color: "#4a5a6a"; font.pixelSize: 10 }
                    }
                }
                MouseArea {
                    id: _rMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { headerMenuPopup.visible = false; restartConfirm.visible = true }
                }
            }

            Rectangle { width: parent.width - 16; height: 1; color: "#1e2535"; anchors.horizontalCenter: parent.horizontalCenter }

            // End Session (shortcut)
            Rectangle {
                width: parent.width; height: 40; radius: 8
                color: _esMa2.containsMouse ? "#2a1515" : "transparent"
                border.color: _esMa2.containsMouse ? "#E74C3C" : "transparent"; border.width: 1

                Row {
                    anchors.fill: parent; anchors.leftMargin: 12; spacing: 10
                    Text { text: "■"; color: "#E74C3C"; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                    Column {
                        anchors.verticalCenter: parent.verticalCenter; spacing: 1
                        Text { text: "End Session"; color: "#cc3333"; font.pixelSize: 13; font.bold: true }
                        Text { text: "Save timers and quit"; color: "#4a2525"; font.pixelSize: 10 }
                    }
                }
                MouseArea {
                    id: _esMa2; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { headerMenuPopup.visible = false; endSessionConfirm.visible = true }
                }
            }
        }
    }

    // ── Restart confirmation dialog ──────────────────────────────────────────
    Rectangle {
        id: restartConfirm
        anchors.fill: parent
        visible: false
        z: 9996
        color: "#aa000000"

        Rectangle {
            anchors.centerIn: parent
            width: 360; height: 170; radius: 12
            color: "#161d28"; border.color: "#29ABE2"; border.width: 1

            Column {
                anchors.centerIn: parent; spacing: 16

                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "RESTART APP?"
                    color: "#29ABE2"; font.pixelSize: 17; font.bold: true; font.letterSpacing: 2
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Both windows will restart immediately."
                    color: "#4a5a6a"; font.pixelSize: 11
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter; spacing: 12

                    Rectangle {
                        width: 140; height: 38; radius: 8
                        color: _rcMa.containsMouse ? "#1e3a52" : "#152030"
                        border.color: "#29ABE2"; border.width: 1
                        Text { anchors.centerIn: parent; text: "RESTART"; color: "#29ABE2"; font.pixelSize: 12; font.bold: true; font.letterSpacing: 1 }
                        MouseArea { id: _rcMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: dashboard.restartApp() }
                    }

                    Rectangle {
                        width: 100; height: 38; radius: 8
                        color: _rcCMa.containsMouse ? "#1e2535" : "#161e2a"
                        border.color: "#2a3347"; border.width: 1
                        Text { anchors.centerIn: parent; text: "CANCEL"; color: "#6a7a8a"; font.pixelSize: 12; font.bold: true }
                        MouseArea { id: _rcCMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: restartConfirm.visible = false }
                    }
                }
            }
        }
    }

    // ═══════════════════════════════════════════════════════════════════════════
    // END SESSION CONFIRMATION OVERLAY
    // ═══════════════════════════════════════════════════════════════════════════
    Rectangle {
        id: endSessionConfirm
        anchors.fill: parent
        visible: false
        z: 9995
        color: "#cc000000"

        Rectangle {
            anchors.centerIn: parent
            width: 360; height: 180; radius: 10
            color: "#0e0e0e"; border.color: "#8B0000"; border.width: 2

            Column {
                anchors.centerIn: parent; spacing: 18

                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "END SESSION?"
                    color: "#cc3333"; font.pixelSize: 18; font.bold: true; font.letterSpacing: 3
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: "Timers will be saved and the app will close."
                    color: "#555"; font.pixelSize: 11
                }

                Row {
                    anchors.horizontalCenter: parent.horizontalCenter; spacing: 12

                    Rectangle {
                        width: 130; height: 38; radius: 6
                        color: _confMa.containsMouse ? "#3a0808" : "#220808"
                        border.color: "#cc3333"; border.width: 2
                        Text { anchors.centerIn: parent; text: "END SESSION"; color: "#cc3333"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 1 }
                        MouseArea { id: _confMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (root.hasAdmin()) admin.completeSession() }
                    }

                    Rectangle {
                        width: 100; height: 38; radius: 6
                        color: _canMa.containsMouse ? "#1e1e1e" : "#141414"
                        border.color: "#444"; border.width: 1
                        Text { anchors.centerIn: parent; text: "CANCEL"; color: "#777"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 1 }
                        MouseArea { id: _canMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: endSessionConfirm.visible = false }
                    }
                }
            }
        }
    }

    // Sensor value refresh timer
    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: {
            var v = dashboard.getSensorValues()
            if (v && v.length > 0) cachedSensorValues = v
        }
    }

    // Re-check every 5 s while alarms are active but no dialog is showing,
    // so the big notification reappears once the 60 s cooldown expires.
    Timer {
        interval: 5000
        running: dashboard.hasAlarms && root._pendingAdminAlarm === null
        repeat: true
        onTriggered: root._checkNewAlarms()
    }

    Component.onCompleted: {
        root.cachedSensorValues = dashboard.getSensorValues()
    }
}
