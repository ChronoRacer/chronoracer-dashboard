import QtQuick 6.8
import QtQuick.Controls 6.8

Item {
    id: root

    property bool dashboardReady: (typeof dashboard !== "undefined")
    // True for the copy embedded in the admin window. Only the driver's instance
    // reports layout/menu state to the pit wall (the mirror copy would race it).
    property bool mirrorInstance: false

    readonly property var modules: [
        "single_gauge.qml",     // 0
        "tire_pressure.qml",    // 1
        "temp_bars.qml",        // 2
        "six_data.qml",         // 3
        "QML/LiveChart.qml",    // 4
        "race_info.qml",        // 5
        "four_gauges.qml",      // 6
        "single_gauge_v2.qml",  // 7
        "two_slot.qml"          // 8
    ]

    property var _prevSel: [-1, -1, -1]

    // ── Alarm notification cooldown ──────────────────────────────────────────
    // After a sensor alarm clears, a 60-second window suppresses the slide-in
    // notification bar if the same alarm immediately re-fires.  The red glow
    // frame and badge strip still show — only the intrusive bar is hidden.
    property var  _alarmCooldowns:    ({})   // sensorName → expiry ms
    property var  _prevWarningNames:  ({})   // set of names currently active
    property bool _notifSuppressed:   false

    function _updateNotifSuppression() {
        var warnings = dashboard.activeWarnings
        if (!warnings || warnings.length === 0) { root._notifSuppressed = false; return }
        var now = Date.now()
        for (var i = 0; i < warnings.length; i++) {
            var expiry = root._alarmCooldowns[warnings[i].name]
            if (!expiry || now >= expiry) { root._notifSuppressed = false; return }
        }
        root._notifSuppressed = true
    }

    function switchSection(idx, newSrc, fromTop) {
        if      (idx === 0) sectionLeft.doSwitch(newSrc, fromTop)
        else if (idx === 1) sectionMiddle.doSwitch(newSrc, fromTop)
        else                sectionRight.doSwitch(newSrc, fromTop)
    }

    //----------------------------------------
    // Edge alarm glows (Tesla-style ambient)
    //----------------------------------------
    property color _alarmEdgeColor: dashboard.hasAlarms ? "#E74C3C"
                                  : dashboard.isWarningActive ? "#F39C12"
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
        running: dashboard.hasAlarms || dashboard.isWarningActive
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
        running: !dashboard.hasAlarms && !dashboard.isWarningActive
    }

    // ── Left alarm badge strip (warning icons like Tesla left column) ─────────
    Column {
        id: alarmBadgeLeft
        anchors.left: parent.left; anchors.leftMargin: 5
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4
        z: 201

        Repeater {
            model: dashboard.activeWarnings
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
                    color: index < dashboard.signalStrength ? "#FFFFFF" : "#333"
                    anchors.bottom: parent.bottom
                }
            }
        }

        Rectangle {
            width: 8; height: 8; radius: 4
            color: dashboard.serverConnected ? "#2ECC71" : "#E74C3C"
            anchors.verticalCenter: parent.verticalCenter
        }

        // Settings gear button
        Text {
            text: "⚙"
            color: "#555"
            font.pixelSize: 16
            anchors.verticalCenter: parent.verticalCenter
            visible: dashboard.dashboardLevel === 1 || dashboard.dashboardLevel === 2

            MouseArea {
                anchors.fill: parent
                anchors.margins: -6
                onClicked: dashboard.open_settings_menu()
            }
        }
    }

    //----------------------------------------
    // Three gauge sections
    //----------------------------------------
    Row {
        anchors.fill: parent
        spacing: 5

        // ── Left Section (index 0) ────────────────────────────────────────────
        Rectangle {
            id: sectionLeft
            width: parent.width / 3 - 5
            height: parent.height
            color: "#171920"
            border.color: (dashboardReady && dashboard.dashboardLevel === 2
                           && dashboard.selectedSection === 0) ? "#29ABE2" : "#1f2129"
            border.width: 1
            radius: 16
            clip: true

            Behavior on border.color { ColorAnimation { duration: 200 } }

            property bool _animating: false

            Loader {
                id: loaderLeftAnim
                width: parent.width; height: parent.height
                y: sectionLeft.height; z: 0
                property bool _pendingAnim:    false
                property bool _pendingFromTop: false
                onLoaded: {   // NB: not onStatusChanged — status stays Ready across a synchronous source swap
                    if (item) item.sectionIndex = 0
                    if (_pendingAnim) {
                        _pendingAnim = false
                        var enterY = _pendingFromTop ? -sectionLeft.height : sectionLeft.height
                        var exitY  = _pendingFromTop ?  sectionLeft.height : -sectionLeft.height
                        loaderLeftAnim.y = enterY
                        animLeftIn.from  = enterY; animLeftIn.to  = 0;     animLeftIn.start()
                        animLeftOut.from = 0;      animLeftOut.to = exitY; animLeftOut.start()
                    }
                }
            }

            Loader {
                id: loaderLeft
                objectName: "loaderLeft"
                width: parent.width; height: parent.height
                y: 0; z: 1
                property bool _swapping: false
                onLoaded: {   // NB: not onStatusChanged — status stays Ready across a synchronous source swap
                    if (item) item.sectionIndex = 0
                    if (_swapping) {
                        _swapping = false
                        loaderLeft.y = 0; loaderLeft.z = 1
                        loaderLeftAnim.y = sectionLeft.height; loaderLeftAnim.z = 0
                        loaderLeftAnim.source = ""
                        sectionLeft._animating = false
                        if (!root.mirrorInstance) dashboard.layout_changed()   // pit-wall mirror: module now really on screen
                    }
                }
            }

            NumberAnimation {
                id: animLeftIn
                target: loaderLeftAnim; property: "y"
                duration: 280; easing.type: Easing.OutCubic
                onFinished: {
                    animLeftOut.stop()   // its final frame must not override the y=0 reset below
                    loaderLeftAnim.z = 1; loaderLeft.z = 0
                    var newSrc = loaderLeftAnim.source.toString()
                    if (loaderLeft.source.toString() === newSrc) {
                        loaderLeft.y = 0; loaderLeft.z = 1
                        loaderLeftAnim.y = sectionLeft.height; loaderLeftAnim.z = 0
                        loaderLeftAnim.source = ""
                        sectionLeft._animating = false
                        if (!root.mirrorInstance) dashboard.layout_changed()   // pit-wall mirror: module now really on screen
                    } else {
                        loaderLeft._swapping = true
                        loaderLeft.source = newSrc
                    }
                }
            }
            NumberAnimation {
                id: animLeftOut
                target: loaderLeft; property: "y"
                duration: 280; easing.type: Easing.OutCubic
            }

            function doSwitch(newSrc, fromTop) {
                if (_animating) {
                    animLeftIn.stop(); animLeftOut.stop()
                    loaderLeft._swapping = false
                    loaderLeft.y = 0; loaderLeft.z = 1
                    loaderLeftAnim.y = height; loaderLeftAnim.z = 0
                    loaderLeftAnim._pendingAnim = false
                    loaderLeftAnim.source = ""
                    _animating = false
                }
                // Resolve BOTH sides: Python sets source as a relative URL, QML as
                // absolute — compare resolved forms so an already-loaded module
                // (set directly during profile apply) correctly short-circuits and
                // doesn't kick off a spurious slide that can leave the slot empty.
                if (Qt.resolvedUrl(newSrc).toString() === Qt.resolvedUrl(loaderLeft.source).toString()) return
                _animating = true
                loaderLeftAnim._pendingFromTop = fromTop
                loaderLeftAnim._pendingAnim    = true
                loaderLeftAnim.z = 0
                loaderLeftAnim.source = newSrc
            }
        }

        // ── Middle Section (index 1) ──────────────────────────────────────────
        Rectangle {
            id: sectionMiddle
            width: parent.width / 3 - 5
            height: parent.height
            color: "#171920"
            border.color: (dashboardReady && dashboard.dashboardLevel === 2
                           && dashboard.selectedSection === 1) ? "#29ABE2" : "#1f2129"
            border.width: 1
            radius: 16
            clip: true

            Behavior on border.color { ColorAnimation { duration: 200 } }

            property bool _animating: false

            Loader {
                id: loaderMiddleAnim
                width: parent.width; height: parent.height
                y: sectionMiddle.height; z: 0
                property bool _pendingAnim:    false
                property bool _pendingFromTop: false
                onLoaded: {   // NB: not onStatusChanged — status stays Ready across a synchronous source swap
                    if (item) item.sectionIndex = 1
                    if (_pendingAnim) {
                        _pendingAnim = false
                        var enterY = _pendingFromTop ? -sectionMiddle.height : sectionMiddle.height
                        var exitY  = _pendingFromTop ?  sectionMiddle.height : -sectionMiddle.height
                        loaderMiddleAnim.y = enterY
                        animMidIn.from  = enterY; animMidIn.to  = 0;     animMidIn.start()
                        animMidOut.from = 0;      animMidOut.to = exitY; animMidOut.start()
                    }
                }
            }

            Loader {
                id: loaderMiddle
                objectName: "loaderMiddle"
                width: parent.width; height: parent.height
                y: 0; z: 1
                property bool _swapping: false
                onLoaded: {   // NB: not onStatusChanged — status stays Ready across a synchronous source swap
                    if (item) item.sectionIndex = 1
                    if (_swapping) {
                        _swapping = false
                        loaderMiddle.y = 0; loaderMiddle.z = 1
                        loaderMiddleAnim.y = sectionMiddle.height; loaderMiddleAnim.z = 0
                        loaderMiddleAnim.source = ""
                        sectionMiddle._animating = false
                        if (!root.mirrorInstance) dashboard.layout_changed()   // pit-wall mirror: module now really on screen
                    }
                }
            }

            NumberAnimation {
                id: animMidIn
                target: loaderMiddleAnim; property: "y"
                duration: 280; easing.type: Easing.OutCubic
                onFinished: {
                    animMidOut.stop()   // its final frame must not override the y=0 reset below
                    loaderMiddleAnim.z = 1; loaderMiddle.z = 0
                    var newSrc = loaderMiddleAnim.source.toString()
                    if (loaderMiddle.source.toString() === newSrc) {
                        loaderMiddle.y = 0; loaderMiddle.z = 1
                        loaderMiddleAnim.y = sectionMiddle.height; loaderMiddleAnim.z = 0
                        loaderMiddleAnim.source = ""
                        sectionMiddle._animating = false
                        if (!root.mirrorInstance) dashboard.layout_changed()   // pit-wall mirror: module now really on screen
                    } else {
                        loaderMiddle._swapping = true
                        loaderMiddle.source = newSrc
                    }
                }
            }
            NumberAnimation {
                id: animMidOut
                target: loaderMiddle; property: "y"
                duration: 280; easing.type: Easing.OutCubic
            }

            function doSwitch(newSrc, fromTop) {
                if (_animating) {
                    animMidIn.stop(); animMidOut.stop()
                    loaderMiddle._swapping = false
                    loaderMiddle.y = 0; loaderMiddle.z = 1
                    loaderMiddleAnim.y = height; loaderMiddleAnim.z = 0
                    loaderMiddleAnim._pendingAnim = false
                    loaderMiddleAnim.source = ""
                    _animating = false
                }
                if (Qt.resolvedUrl(newSrc).toString() === Qt.resolvedUrl(loaderMiddle.source).toString()) return
                _animating = true
                loaderMiddleAnim._pendingFromTop = fromTop
                loaderMiddleAnim._pendingAnim    = true
                loaderMiddleAnim.z = 0
                loaderMiddleAnim.source = newSrc
            }

            // Overlay loaders (driver-only — stay empty in the admin mirror)
            Loader {
                id: loaderSettings
                objectName: "loaderSettings"
                anchors.fill: parent; visible: false; z: 9999; source: ""
            }
            Loader {
                id: loaderMap
                objectName: "loaderMap"
                anchors.fill: parent; visible: false; z: 10000
            }
            Loader {
                id: loaderSensorList
                objectName: "loaderSensorList"
                anchors.fill: parent; visible: false; z: 10000; source: ""
            }
            Loader {
                id: loaderDriverProfile
                objectName: "loaderDriverProfile"
                anchors.fill: parent; visible: false; z: 10001; source: ""
            }
            Loader {
                id: loaderDriverMessages
                objectName: "loaderDriverMessages"
                anchors.fill: parent; visible: false; z: 10002; source: ""
            }
        }

        // ── Right Section (index 2) ───────────────────────────────────────────
        Rectangle {
            id: sectionRight
            width: parent.width / 3 - 5
            height: parent.height
            color: "#171920"
            border.color: (dashboardReady && dashboard.dashboardLevel === 2
                           && dashboard.selectedSection === 2) ? "#29ABE2" : "#1f2129"
            border.width: 1
            radius: 16
            clip: true

            Behavior on border.color { ColorAnimation { duration: 200 } }

            property bool _animating: false

            Loader {
                id: loaderRightAnim
                width: parent.width; height: parent.height
                y: sectionRight.height; z: 0
                property bool _pendingAnim:    false
                property bool _pendingFromTop: false
                onLoaded: {   // NB: not onStatusChanged — status stays Ready across a synchronous source swap
                    if (item) item.sectionIndex = 2
                    if (_pendingAnim) {
                        _pendingAnim = false
                        var enterY = _pendingFromTop ? -sectionRight.height : sectionRight.height
                        var exitY  = _pendingFromTop ?  sectionRight.height : -sectionRight.height
                        loaderRightAnim.y = enterY
                        animRightIn.from  = enterY; animRightIn.to  = 0;     animRightIn.start()
                        animRightOut.from = 0;      animRightOut.to = exitY; animRightOut.start()
                    }
                }
            }

            Loader {
                id: loaderRight
                objectName: "loaderRight"
                width: parent.width; height: parent.height
                y: 0; z: 1
                property bool _swapping: false
                onLoaded: {   // NB: not onStatusChanged — status stays Ready across a synchronous source swap
                    if (item) item.sectionIndex = 2
                    if (_swapping) {
                        _swapping = false
                        loaderRight.y = 0; loaderRight.z = 1
                        loaderRightAnim.y = sectionRight.height; loaderRightAnim.z = 0
                        loaderRightAnim.source = ""
                        sectionRight._animating = false
                        if (!root.mirrorInstance) dashboard.layout_changed()   // pit-wall mirror: module now really on screen
                    }
                }
            }

            NumberAnimation {
                id: animRightIn
                target: loaderRightAnim; property: "y"
                duration: 280; easing.type: Easing.OutCubic
                onFinished: {
                    animRightOut.stop()   // its final frame must not override the y=0 reset below
                    loaderRightAnim.z = 1; loaderRight.z = 0
                    var newSrc = loaderRightAnim.source.toString()
                    if (loaderRight.source.toString() === newSrc) {
                        loaderRight.y = 0; loaderRight.z = 1
                        loaderRightAnim.y = sectionRight.height; loaderRightAnim.z = 0
                        loaderRightAnim.source = ""
                        sectionRight._animating = false
                        if (!root.mirrorInstance) dashboard.layout_changed()   // pit-wall mirror: module now really on screen
                    } else {
                        loaderRight._swapping = true
                        loaderRight.source = newSrc
                    }
                }
            }
            NumberAnimation {
                id: animRightOut
                target: loaderRight; property: "y"
                duration: 280; easing.type: Easing.OutCubic
            }

            function doSwitch(newSrc, fromTop) {
                if (_animating) {
                    animRightIn.stop(); animRightOut.stop()
                    loaderRight._swapping = false
                    loaderRight.y = 0; loaderRight.z = 1
                    loaderRightAnim.y = height; loaderRightAnim.z = 0
                    loaderRightAnim._pendingAnim = false
                    loaderRightAnim.source = ""
                    _animating = false
                }
                if (Qt.resolvedUrl(newSrc).toString() === Qt.resolvedUrl(loaderRight.source).toString()) return
                _animating = true
                loaderRightAnim._pendingFromTop = fromTop
                loaderRightAnim._pendingAnim    = true
                loaderRightAnim.z = 0
                loaderRightAnim.source = newSrc
            }
        }
    }

    //----------------------------------------
    // Notification bar — slides in from top
    //----------------------------------------
    Rectangle {
        id: notificationBar
        anchors.left: parent.left; anchors.right: parent.right
        anchors.leftMargin: 80; anchors.rightMargin: 80
        height: 44; radius: 22
        y: (dashboard.isWarningActive && !root._notifSuppressed) ? 6 : -50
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
            running: dashboard.isWarningActive && dashboard.activeWarnings.length > 1
            interval: 2500; repeat: true
            onTriggered: notificationBar.alarmIndex =
                (notificationBar.alarmIndex + 1) % dashboard.activeWarnings.length
        }

        Connections {
            target: dashboard
            function onWarningStatusChanged() {
                if (!dashboard.isWarningActive) notificationBar.alarmIndex = 0
            }
        }

        property var w: (dashboard.activeWarnings.length > notificationBar.alarmIndex)
                        ? dashboard.activeWarnings[notificationBar.alarmIndex] : null

        Row {
            anchors.centerIn: parent
            spacing: 14

            // Icon dot
            Rectangle {
                width: 8; height: 8; radius: 4
                color: notificationBar._isAlarmBar ? "#E74C3C" : "#F39C12"
                anchors.verticalCenter: parent.verticalCenter
                SequentialAnimation on opacity {
                    running: dashboard.isWarningActive; loops: Animation.Infinite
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
        y: dashboard.hasAcknowledgedAlarms ? 0 : parent.height
        z: 298

        Behavior on anchors.bottomMargin { NumberAnimation { duration: 250; easing.type: Easing.OutCubic } }

        Repeater {
            model: dashboard.activeWarnings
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
        visible: dashboard.hasFlagOverlay

        property var    flag:     dashboard.activeFlagOverlay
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
                        var f = dashboard.activeFlagOverlay
                        if (f && f.id) dashboard.acknowledge_flag(f.id)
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

        property var flag: dashboard.activeFlagOverlay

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
                    var f = dashboard.activeFlagOverlay
                    if (f && f.id) dashboard.acknowledge_flag(f.id)
                }
            }
        }
    }

    //----------------------------------------
    // Module selection + animation handler
    //----------------------------------------
    Connections {
        target: dashboard

        function onWarningStatusChanged() {
            var warnings = dashboard.activeWarnings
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

        function onSelectionChanged() {
            var mods = root.modules
            var n    = mods.length
            if (dashboard.sectionSensorSelection.length < 3) return
            var s    = dashboard.sectionSensorSelection
            var prev = root._prevSel

            for (var i = 0; i < 3; i++) {
                var newIdx = Math.max(0, Math.min(s[i], n - 1))
                var oldIdx = prev[i]
                var newSrc = mods[newIdx]

                if (oldIdx < 0) {
                    if      (i === 0) loaderLeft.source   = newSrc
                    else if (i === 1) loaderMiddle.source = newSrc
                    else              loaderRight.source  = newSrc
                } else if (oldIdx !== newIdx) {
                    var diff    = ((newIdx - oldIdx) + n) % n
                    var fromTop = diff > n / 2
                    root.switchSection(i, newSrc, fromTop)
                }
            }

            root._prevSel = [s[0], s[1], s[2]]
        }

        function onActiveProfileChanged() {
            console.log("Profile changed to: " + dashboard.activeProfileName)
        }
    }

    // Re-check every 5 s while suppressed so the bar reappears once the cooldown expires.
    Timer {
        interval: 5000
        running: dashboard.isWarningActive && root._notifSuppressed
        repeat: true
        onTriggered: root._updateNotifSuppression()
    }

    // ── Racing startup splash (MX-5 NC) — above everything; self-dismisses ──────
    SplashScreen {
        anchors.fill: parent
        z: 100000
    }
}
