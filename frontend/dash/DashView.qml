import QtQuick 6.8
import QtQuick.Controls 6.8

Item {
    id: root

    property bool dashReady: (typeof dash !== "undefined")
    // The Wi-Fi and link dots (ConnectivityViewModel); the render tools run without it.
    readonly property var conn: (typeof connectivity !== "undefined") ? connectivity : null

    // ── Alarm notification cooldown ──────────────────────────────────────────
    // After a sensor alarm clears, a 60-second window suppresses the slide-in
    // notification bar if the same alarm immediately re-fires.  The red glow
    // frame and badge strip still show — only the intrusive bar is hidden.
    property var  _alarmCooldowns:    ({})   // sensorName → expiry ms
    property var  _prevWarningNames:  ({})   // set of names currently active
    property bool _notifSuppressed:   false

    function _updateNotifSuppression() {
        var warnings = alerts.activeWarnings
        if (!warnings || warnings.length === 0) { root._notifSuppressed = false; return }
        var now = Date.now()
        for (var i = 0; i < warnings.length; i++) {
            var expiry = root._alarmCooldowns[warnings[i].name]
            if (!expiry || now >= expiry) { root._notifSuppressed = false; return }
        }
        root._notifSuppressed = true
    }

    //----------------------------------------
    // Edge alarm glows (Tesla-style ambient)
    //----------------------------------------
    property color _alarmEdgeColor: alerts.hasAlarms ? "#E74C3C"
                                  : alerts.isWarningActive ? "#F39C12"
                                  : "transparent"

    // Left edge glow
    Rectangle {
        id: edgeGlowLeft
        anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
        width: 28; z: 200
        opacity: 0
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: root._alarmEdgeColor }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }

    // Right edge glow
    Rectangle {
        id: edgeGlowRight
        anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
        width: 28; z: 200
        opacity: 0
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 1.0; color: root._alarmEdgeColor }
        }
    }

    // Top edge glow
    Rectangle {
        id: edgeGlowTop
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        height: 18; z: 200
        opacity: 0
        gradient: Gradient {
            GradientStop { position: 0.0; color: root._alarmEdgeColor }
            GradientStop { position: 1.0; color: "transparent" }
        }
    }

    // Bottom edge glow
    Rectangle {
        id: edgeGlowBottom
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        height: 14; z: 200
        opacity: 0
        gradient: Gradient {
            GradientStop { position: 0.0; color: "transparent" }
            GradientStop { position: 1.0; color: root._alarmEdgeColor }
        }
    }

    // Pulse animation for all edge glows
    SequentialAnimation {
        id: edgePulse
        running: alerts.hasAlarms || alerts.isWarningActive
        loops: Animation.Infinite
        NumberAnimation {
            targets: [edgeGlowLeft, edgeGlowRight, edgeGlowTop, edgeGlowBottom]
            property: "opacity"; to: 0.75; duration: 700; easing.type: Easing.InOutSine
        }
        NumberAnimation {
            targets: [edgeGlowLeft, edgeGlowRight, edgeGlowTop, edgeGlowBottom]
            property: "opacity"; to: 0.15; duration: 700; easing.type: Easing.InOutSine
        }
    }
    NumberAnimation {
        targets: [edgeGlowLeft, edgeGlowRight, edgeGlowTop, edgeGlowBottom]
        property: "opacity"; to: 0; duration: 500
        running: !alerts.hasAlarms && !alerts.isWarningActive
    }

    // ── Left alarm badge strip (warning icons like Tesla left column) ─────────
    Column {
        id: alarmBadgeLeft
        anchors.left: parent.left; anchors.leftMargin: 5
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4
        z: 201

        Repeater {
            model: alerts.activeWarnings
            delegate: Rectangle {
                required property var modelData
                width: 52; height: 18; radius: 9
                color: modelData.type === "CRITICAL_ALARM" ? "#2a0505" : "#2a1800"
                border.color: modelData.type === "CRITICAL_ALARM" ? "#E74C3C" : "#F39C12"
                border.width: 1

                Text {
                    anchors.centerIn: parent
                    text: modelData.name.length > 6
                          ? modelData.name.substring(0, 6) : modelData.name
                    color: modelData.type === "CRITICAL_ALARM" ? "#E74C3C" : "#F39C12"
                    font.pixelSize: 7; font.bold: true; font.letterSpacing: 0.5
                }
            }
        }
    }

    //----------------------------------------
    // Status bar — top right
    //----------------------------------------
    Row {
        id: statusBar
        anchors.top: parent.top
        anchors.right: parent.right
        anchors.topMargin: 6
        anchors.rightMargin: 10
        spacing: 8
        z: 50

        Row {
            spacing: 1
            anchors.bottom: parent.bottom
            Repeater {
                model: 4
                Rectangle {
                    required property int index
                    width: 4
                    height: 5 + index * 4
                    radius: 1
                    color: index < (root.conn ? root.conn.signalStrength : 0) ? "#FFFFFF" : "#333"
                    anchors.bottom: parent.bottom
                }
            }
        }

        Rectangle {
            width: 8; height: 8; radius: 4
            color: (root.conn && root.conn.serverConnected) ? "#2ECC71" : "#E74C3C"
            anchors.verticalCenter: parent.verticalCenter
        }
    }

    //----------------------------------------
    // Three gauge slots (GaugeSlot.qml): the module each shows is
    // dash.sectionModuleIds; a change slides the new module in.
    //----------------------------------------
    Row {
        id: slotRow
        objectName: "slotRow"
        anchors.fill: parent
        spacing: 5

        Repeater {
            id: slots
            model: 3
            delegate: GaugeSlot {
                required property int index
                slotIndex: index
                width: slotRow.width / 3 - 5
                height: slotRow.height
            }
        }
    }

    property var _shown: [-1, -1, -1]      // module id per slot, as last applied

    function moduleFile(id) {
        var reg = dash.moduleRegistry
        for (var i = 0; i < reg.length; i++)
            if (reg[i].id === id) return reg[i].file
        return reg.length > 0 ? reg[0].file : ""
    }

    function applySelection() {
        if (!dashReady) return
        var ids = dash.sectionModuleIds
        var order = dash.cycleOrder
        var n = order.length
        if (!ids || ids.length < 3) return
        for (var i = 0; i < 3; i++) {
            var slot = slots.itemAt(i)
            if (!slot) continue
            var src = moduleFile(ids[i])
            if (_shown[i] < 0) {
                slot.load(src, ids[i])
            } else if (_shown[i] !== ids[i]) {
                var diff = ((order.indexOf(ids[i]) - order.indexOf(_shown[i])) + n) % n
                slot.show(src, ids[i], diff > n / 2)
            }
        }
        _shown = [ids[0], ids[1], ids[2]]
    }

    Component.onCompleted: applySelection()

    //----------------------------------------
    // Notification bar — slides in from top
    //----------------------------------------
    Rectangle {
        id: notificationBar
        anchors.left: parent.left; anchors.right: parent.right
        anchors.leftMargin: 80; anchors.rightMargin: 80
        height: 44; radius: 22
        y: (alerts.isWarningActive && !root._notifSuppressed) ? 6 : -50
        z: 300
        clip: false

        property bool _isAlarmBar: {
            var w = notificationBar.w
            return w && w.type === "CRITICAL_ALARM"
        }
        color: _isAlarmBar ? "#1a0505" : "#1a0d00"

        // Subtle glow border
        border.color: _isAlarmBar ? "#E74C3C" : "#F39C12"
        border.width: 1

        Behavior on y {
            NumberAnimation { duration: 280; easing.type: Easing.OutBack; easing.overshoot: 0.5 }
        }

        property int alarmIndex: 0

        Timer {
            running: alerts.isWarningActive && alerts.activeWarnings.length > 1
            interval: 2500; repeat: true
            onTriggered: notificationBar.alarmIndex =
                (notificationBar.alarmIndex + 1) % alerts.activeWarnings.length
        }

        Connections {
            target: alerts
            function onWarningStatusChanged() {
                if (!alerts.isWarningActive) notificationBar.alarmIndex = 0
            }
        }

        property var w: (alerts.activeWarnings.length > notificationBar.alarmIndex)
                        ? alerts.activeWarnings[notificationBar.alarmIndex] : null

        Row {
            anchors.centerIn: parent
            spacing: 14

            // Icon dot
            Rectangle {
                width: 8; height: 8; radius: 4
                color: notificationBar._isAlarmBar ? "#E74C3C" : "#F39C12"
                anchors.verticalCenter: parent.verticalCenter
                SequentialAnimation on opacity {
                    running: alerts.isWarningActive; loops: Animation.Infinite
                    NumberAnimation { to: 1.0; duration: 400 }
                    NumberAnimation { to: 0.2; duration: 400 }
                }
            }

            Text {
                text: notificationBar.w ? notificationBar.w.name.toUpperCase() : ""
                color: "#6a8090"
                font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                anchors.verticalCenter: parent.verticalCenter
            }

            Text {
                text: {
                    if (!notificationBar.w) return ""
                    if (notificationBar.w.offline) return "OFFLINE"
                    return notificationBar.w.value.toFixed(1)
                }
                color: notificationBar._isAlarmBar ? "#E74C3C" : "#F39C12"
                font.pixelSize: 22; font.bold: true
                font.family: "AspireSCBlackOblique-Regular"
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    //----------------------------------------
    // Acknowledged-alarm badge strip — bottom, pill-style
    //----------------------------------------
    Row {
        id: alarmBadgeStrip
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        spacing: 6
        y: alerts.hasAcknowledgedAlarms ? 0 : parent.height
        z: 298

        Behavior on anchors.bottomMargin { NumberAnimation { duration: 250; easing.type: Easing.OutCubic } }

        Repeater {
            model: alerts.activeWarnings
            delegate: Rectangle {
                required property var modelData
                height: 16; width: badgeTxt.implicitWidth + 16; radius: 8
                color: "#1a0505"
                border.color: "#E74C3C"; border.width: 1
                anchors.verticalCenter: parent.verticalCenter

                Text {
                    id: badgeTxt
                    anchors.centerIn: parent
                    text: "⚠ " + modelData.name
                    color: "#E74C3C"; font.pixelSize: 7; font.bold: true
                }
            }
        }
    }

    //----------------------------------------
    // Flag overlay (z=299)
    //----------------------------------------
    Rectangle {
        id: flagOverlay
        anchors.fill: parent
        z: 299
        // ALL overlays render full-screen — race flags AND messages (pit calls,
        // free text like "BOX IN 3 LAPS"). Messages show their content as the
        // headline (no "FLAG" wording); only true race flags say "<X> FLAG".
        visible: alerts.hasFlagOverlay

        property var    flag:     alerts.activeFlagOverlay
        property string flagType: (flag && flag.flag_type) ? flag.flag_type : ""

        // True race flags get the "<COLOR> FLAG" headline; everything else
        // (pit / info / free-text messages) shows its message content instead.
        property bool isRaceFlag: ["green", "yellow", "red", "blue", "safety", "checkered"]
                                  .indexOf(flagType) >= 0

        function headlineText() {
            if (flagType === "checkered") return "FINISH"
            if (isRaceFlag) return flagType.toUpperCase() + " FLAG"
            var m = (flag && flag.message) ? String(flag.message) : ""
            if (m.length > 0) return m.toUpperCase()
            return flagType === "pit" ? "BOX NOW" : flagType.toUpperCase()
        }

        property real countdown: {
            if (!flag || !flag.expires_at) return 0
            return Math.max(0, flag.expires_at - Date.now() / 1000)
        }

        function bgColor(f) {
            switch (f) {
                case "safety":    return "#FFF200"
                case "yellow":    return "#FFD700"
                case "green":     return "#1A6B35"
                case "red":       return "#B03020"
                case "blue":      return "#1A4A80"
                case "checkered": return "#111111"
                case "pit":       return "#7A3008"
                case "info":      return "#1A2744"
                default:          return "#1A1A2E"
            }
        }
        function fgColor(f) {
            return (f === "yellow" || f === "safety") ? "#111111" : "#FFFFFF"
        }

        color: flagOverlay.bgColor(flagOverlay.flagType)

        // Chequered pattern canvas
        Canvas {
            id: chqCanvas
            anchors.fill: parent
            visible: flagOverlay.flagType === "checkered"

            property real slideX: 0

            SequentialAnimation on slideX {
                running: chqCanvas.visible
                loops: Animation.Infinite
                NumberAnimation { from: 0; to: 1; duration: 480; easing.type: Easing.Linear }
            }
            onSlideXChanged: requestPaint()

            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)
                var sq = 46
                var cols = Math.ceil(width  / sq) + 2
                var rows = Math.ceil(height / sq) + 1
                for (var r = 0; r < rows; r++) {
                    for (var c = 0; c < cols; c++) {
                        ctx.fillStyle = (r + c) % 2 === 0 ? "#FFFFFF" : "#111111"
                        ctx.fillRect((c - 1) * sq + (slideX * sq), r * sq, sq, sq)
                    }
                }
            }
        }

        // Finish flash
        Rectangle {
            anchors.fill: parent
            visible: flagOverlay.flagType === "checkered"
            color: "#FFFFFF"; opacity: 0
            SequentialAnimation on opacity {
                running: parent.visible; loops: Animation.Infinite
                NumberAnimation { to: 0.45; duration: 160 }
                NumberAnimation { to: 0;    duration: 600 }
                PauseAnimation  { duration: 1400 }
            }
        }

        // Left pulsing accent bar
        Rectangle {
            anchors.left: parent.left
            anchors.top: parent.top; anchors.bottom: parent.bottom
            width: 7
            color: flagOverlay.fgColor(flagOverlay.flagType)
            visible: flagOverlay.flagType !== "checkered"
            SequentialAnimation on opacity {
                running: flagOverlay.visible && flagOverlay.flagType !== "checkered"
                loops: Animation.Infinite
                NumberAnimation { to: 1.0;  duration: 550 }
                NumberAnimation { to: 0.25; duration: 550 }
            }
        }

        // Right pulsing accent bar (offset phase)
        Rectangle {
            anchors.right: parent.right
            anchors.top: parent.top; anchors.bottom: parent.bottom
            width: 7
            color: flagOverlay.fgColor(flagOverlay.flagType)
            visible: flagOverlay.flagType !== "checkered"
            SequentialAnimation on opacity {
                running: flagOverlay.visible && flagOverlay.flagType !== "checkered"
                loops: Animation.Infinite
                PauseAnimation  { duration: 550 }
                NumberAnimation { to: 1.0;  duration: 550 }
                NumberAnimation { to: 0.25; duration: 550 }
            }
        }

        // Center content
        Column {
            anchors.centerIn: parent
            spacing: 12

            Text {
                id: flagLabel
                text: flagOverlay.headlineText()
                color: flagOverlay.fgColor(flagOverlay.flagType)
                font.pixelSize: flagOverlay.flagType === "checkered" ? 68
                                : flagOverlay.isRaceFlag ? 38 : 54
                font.bold: true
                font.letterSpacing: flagOverlay.flagType === "checkered" ? 14
                                    : flagOverlay.isRaceFlag ? 9 : 3
                style: flagOverlay.flagType === "checkered" ? Text.Outline : Text.Normal
                styleColor: "#000000"
                horizontalAlignment: Text.AlignHCenter
                anchors.horizontalCenter: parent.horizontalCenter
                // Messages can be long ("BOX IN 3 LAPS") — wrap and shrink to fit.
                width: flagOverlay.isRaceFlag ? implicitWidth : (flagOverlay.width - 90)
                wrapMode: Text.WordWrap
                maximumLineCount: 2
                fontSizeMode: Text.Fit
                minimumPixelSize: 24

                SequentialAnimation on scale {
                    running: flagOverlay.visible && flagOverlay.flagType === "checkered"
                    loops: Animation.Infinite
                    NumberAnimation { to: 1.06; duration: 650; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0.94; duration: 650; easing.type: Easing.InOutSine }
                }
            }

            Text {
                // Only race flags show a separate message line; message-type
                // overlays already display their text as the headline above.
                visible: flagOverlay.isRaceFlag && flagOverlay.flagType !== "checkered" &&
                         !!(flagOverlay.flag && flagOverlay.flag.message &&
                            flagOverlay.flag.message.length > 0)
                text: (flagOverlay.flag && flagOverlay.flag.message) ? flagOverlay.flag.message : ""
                color: flagOverlay.fgColor(flagOverlay.flagType)
                opacity: 0.88; font.pixelSize: 16; font.letterSpacing: 2
                horizontalAlignment: Text.AlignHCenter
                anchors.horizontalCenter: parent.horizontalCenter
            }

            Item {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 380; height: 6
                visible: flagOverlay.flagType !== "checkered"

                Rectangle {
                    anchors.fill: parent; radius: 3
                    color: Qt.rgba(0, 0, 0, 0.30)
                }
                Rectangle {
                    anchors.left: parent.left
                    anchors.top: parent.top; anchors.bottom: parent.bottom
                    radius: 3
                    width: parent.width * Math.min(1, Math.max(0, flagOverlay.countdown / 60.0))
                    color: flagOverlay.fgColor(flagOverlay.flagType); opacity: 0.9
                    Behavior on width { NumberAnimation { duration: 950 } }
                }
            }

            Item { width: 1; height: 2 }

            Rectangle {
                id: flagAckBtn
                anchors.horizontalCenter: parent.horizontalCenter
                width: 258; height: 46; radius: 23
                color: Qt.rgba(0, 0, 0, 0.28)
                border.color: flagOverlay.fgColor(flagOverlay.flagType); border.width: 2

                SequentialAnimation on opacity {
                    running: flagOverlay.visible; loops: Animation.Infinite
                    NumberAnimation { to: 1.0;  duration: 700; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 0.45; duration: 700; easing.type: Easing.InOutSine }
                }

                Text {
                    anchors.centerIn: parent
                    text: "✓  ACKNOWLEDGE"
                    color: flagOverlay.fgColor(flagOverlay.flagType)
                    font.pixelSize: 13; font.bold: true; font.letterSpacing: 3
                }

                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        var f = alerts.activeFlagOverlay
                        if (f && f.id) alerts.acknowledge_flag(f.id)
                    }
                }
            }
        }
    }

    //----------------------------------------
    // Custom message bar (top strip, z=299)
    // Shown for free-text "info" messages only, so it doesn't cover the
    // sensor modules the way a full-screen flag does.
    //----------------------------------------
    Rectangle {
        id: infoBar
        anchors.top: parent.top
        anchors.left: parent.left
        anchors.right: parent.right
        height: 54
        z: 299
        // Superseded: "info"/free-text messages now render full-screen via
        // flagOverlay (as the headline). Kept disabled to preserve layout history.
        visible: false

        property var flag: alerts.activeFlagOverlay

        color: "#1A2744"

        // Bottom accent line
        Rectangle {
            anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right
            height: 2; color: "#3E5C8A"
        }

        // Left pulsing accent
        Rectangle {
            anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
            width: 6; color: "#7FA8E0"
            SequentialAnimation on opacity {
                running: infoBar.visible; loops: Animation.Infinite
                NumberAnimation { to: 1.0;  duration: 650; easing.type: Easing.InOutSine }
                NumberAnimation { to: 0.25; duration: 650; easing.type: Easing.InOutSine }
            }
        }

        Row {
            anchors.left: parent.left; anchors.leftMargin: 18
            anchors.right: infoOkBtn.left; anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            spacing: 12

            Text {
                text: "ⓘ"   // ⓘ
                color: "#7FA8E0"; font.pixelSize: 26; font.bold: true
                anchors.verticalCenter: parent.verticalCenter
            }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                spacing: 1
                width: parent.width - 50
                Text {
                    text: "MESSAGE"
                    color: "#5E7BA8"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
                }
                Text {
                    text: (infoBar.flag && infoBar.flag.message && infoBar.flag.message.length > 0)
                          ? infoBar.flag.message : "INFO"
                    color: "#FFFFFF"; font.pixelSize: 19; font.bold: true
                    width: parent.width; elide: Text.ElideRight
                }
            }
        }

        // Acknowledge / dismiss
        Rectangle {
            id: infoOkBtn
            anchors.right: parent.right; anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            width: 92; height: 36; radius: 18
            color: Qt.rgba(1, 1, 1, 0.10)
            border.color: "#7FA8E0"; border.width: 1
            Text {
                anchors.centerIn: parent
                text: "✓ OK"
                color: "#FFFFFF"; font.pixelSize: 14; font.bold: true; font.letterSpacing: 2
            }
            MouseArea {
                anchors.fill: parent
                onClicked: {
                    var f = alerts.activeFlagOverlay
                    if (f && f.id) alerts.acknowledge_flag(f.id)
                }
            }
        }
    }

    //----------------------------------------
    // The operator's flag or message over the gauges (OperatorMessage.qml).
    // Only in a drive or a race: DashWindow says when. The car's own alarm
    // bar (z 300) stays above it.
    //----------------------------------------
    property bool showOperatorMessages: false
    readonly property var operatorMsgs: (typeof operatorMessages !== "undefined") ? operatorMessages : null

    OperatorMessage {
        anchors.fill: parent
        z: 299
        message: (root.showOperatorMessages && root.operatorMsgs) ? root.operatorMsgs.fullscreen : ({})
    }

    //----------------------------------------
    // Alarm cooldown handler
    //----------------------------------------
    Connections {
        target: alerts

        function onWarningStatusChanged() {
            var warnings = alerts.activeWarnings
            var now = Date.now()
            var newNames = ({})
            for (var i = 0; i < warnings.length; i++) newNames[warnings[i].name] = true
            // Any alarm that just cleared starts a 60-second cooldown
            var prev = root._prevWarningNames
            var cooldowns = Object.assign({}, root._alarmCooldowns)
            var changed = false
            for (var k in prev) {
                if (!newNames[k]) { cooldowns[k] = now + 60000; changed = true }
            }
            if (changed) root._alarmCooldowns = cooldowns
            root._prevWarningNames = newNames
            root._updateNotifSuppression()
        }
    }

    //----------------------------------------
    // Module selection + animation handler
    //----------------------------------------
    Connections {
        target: dash

        function onSelectionChanged() { root.applySelection() }

        function onActiveProfileChanged() {
            console.log("Profile changed to: " + dash.activeProfileName)
        }
    }

    // Re-check every 5 s while suppressed so the bar reappears once the cooldown expires.
    Timer {
        interval: 5000
        running: alerts.isWarningActive && root._notifSuppressed
        repeat: true
        onTriggered: root._updateNotifSuppression()
    }

    // The startup splash moved to DashWindow.qml: the app now starts on the
    // main menu, with this dash hidden until a drive or race begins.
}
