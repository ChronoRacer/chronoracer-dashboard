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
    // The bar names an alarm until the driver's OK; after it the alarm is a badge at the bottom,
    // and stays there while a later alarm is on the bar.
    readonly property bool _barShown: alerts.isWarningActive && !root._notifSuppressed

    function _updateNotifSuppression() {
        var warnings = alerts.pendingWarnings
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
    property color _alarmEdgeColor: alerts.hasAlarms ? "#E74C3C" : "transparent"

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
        running: alerts.hasAlarms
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
        running: !alerts.hasAlarms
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
        objectName: "notificationBar"
        anchors.left: parent.left; anchors.right: parent.right
        anchors.leftMargin: 80; anchors.rightMargin: 80
        height: 44; radius: 22
        y: root._barShown ? 6 : -50
        z: 300
        clip: false

        color: "#1a0505"
        border.color: "#E74C3C"
        border.width: 1

        Behavior on y {
            NumberAnimation { duration: 280; easing.type: Easing.OutBack; easing.overshoot: 0.5 }
        }

        property int alarmIndex: 0

        Timer {
            running: alerts.pendingWarnings.length > 1
            interval: 2500; repeat: true
            onTriggered: notificationBar.alarmIndex =
                (notificationBar.alarmIndex + 1) % alerts.pendingWarnings.length
        }

        Connections {
            target: alerts
            function onWarningStatusChanged() {
                if (!alerts.isWarningActive) notificationBar.alarmIndex = 0
            }
        }

        // The index can point past the end right after an alarm clears: wrapped,
        // so the bar never stands empty while another alarm is still waiting.
        property var w: alerts.pendingWarnings.length > 0
                        ? alerts.pendingWarnings[notificationBar.alarmIndex % alerts.pendingWarnings.length] : null

        Row {
            anchors.centerIn: parent
            spacing: 14

            // Icon dot
            Rectangle {
                width: 8; height: 8; radius: 4
                color: "#E74C3C"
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
                    return notificationBar.w.value.toFixed(1)
                }
                color: "#E74C3C"
                font.pixelSize: 22; font.bold: true
                font.family: "AspireSCBlackOblique-Regular"
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    //----------------------------------------
    // The acknowledged alarms by name, at the bottom, for as long as they last:
    // they stay when a new alarm comes up on the bar, and that one joins them
    // after the driver's OK. While the cooldown holds the bar back, the alarms
    // it would show are here too: they have to be named somewhere.
    //----------------------------------------
    Row {
        id: alarmBadgeStrip
        objectName: "alarmBadgeStrip"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 8
        spacing: 10
        readonly property var shown: root._barShown ? alerts.acknowledgedWarnings : alerts.activeWarnings
        visible: shown.length > 0
        z: 298

        Repeater {
            model: alarmBadgeStrip.shown
            delegate: Rectangle {
                required property var modelData
                // Read at a glance while driving: the size of a gauge tile's label.
                height: 36; width: badgeTxt.implicitWidth + 32; radius: 18
                color: "#1a0505"
                border.color: "#E74C3C"; border.width: 2
                anchors.verticalCenter: parent.verticalCenter

                Text {
                    id: badgeTxt
                    anchors.centerIn: parent
                    text: "⚠ " + modelData.name
                    color: "#E74C3C"; font.pixelSize: 20; font.bold: true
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
