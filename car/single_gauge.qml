import QtQuick 6.8
import QtQuick.Controls 6.8
import QtQuick.Shapes 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "transparent"

    property int sectionIndex: 0

    // Selected sensor key - stored as string for profile save/restore
    property string selectedSensorKey: ""

    property bool menuActive: {
        if (dashboard.gaugeMenuActive.length > sectionIndex) {
            return dashboard.gaugeMenuActive[sectionIndex]
        }
        return false
    }

    // Build sensor list dynamically from central registry
    property var sensorProfiles: []
    property int selectedProfileIndex: 0

    // Pit-wall mirror of this slot's sensor menu (only while open).
    function reportMenu() {
        if (!menuActive) { dashboard.report_ui("slot" + sectionIndex, null); return }
        var items = []
        for (var i = 0; i < sensorProfiles.length; i++) items.push(sensorProfiles[i].name + (sensorProfiles[i].unit ? "  " + sensorProfiles[i].unit : ""))
        dashboard.report_ui("slot" + sectionIndex, { "kind": "list", "title": "SENSOR", "items": items, "index": selectedProfileIndex })
    }
    onMenuActiveChanged: reportMenu()

    // Cached sensor values — updated by signal argument (avoids Qt 6 context-property binding issues)
    property var cachedValues: []
    property var cachedAvail: []   // per index: fresh reading present (else show "—")
    property var cachedByKey: ({})   // live values by bus key (for OBD channels)

    Component.onCompleted: {
        cachedValues = dashboard.getSensorValues(); cachedAvail = dashboard.getSensorAvailable()
        cachedByKey = dashboard.sensorValuesByKey()
        buildSensorList()
        applySlotConfig()
    }

    // Live value for a profile — analog sensors by array index, OBD by bus key.
    function valueForProf(prof) {
        if (!prof) return 0
        if (prof.byKey) {
            var bv = cachedByKey[prof.key]
            return bv === undefined ? 0 : bv
        }
        var idx = prof.sensorIndex
        return (idx >= 0 && cachedValues.length > idx) ? cachedValues[idx] : 0
    }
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

    function hasValueForProf(prof) {
        if (!prof) return false
        if (prof.byKey) return cachedByKey[prof.key] !== undefined
        return prof.sensorIndex >= 0 && cachedAvail.length > prof.sensorIndex && cachedAvail[prof.sensorIndex] === true
    }

    function buildSensorList() {
        var list = dashboard.sensorList
        var result = []
        if (list) {
            for (var i = 0; i < list.length; i++) {
                result.push({
                    "name": list[i].displayName,
                    "key": list[i].key,
                    "sensorIndex": list[i].sensorIndex,
                    "unit": list[i].unit,
                    "min": list[i].min,
                    "warning": list[i].warning,
                    "alarm": list[i].alarm,
                    "max": list[i].max,
                    "alarmDirection": list[i].alarmDirection,
                    "byKey": false
                })
            }
        }
        // Append OBD channels (RPM/coolant/etc.) — value looked up by bus key.
        var obd = dashboard.obdGaugeProfiles()
        if (obd) {
            for (var k = 0; k < obd.length; k++) {
                result.push({
                    "name": obd[k].name,
                    "key": obd[k].key,
                    "sensorIndex": -1,
                    "unit": obd[k].unit,
                    "min": obd[k].min,
                    "warning": obd[k].warning,
                    "alarm": obd[k].alarm,
                    "max": obd[k].max,
                    "alarmDirection": obd[k].alarmDirection,
                    "byKey": true
                })
            }
        }
        sensorProfiles = result
        // If we have a selected key, find its index
        if (selectedSensorKey !== "") {
            for (var j = 0; j < sensorProfiles.length; j++) {
                if (sensorProfiles[j].key === selectedSensorKey) {
                    selectedProfileIndex = j
                    return
                }
            }
        }
    }

    // The slot's Loader sets sectionIndex in onLoaded, i.e. AFTER
    // Component.onCompleted, which therefore read slot 0's config (issue #2).
    onSectionIndexChanged: applySlotConfig()

    function applySlotConfig() {
        var configs = dashboard.slotConfigs
        if (!configs || configs.length <= sectionIndex) return
        var cfg = configs[sectionIndex]
        if (!cfg || !cfg.config) return
        var key = cfg.config.sensorKey
        if (key && key !== "") {
            selectedSensorKey = key
            for (var i = 0; i < sensorProfiles.length; i++) {
                if (sensorProfiles[i].key === key) {
                    selectedProfileIndex = i
                    return
                }
            }
        }
    }

    onSelectedProfileIndexChanged: {
        if (selectedProfileIndex < 0) {
            selectedProfileIndex = sensorProfiles.length - 1
        }
        if (selectedProfileIndex >= sensorProfiles.length) {
            selectedProfileIndex = 0
        }
        if (sensorProfiles.length > 0 && selectedProfileIndex >= 0 && selectedProfileIndex < sensorProfiles.length) {
            selectedSensorKey = sensorProfiles[selectedProfileIndex].key
        }
        gaugeCanvas.requestPaint()
        if (menuActive) reportMenu()   // pit-wall mirror
    }

    Canvas {
        id: gaugeCanvas
        anchors.fill: parent
        antialiasing: true

        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)

            if (root.sensorProfiles.length === 0) return

            var startDeg = -180
            var endDeg   = 0

            var prof = root.sensorProfiles[root.selectedProfileIndex]
            if (!prof) return
            var minVal   = prof.min
            var warnVal  = prof.warning
            var alarmVal = prof.alarm
            var maxVal   = prof.max

            var hasVal = root.hasValueForProf(prof)
            var actualValue = hasVal ? root.valueForProf(prof) : minVal   // no reading → needle parked, no pointer
            var clampedVal = Math.min(Math.max(actualValue, minVal), maxVal)

            var cx = width / 2
            var cy = height / 2

            var rTop = Math.min(cx, cy) * 0.90
            var rMid = rTop - 15
            var rCol = rMid - 20

            drawFullArc(ctx, cx, cy, rTop, startDeg, endDeg, "#E1E1E1", 3)
            drawFullArc(ctx, cx, cy, rMid, startDeg, endDeg, "#444444", 2)

            var angleWarn = valToDeg(warnVal, minVal, maxVal, startDeg, endDeg)
            var angleAlarm = valToDeg(alarmVal, minVal, maxVal, startDeg, endDeg)

            // Thresholds past the scale are the catalog's "no alarm" sentinel
            // (10^9) — don't draw them as a marker labelled 1000000000.
            if (warnVal <= maxVal)
                drawMarkerAndLabelAtAngle(ctx, cx, cy, rMid, angleWarn, 8, "#FFD60A", String(warnVal))
            if (alarmVal <= maxVal)
                drawMarkerAndLabelAtAngle(ctx, cx, cy, rMid, angleAlarm, 8, "#FF3B30", String(alarmVal))

            var dataArcThickness = 24
            var finalAngleDeg = drawMultiColorArc(
                ctx, cx, cy, rCol,
                startDeg, endDeg,
                minVal, warnVal, alarmVal, maxVal,
                clampedVal,
                dataArcThickness,
                prof.alarmDirection
            )

            if (hasVal && finalAngleDeg !== null) {
                var outerEdge = rCol + (dataArcThickness / 2)
                drawPointerLineInward(ctx, cx, cy, outerEdge, finalAngleDeg, 70)
            }
        }

        function valToDeg(v, minV, maxV, startD, endD) {
            var span = maxV - minV
            var fraction = span !== 0 ? (v - minV) / span : 0
            if (fraction < 0) fraction = 0
            if (fraction > 1) fraction = 1
            return startD + fraction * (endD - startD)
        }

        function degToRad(d) {
            return d * Math.PI / 180
        }

        function drawFullArc(ctx, cx, cy, radius, startDeg, endDeg, colorHex, lineW) {
            ctx.save()
            ctx.beginPath()
            ctx.arc(cx, cy, radius, degToRad(startDeg), degToRad(endDeg), false)
            ctx.strokeStyle = colorHex
            ctx.lineWidth = lineW
            ctx.lineCap = "round"
            ctx.stroke()
            ctx.restore()
        }

        function drawMarkerAndLabelAtAngle(ctx, cx, cy, baseRadius,
                                           angleDeg, markerLen,
                                           colorHex, labelText) {
            var rad = degToRad(angleDeg)
            var x1 = cx + baseRadius * Math.cos(rad)
            var y1 = cy + baseRadius * Math.sin(rad)
            var x2 = cx + (baseRadius - markerLen) * Math.cos(rad)
            var y2 = cy + (baseRadius - markerLen) * Math.sin(rad)

            ctx.save()
            ctx.beginPath()
            ctx.moveTo(x1, y1)
            ctx.lineTo(x2, y2)
            ctx.strokeStyle = colorHex
            ctx.lineWidth = 2
            ctx.lineCap = "butt"
            ctx.stroke()

            var labelDist = 12
            var lx = x2 - labelDist * Math.cos(rad)
            var ly = y2 - labelDist * Math.sin(rad)

            ctx.font = "12px sans-serif"
            ctx.fillStyle = colorHex
            ctx.textAlign = "center"
            ctx.textBaseline = "middle"
            ctx.fillText(labelText, lx, ly)

            ctx.restore()
        }

        function drawMultiColorArc(ctx, cx, cy, radius,
                                   startDeg, endDeg,
                                   minVal, warnVal, alarmVal, maxVal,
                                   currentVal,
                                   arcThickness, direction) {
            function valToDeg(v) {
                var span = maxVal - minVal
                var fraction = span !== 0 ? (v - minVal) / span : 0
                if (fraction < 0) fraction = 0
                if (fraction > 1) fraction = 1
                return startDeg + fraction * (endDeg - startDeg)
            }

            var angleMin   = valToDeg(minVal)
            var angleValue = valToDeg(currentVal)

            if (angleValue < angleMin) return null
            if (angleValue > endDeg)   angleValue = endDeg

            // Severity bands across the whole scale (min→max), ordered left→right.
            // "low" sensors (e.g. oil/tyre pressure) are worst near min, so the red
            // band sits at the low end; "high" sensors are worst near max.
            var bands
            if (direction === "low") {
                bands = [
                    [angleMin,               valToDeg(alarmVal), "#FF3B30"],  // red   [min..alarm]
                    [valToDeg(alarmVal),     valToDeg(warnVal),  "#FFD60A"],  // amber [alarm..warn]
                    [valToDeg(warnVal),      endDeg,             "#4758a8"]   // blue  [warn..max]
                ]
            } else {
                bands = [
                    [angleMin,               valToDeg(warnVal),  "#4758a8"],  // blue  [min..warn]
                    [valToDeg(warnVal),      valToDeg(alarmVal), "#FFD60A"],  // amber [warn..alarm]
                    [valToDeg(alarmVal),     endDeg,             "#FF3B30"]   // red   [alarm..max]
                ]
            }

            // Draw each band clipped to the filled portion [angleMin .. angleValue].
            var finalAngleDeg = null
            for (var i = 0; i < bands.length; i++) {
                var segStart = Math.max(bands[i][0], angleMin)
                var segEnd   = Math.min(bands[i][1], angleValue)
                if (segEnd > segStart) {
                    drawArcSegment(ctx, cx, cy, radius,
                                   segStart, segEnd,
                                   bands[i][2], bands[i][2],
                                   arcThickness, false)
                    finalAngleDeg = segEnd
                }
            }

            return finalAngleDeg
        }

        function drawArcSegment(ctx, cx, cy, radius,
                                startDeg, endDeg,
                                colorA, colorB,
                                lineW, useSpecialBlend) {
            if (endDeg < startDeg) return

            var startRad = degToRad(startDeg)
            var endRad   = degToRad(endDeg)

            var x1 = cx + radius * Math.cos(startRad)
            var y1 = cy + radius * Math.sin(startRad)
            var x2 = cx + radius * Math.cos(endRad)
            var y2 = cy + radius * Math.sin(endRad)

            ctx.save()
            ctx.beginPath()
            ctx.arc(cx, cy, radius, startRad, endRad, false)

            var grad = ctx.createLinearGradient(x1, y1, x2, y2)
            if (useSpecialBlend) {
                grad.addColorStop(0, colorA)
                grad.addColorStop(1, colorB)
            } else {
                grad.addColorStop(0, colorA)
                grad.addColorStop(1, colorB)
            }

            ctx.strokeStyle = grad
            ctx.lineWidth = lineW
            ctx.lineCap = "butt"
            ctx.stroke()
            ctx.restore()
        }

        function drawPointerLineInward(ctx, cx, cy, radius, angleDeg, lengthPx) {
            var rad = degToRad(angleDeg)
            var x1 = cx + (radius * Math.cos(rad))
            var y1 = cy + (radius * Math.sin(rad))

            var x2 = x1 - (lengthPx * Math.cos(rad))
            var y2 = y1 - (lengthPx * Math.sin(rad))

            ctx.save()
            ctx.beginPath()
            ctx.moveTo(x1, y1)
            ctx.lineTo(x2, y2)
            ctx.strokeStyle = "#FFFFFF"
            ctx.lineWidth = 2
            ctx.lineCap = "butt"
            ctx.stroke()
            ctx.restore()
        }
    }

    // Center numeric readout
    Text {
        id: sensorValueText
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter: parent.verticalCenter
        color: "#FFFFFF"
        font.family: "AspireSCBlackOblique-Regular"
        font.pixelSize: Math.min(parent.width, parent.height) * 0.15
        font.bold: true

        text: {
            if (root.sensorProfiles.length === 0) return "---"
            var prof = root.sensorProfiles[root.selectedProfileIndex]
            if (!prof) return "---"
            if (root.hasValueForProf(prof)) {
                var val = root.valueForProf(prof)
                if (prof.unit === "bar") return val.toFixed(2)
                return Math.round(val).toString()
            }
            return "—"
        }
    }

    // Sensor name display
    Text {
        anchors.top: sensorValueText.bottom
        anchors.horizontalCenter: sensorValueText.horizontalCenter
        anchors.topMargin: 5
        color: "#CCCCCC"
        font.pixelSize: 33
        font.bold: true

        text: {
            if (sensorProfiles.length === 0) return ""
            var prof = sensorProfiles[selectedProfileIndex]
            return prof ? prof.name : ""
        }
    }

    // Unit display below name
    Text {
        anchors.top: sensorValueText.bottom
        anchors.horizontalCenter: sensorValueText.horizontalCenter
        anchors.topMargin: 42
        color: "#666"
        font.pixelSize: 14

        text: {
            if (sensorProfiles.length === 0) return ""
            var prof = sensorProfiles[selectedProfileIndex]
            return prof ? prof.unit : ""
        }
    }

    // Menu overlay => sensor selector (F1 style)
    Rectangle {
        id: menuOverlay
        anchors.fill: parent
        color: "#0a0e14"
        visible: menuActive

        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#0b1018" }
                GradientStop { position: 1.0; color: "#11171f" }
            }
        }

        Item {
            id: menuHeader
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 40

            Rectangle {
                id: mhBrand
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                width: 5; height: 18; color: "#E10600"
                transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
            }
            Text {
                anchors.left: mhBrand.right; anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: "SELECT SENSOR"; color: "#FFFFFF"
                font.pixelSize: 13; font.bold: true; font.letterSpacing: 3
            }
            Rectangle {
                anchors.bottom: parent.bottom
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.right: parent.right; anchors.rightMargin: 12
                height: 2; color: "#1e2a38"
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
            id: sensorMenuList
            anchors.top: menuHeader.bottom
            anchors.topMargin: 6
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: menuHintBar.top
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            spacing: 2
            clip: true
            model: root.sensorProfiles
            currentIndex: root.selectedProfileIndex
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
                    width: 4; radius: 2; color: "#29ABE2"
                    SequentialAnimation on opacity {
                        running: true; loops: Animation.Infinite
                        NumberAnimation { to: 1.0;  duration: 650; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 0.35; duration: 650; easing.type: Easing.InOutSine }
                    }
                }
            }

            delegate: Item {
                id: menuDelegate
                required property int index
                required property var modelData
                width: ListView.view.width
                height: 42
                property bool current: index === root.selectedProfileIndex

                Text {
                    text: modelData.name
                    color: menuDelegate.current ? "#FFFFFF" : "#5a6b7a"
                    font.pixelSize: 14; font.bold: menuDelegate.current
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                    Behavior on color { ColorAnimation { duration: 120 } }
                }
                Text {
                    text: root.liveText(modelData)
                    color: menuDelegate.current ? "#e8edf2" : "#3a4a58"; font.pixelSize: 12; font.family: "monospace"
                    anchors.right: chevron.left; anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    id: chevron
                    text: "\u203a"; color: "#29ABE2"; font.pixelSize: 20; font.bold: true
                    anchors.right: parent.right; anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    opacity: menuDelegate.current ? 1 : 0
                    Behavior on opacity { NumberAnimation { duration: 140 } }
                }
            }
        }

        Rectangle {
            id: menuHintBar
            anchors.bottom: parent.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            height: 24
            color: "transparent"
            Rectangle { anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: "#1e2a38" }
            Text {
                text: "\u25b2\u25bc  SELECT      OK/CANCEL  CLOSE"
                color: "#3a4a58"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2
                anchors.centerIn: parent
            }
        }
    }

    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: {
            var v = dashboard.getSensorValues()
            if (v && v.length > 0) cachedValues = v
            cachedAvail = dashboard.getSensorAvailable()
            cachedByKey = dashboard.sensorValuesByKey()
            gaugeCanvas.requestPaint()
        }
    }

    Connections {
        target: dashboard

        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== root.sectionIndex) {
                return
            }
            if (dashboard.dashboardLevel === 3 && menuActive) {
                if (btn === "Up") {
                    root.selectedProfileIndex =
                      (root.selectedProfileIndex - 1 + sensorProfiles.length) % sensorProfiles.length
                } else if (btn === "Down") {
                    root.selectedProfileIndex =
                      (root.selectedProfileIndex + 1) % sensorProfiles.length
                }
            }
        }

        function onSensorListChanged() {
            buildSensorList()
        }
        function onSlotConfigsChanged() { applySlotConfig() }
    }
}
