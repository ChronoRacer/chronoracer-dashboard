import QtQuick 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "transparent"

    property int    sectionIndex:        0
    property string selectedSensorKey:   ""
    property var    sensorProfiles:      []
    property int    selectedProfileIndex: 0
    property var    cachedValues:        []

    // Pit-wall mirror of this slot's sensor menu (only while open).
    property var cachedAvail: []   // per index: fresh reading present (else show "—")
    property bool   _menuOpen: dashboard.gaugeMenuActive && dashboard.gaugeMenuActive.length > sectionIndex
                               ? dashboard.gaugeMenuActive[sectionIndex] : false
    function reportMenu() {
        if (!_menuOpen) { dashboard.report_ui("slot" + sectionIndex, null); return }
        var items = []
        for (var i = 0; i < sensorProfiles.length; i++) items.push(sensorProfiles[i].name + (sensorProfiles[i].unit ? "  " + sensorProfiles[i].unit : ""))
        dashboard.report_ui("slot" + sectionIndex, { "kind": "list", "title": "SENSOR", "items": items, "index": selectedProfileIndex })
    }
    on_MenuOpenChanged: reportMenu()

    // ── Animated value ─────────────────────────────────────────────────────
    property real _animVal: 0
    property bool _hasVal: false   // fresh reading for the selected sensor
    property var  cachedByKey: ({})  // not used by this module's registry-only list; keeps liveText() generic

    // Live reading for a sensor-picker row ("—" when there is no fresh reading),
    // so the driver can compare sensors before choosing one.
    function liveText(prof) {
        if (!prof) return "—"
        var v
        if (prof.byKey) {
            v = cachedByKey[prof.key]
            if (v === undefined) return "—"
        } else {
            var i = prof.sensorIndex
            if (!(i >= 0 && cachedAvail.length > i && cachedAvail[i] === true)) return "—"
            v = cachedValues[i]
        }
        var s = prof.unit === "bar" ? v.toFixed(2) : Math.round(v).toString()
        return prof.unit ? s + " " + prof.unit : s
    }
    Behavior on _animVal { NumberAnimation { duration: 600; easing.type: Easing.OutCubic } }

    property var   _prof:    sensorProfiles.length > 0 ? sensorProfiles[selectedProfileIndex] : null
    property bool  _isAlarm: _prof && _hasVal ? (
        _prof.alarmDirection === "low" ? _animVal <= _prof.alarm : _animVal >= _prof.alarm
    ) : false
    property bool  _isWarn:  _prof && _hasVal ? (
        !_isAlarm && (_prof.alarmDirection === "low" ? _animVal <= _prof.warning : _animVal >= _prof.warning)
    ) : false
    property real  _frac:    _prof ? Math.max(0, Math.min(1, (_animVal - _prof.min) / Math.max(1, _prof.max - _prof.min))) : 0

    property color _arcColor: _isAlarm ? "#E74C3C" : _isWarn ? "#F39C12" : "#29ABE2"

    // Arc geometry: 25° gap at bottom, starts lower-left, fills clockwise
    readonly property real _arcStart: 102.5
    readonly property real _arcSweep: 335.0

    // Gauge radius
    readonly property real _r: Math.min(width, height) * 0.30

    // ── Fuel (animated at root level so Canvas can read it) ────────────────
    property real  _fuelAnim:  dashboard.fuelMain
    Behavior on _fuelAnim { NumberAnimation { duration: 800; easing.type: Easing.OutCubic } }
    property color _fuelColor: _fuelAnim > 25 ? "#29ABE2" : _fuelAnim > 10 ? "#F39C12" : "#E74C3C"

    // ── Init ───────────────────────────────────────────────────────────────
    Component.onCompleted: {
        cachedValues = dashboard.getSensorValues(); cachedAvail = dashboard.getSensorAvailable()
        _buildList()
        _applyConfig()
    }

    function _buildList() {
        var list = dashboard.sensorList
        if (!list || list.length === 0) return
        var res = []
        for (var i = 0; i < list.length; i++)
            res.push({ name: list[i].displayName, key: list[i].key,
                       sensorIndex: list[i].sensorIndex, unit: list[i].unit,
                       min: list[i].min, warning: list[i].warning,
                       alarm: list[i].alarm, max: list[i].max,
                       alarmDirection: list[i].alarmDirection })
        sensorProfiles = res
        if (selectedSensorKey !== "")
            for (var j = 0; j < sensorProfiles.length; j++)
                if (sensorProfiles[j].key === selectedSensorKey) { selectedProfileIndex = j; return }
    }

    // The slot's Loader sets sectionIndex in onLoaded, i.e. AFTER
    // Component.onCompleted, which therefore read slot 0's config (issue #2).
    onSectionIndexChanged: _applyConfig()

    function _applyConfig() {
        var configs = dashboard.slotConfigs
        if (!configs || configs.length <= sectionIndex) return
        var cfg = configs[sectionIndex]
        if (!cfg || !cfg.config) return
        var key = cfg.config.sensorKey
        if (key && key !== "") {
            selectedSensorKey = key
            for (var i = 0; i < sensorProfiles.length; i++)
                if (sensorProfiles[i].key === key) { selectedProfileIndex = i; return }
        }
    }

    onSelectedProfileIndexChanged: {
        if (selectedProfileIndex < 0) selectedProfileIndex = sensorProfiles.length - 1
        if (selectedProfileIndex >= sensorProfiles.length) selectedProfileIndex = 0
        if (sensorProfiles.length > 0)
            selectedSensorKey = sensorProfiles[selectedProfileIndex].key
        gaugeCanvas.requestPaint()
        if (_menuOpen) reportMenu()   // pit-wall mirror
    }

    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: {
            var v = dashboard.getSensorValues()
            if (!v || v.length === 0) return
            cachedValues = v
            cachedAvail = dashboard.getSensorAvailable()
            if (!root._prof) return
            var si = root._prof.sensorIndex
            root._hasVal = si >= 0 && cachedAvail.length > si && cachedAvail[si] === true
            root._animVal = root._hasVal ? Math.min(Math.max(v[si] || 0, root._prof.min), root._prof.max) : root._prof.min
        }
    }

    // ── Layer 1: dark circular face ────────────────────────────────────────
    Rectangle {
        anchors.centerIn: parent
        width: root._r * 2; height: root._r * 2; radius: root._r
        color: "#0c0e14"
    }

    // ── Layer 2: canvas ────────────────────────────────────────────────────
    Canvas {
        id: gaugeCanvas
        anchors.fill: parent
        antialiasing: true

        onPaint: {
            var ctx = getContext("2d")
            ctx.reset()

            var cx = width  / 2
            var cy = height / 2
            var r  = root._r
            var D  = Math.PI / 180

            var arcStartRad = root._arcStart * D
            var arcSweepRad = root._arcSweep * D

            var bandW = r * 0.52

            // ── Black background circle (behind band + face) ───────────────
            ctx.beginPath()
            ctx.arc(cx, cy, r + bandW + 12, 0, 2 * Math.PI)
            ctx.fillStyle = "#09090e"
            ctx.fill()

            // ── Vignette on circle face ────────────────────────────────────
            var vig = ctx.createRadialGradient(cx, cy, r * 0.45, cx, cy, r)
            vig.addColorStop(0.0, "rgba(0,0,0,0)")
            vig.addColorStop(1.0, "rgba(0,0,0,0.60)")
            ctx.beginPath()
            ctx.arc(cx, cy, r, 0, 2 * Math.PI)
            ctx.fillStyle = vig
            ctx.fill()

            var fullSweepEnd = arcStartRad + arcSweepRad
            var ac  = root._arcColor
            var acR = Math.round(ac.r * 255)
            var acG = Math.round(ac.g * 255)
            var acB = Math.round(ac.b * 255)

            // ── Gray outer band track (full arc) ───────────────────────────
            ctx.beginPath()
            ctx.arc(cx, cy, r + bandW, arcStartRad, fullSweepEnd, false)
            ctx.arc(cx, cy, r,         fullSweepEnd, arcStartRad, true)
            ctx.closePath()
            ctx.fillStyle = "rgba(38,48,62,0.55)"
            ctx.fill()

            // ── Gray inner core track (full arc) ───────────────────────────
            ctx.beginPath()
            ctx.arc(cx, cy, r, arcStartRad, fullSweepEnd, false)
            ctx.strokeStyle = "rgba(55,72,92,0.65)"
            ctx.lineWidth   = r * 0.022
            ctx.lineCap     = "round"
            ctx.stroke()

            // ── Fill arc (conical gradient: transparent tail → opaque tip) ────────
            // createConicalGradient(x, y, angle): Qt-native, angle in radians, CCW.
            // ctx.arc goes CW, so anchor stop-0 (opaque) at fillEnd as a CCW angle
            // (2π - fillEnd), then sweep CCW by fillFrac back to arcStart (transparent).
            // Single fill call = zero segment boundary artifacts.
            if (root._frac > 0.001) {
                var fillEnd  = arcStartRad + root._frac * arcSweepRad
                var fillFrac = root._frac * arcSweepRad / (2.0 * Math.PI)
                // CW canvas angle → CCW conical angle: 2π - angle
                var gradAngle = 2.0 * Math.PI - fillEnd

                var cg = ctx.createConicalGradient(cx, cy, gradAngle)
                cg.addColorStop(0.0,      "rgba(" + acR + "," + acG + "," + acB + ",0.72)")
                cg.addColorStop(fillFrac, "rgba(" + acR + "," + acG + "," + acB + ",0)")
                if (fillFrac < 0.99)
                    cg.addColorStop(1.0,  "rgba(" + acR + "," + acG + "," + acB + ",0)")

                ctx.beginPath()
                ctx.arc(cx, cy, r + bandW, arcStartRad, fillEnd, false)
                ctx.arc(cx, cy, r,         fillEnd,     arcStartRad, true)
                ctx.closePath()
                ctx.fillStyle = cg
                ctx.fill()

                // Colored inner core line
                ctx.beginPath()
                ctx.arc(cx, cy, r, arcStartRad, fillEnd, false)
                ctx.strokeStyle = "rgba(" + acR + "," + acG + "," + acB + ",0.95)"
                ctx.lineWidth   = r * 0.022
                ctx.lineCap     = "round"
                ctx.stroke()
            }

            // ── Tick marks: outside the gradient band ──────────────────────
            var tickBase = r + bandW
            var tickGap  = 4
            var tickStep = 10 * D
            var numTicks = Math.floor(root._arcSweep / 10)
            for (var t2 = 0; t2 <= numTicks; t2++) {
                var ta      = arcStartRad + t2 * tickStep
                var isMajor = (t2 % 3 === 0)
                ctx.strokeStyle = isMajor ? "rgba(80,115,155,0.70)" : "rgba(55,80,115,0.45)"
                ctx.lineWidth   = isMajor ? 1.5 : 1.0
                ctx.lineCap     = "butt"
                var tLen    = isMajor ? 9 : 6
                var cosA    = Math.cos(ta)
                var sinA    = Math.sin(ta)
                ctx.beginPath()
                ctx.moveTo(cx + (tickBase + tickGap)        * cosA, cy + (tickBase + tickGap)        * sinA)
                ctx.lineTo(cx + (tickBase + tickGap + tLen) * cosA, cy + (tickBase + tickGap + tLen) * sinA)
                ctx.stroke()
            }

            // ── Fuel arc: fills the 25° gap at the bottom ─────────────────
            // Gap runs from arcEnd (77.5°) clockwise to arcStart (102.5°)
            var gapStartRad = ((root._arcStart + root._arcSweep) % 360) * D  // 77.5°
            var gapEndRad   = root._arcStart * D                               // 102.5°
            var gapSpanRad  = 25 * D

            // Track
            ctx.beginPath()
            ctx.arc(cx, cy, r, gapStartRad, gapEndRad, false)
            ctx.strokeStyle = "#0d1724"
            ctx.lineWidth   = r * 0.060
            ctx.lineCap     = "round"
            ctx.stroke()

            // Fill
            var fuelFrac = root._fuelAnim / 100.0
            if (fuelFrac > 0.02) {
                var fc  = root._fuelColor
                var fcR = Math.round(fc.r * 255)
                var fcG = Math.round(fc.g * 255)
                var fcB = Math.round(fc.b * 255)
                var fuelFillEnd = gapStartRad + fuelFrac * gapSpanRad
                ctx.beginPath()
                ctx.arc(cx, cy, r, gapStartRad, fuelFillEnd, false)
                ctx.strokeStyle = "rgba(" + fcR + "," + fcG + "," + fcB + ",0.90)"
                ctx.lineWidth   = r * 0.042
                ctx.lineCap     = "round"
                ctx.stroke()
            }
        }

        Connections {
            target: root
            function on_AnimValChanged()  { gaugeCanvas.requestPaint() }
            function on_ArcColorChanged() { gaugeCanvas.requestPaint() }
            function on_FuelAnimChanged() { gaugeCanvas.requestPaint() }
            function on_FuelColorChanged() { gaugeCanvas.requestPaint() }
        }
    }

    // ── Layer 3: center text ───────────────────────────────────────────────
    Column {
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -root._r * 0.04
        spacing: 1

        // Sensor name — small, dim
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text:  root._prof ? root._prof.name.toUpperCase() : ""
            color: "#384858"
            font.pixelSize:     root._r * 0.105
            font.bold:          true
            font.letterSpacing: 1.5
        }

        // Value — large
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: {
                if (!root._prof || !root._hasVal) return "—"
                if (root._prof.unit === "bar") return root._animVal.toFixed(2)
                return Math.round(root._animVal).toString()
            }
            color: root._isAlarm ? "#E74C3C" : root._isWarn ? "#F39C12" : "#ffffff"
            font.family:    "AspireSCBlackOblique-Regular"
            font.pixelSize: root._r * 0.56
            font.bold:      true
            Behavior on color { ColorAnimation { duration: 400 } }
        }

        // Unit — small, dim
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text:  root._prof ? root._prof.unit : ""
            color: "#384858"
            font.pixelSize:     root._r * 0.105
            font.letterSpacing: 1
        }
    }

    // Fuel % label — sits just above the gap
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter:   parent.verticalCenter
        anchors.verticalCenterOffset: root._r * 0.72
        text:  "⛽  " + root._fuelAnim.toFixed(0) + "%"
        color: root._fuelColor
        font.pixelSize: root._r * 0.09
        font.bold: true
        opacity: 0.80
        Behavior on color { ColorAnimation { duration: 400 } }
    }

    // ── Sensor selector menu ───────────────────────────────────────────────
    Rectangle {
        id: menuOverlay
        anchors.fill: parent
        color: "#0c0e14"
        radius: 16
        visible: {
            if (!dashboard.gaugeMenuActive || dashboard.gaugeMenuActive.length <= sectionIndex) return false
            return dashboard.gaugeMenuActive[sectionIndex]
        }

        Item {
            id: menuHdr
            anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
            height: 38
            Rectangle {
                id: mhBrand
                anchors.left: parent.left; anchors.leftMargin: 14
                anchors.verticalCenter: parent.verticalCenter
                width: 5; height: 17; color: "#E10600"
                transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
            }
            Text {
                anchors.left: mhBrand.right; anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: "SELECT SENSOR"
                color: "#FFFFFF"; font.pixelSize: 12; font.bold: true; font.letterSpacing: 3
            }
            Rectangle {
                anchors.bottom: parent.bottom
                anchors.left: parent.left; anchors.leftMargin: 14
                anchors.right: parent.right; anchors.rightMargin: 14
                height: 2; color: "#181f2c"
                Rectangle {
                    height: parent.height; width: parent.width * 0.34
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.0; color: "transparent" }
                        GradientStop { position: 0.5; color: "#29ABE2" }
                        GradientStop { position: 1.0; color: "transparent" }
                    }
                    SequentialAnimation on x {
                        running: menuOverlay.visible; loops: Animation.Infinite
                        NumberAnimation { from: 0; to: parent.width - (parent.width * 0.34); duration: 2600; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 0; duration: 2600; easing.type: Easing.InOutSine }
                    }
                }
            }
        }
        ListView {
            anchors.top: menuHdr.bottom; anchors.topMargin: 8
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: menuHint.top; anchors.bottomMargin: 4
            anchors.leftMargin: 6; anchors.rightMargin: 6
            clip: true; spacing: 2
            model: root.sensorProfiles
            currentIndex: root.selectedProfileIndex
            highlightFollowsCurrentItem: true
            highlightMoveDuration: 160
            highlightResizeDuration: 0
            highlight: Item {
                z: 0
                Rectangle {
                    anchors.fill: parent; radius: 8
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.0; color: "#16334a" }
                        GradientStop { position: 1.0; color: "transparent" }
                    }
                }
                Rectangle {
                    anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                    anchors.topMargin: 6; anchors.bottomMargin: 6
                    width: 3; radius: 2; color: "#29ABE2"
                    SequentialAnimation on opacity {
                        running: true; loops: Animation.Infinite
                        NumberAnimation { to: 1.0;  duration: 650; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 0.35; duration: 650; easing.type: Easing.InOutSine }
                    }
                }
            }
            delegate: Item {
                required property int index
                required property var modelData
                width: ListView.view.width; height: 38
                property bool current: index === root.selectedProfileIndex
                Text {
                    text: modelData.name; color: parent.current ? "#e8edf2" : "#3a4a5a"
                    font.pixelSize: 12; font.bold: parent.current
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    Behavior on color { ColorAnimation { duration: 120 } }
                }
                Text {
                    text: root.liveText(modelData); color: parent.current ? "#e8edf2" : "#29506a"
                    font.pixelSize: 11; font.family: "monospace"
                    anchors.right: parent.right; anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        // Setting the index updates selectedSensorKey (see
                        // onSelectedProfileIndexChanged), which Python captures on
                        // save. There is no confirmGaugeSelection slot — calling it
                        // threw a TypeError and aborted the selection.
                        root.selectedProfileIndex = parent.index
                    }
                }
            }
        }
        Text {
            id: menuHint
            anchors.bottom: parent.bottom; anchors.bottomMargin: 8
            anchors.horizontalCenter: parent.horizontalCenter
            text: "▲▼  NAVIGATE   ·   OK  CONFIRM"; color: "#26323e"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1
        }
    }

    // ── Connections ────────────────────────────────────────────────────────
    Connections {
        target: dashboard
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== root.sectionIndex) return
            var ma = dashboard.gaugeMenuActive
            if (!(ma && ma.length > sectionIndex && ma[sectionIndex])) return
            if (dashboard.dashboardLevel !== 3) return
            if (btn === "Up")
                root.selectedProfileIndex = (root.selectedProfileIndex - 1 + sensorProfiles.length) % sensorProfiles.length
            else if (btn === "Down")
                root.selectedProfileIndex = (root.selectedProfileIndex + 1) % sensorProfiles.length
        }
        function onSensorListChanged() { root._buildList() }
        function onSlotConfigsChanged() { root._applyConfig() }
    }
}
