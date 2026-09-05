import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "transparent"

    property int sectionIndex: 0
    property string selectedSensorKey: "oil_temperature"

    property bool menuActive: {
        if (dashboard.gaugeMenuActive.length > sectionIndex) {
            return dashboard.gaugeMenuActive[sectionIndex]
        }
        return false
    }

    property var sensorProfiles: []
    property int selectedProfileIndex: 0

    // Rolling time window shown on the chart (seconds). 300 = last 5 minutes.
    property real windowSecs: 300

    // Chart data: list of [x_offset_secs, value] within the rolling window
    property var chartData: []

    Component.onCompleted: {
        buildSensorList()
        applySlotConfig()
    }

    function buildSensorList() {
        var list = dashboard.sensorList
        if (!list || list.length === 0) return
        var result = []
        for (var i = 0; i < list.length; i++) {
            result.push({
                "name": list[i].displayName,
                "key": list[i].key,
                "sensorIndex": list[i].sensorIndex,
                "unit": list[i].unit,
                "min": list[i].min,
                "max": list[i].max
            })
        }
        sensorProfiles = result
        if (selectedSensorKey !== "") {
            for (var j = 0; j < sensorProfiles.length; j++) {
                if (sensorProfiles[j].key === selectedSensorKey) {
                    selectedProfileIndex = j
                    return
                }
            }
        }
    }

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

    function refreshChart() {
        if (selectedSensorKey === "") return
        var data = dashboard.getChartDataWindowed(selectedSensorKey, windowSecs, 200)
        chartData = data
        chartCanvas.requestPaint()
    }

    onSelectedProfileIndexChanged: {
        if (sensorProfiles.length > 0) {
            if (selectedProfileIndex < 0)
                selectedProfileIndex = sensorProfiles.length - 1
            if (selectedProfileIndex >= sensorProfiles.length)
                selectedProfileIndex = 0
            selectedSensorKey = sensorProfiles[selectedProfileIndex].key
        }
        refreshChart()
    }

    // ── Chart Canvas ──────────────────────────────────────────────────────────

    Canvas {
        id: chartCanvas
        anchors.fill: parent
        antialiasing: true
        visible: !menuActive

        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)

            var data = root.chartData
            if (!data || data.length < 2) {
                // No data label
                ctx.fillStyle = "#555"
                ctx.font = "16px sans-serif"
                ctx.textAlign = "center"
                ctx.textBaseline = "middle"
                ctx.fillText("No chart data", width / 2, height / 2)
                return
            }

            // Determine value range
            var prof = root.sensorProfiles.length > root.selectedProfileIndex
                       ? root.sensorProfiles[root.selectedProfileIndex] : null
            var minV = prof ? prof.min : 0
            var maxV = prof ? prof.max : 100

            // Also clamp to actual data range for better display
            var dataMin = data[0][1], dataMax = data[0][1]
            for (var i = 1; i < data.length; i++) {
                if (data[i][1] < dataMin) dataMin = data[i][1]
                if (data[i][1] > dataMax) dataMax = data[i][1]
            }
            // Use profile range but expand if data goes outside
            var visMin = Math.min(minV, dataMin)
            var visMax = Math.max(maxV, dataMax)
            if (visMax === visMin) { visMax = visMin + 1 }

            var padL = 10, padR = 10, padT = 20, padB = 24
            var plotW = width - padL - padR
            var plotH = height - padT - padB

            // Fixed rolling time window: x runs 0 (oldest) … windowSecs (now),
            // so the chart always represents the last `windowSecs` seconds even
            // when less data is available.
            var t0 = 0
            var tRange = root.windowSecs
            if (tRange <= 0) tRange = 1

            function xOf(ts) { return padL + (ts - t0) / tRange * plotW }
            function yOf(v)  { return padT + (1 - (v - visMin) / (visMax - visMin)) * plotH }

            // Grid lines (3 horizontal)
            ctx.strokeStyle = "#333"
            ctx.lineWidth = 1
            for (var g = 0; g <= 2; g++) {
                var gv = visMin + g * (visMax - visMin) / 2
                var gy = yOf(gv)
                ctx.beginPath()
                ctx.moveTo(padL, gy)
                ctx.lineTo(padL + plotW, gy)
                ctx.stroke()
                ctx.fillStyle = "#555"
                ctx.font = "10px sans-serif"
                ctx.textAlign = "left"
                ctx.fillText(gv.toFixed(1), padL + 2, gy - 3)
            }

            // Line chart
            ctx.beginPath()
            ctx.moveTo(xOf(data[0][0]), yOf(data[0][1]))
            for (var d = 1; d < data.length; d++) {
                ctx.lineTo(xOf(data[d][0]), yOf(data[d][1]))
            }
            ctx.strokeStyle = "#4a90d9"
            ctx.lineWidth = 2
            ctx.lineJoin = "round"
            ctx.stroke()

            // Latest value label
            var lastVal = data[data.length - 1][1]
            var unit = prof ? prof.unit : ""
            ctx.fillStyle = "#FFFFFF"
            ctx.font = "bold 22px sans-serif"
            ctx.textAlign = "right"
            ctx.textBaseline = "top"
            ctx.fillText(
                (unit === "bar" ? lastVal.toFixed(2) : Math.round(lastVal).toString()) + " " + unit,
                padL + plotW, padT
            )

            // Sensor name label
            ctx.fillStyle = "#888"
            ctx.font = "11px sans-serif"
            ctx.textAlign = "left"
            ctx.fillText(prof ? prof.name : selectedSensorKey, padL + 2, padT)

            // Time-axis labels: window span on the left, "now" on the right
            var axisY = padT + plotH + 14
            var mins  = root.windowSecs / 60
            var spanLabel = "−" + (mins % 1 === 0 ? mins.toFixed(0) : mins.toFixed(1)) + " min"
            ctx.fillStyle = "#666"
            ctx.font = "10px sans-serif"
            ctx.textAlign = "left"
            ctx.fillText(spanLabel, padL + 2, axisY)
            ctx.textAlign = "right"
            ctx.fillText("now", padL + plotW, axisY)
        }
    }

    // ── No-data placeholder ───────────────────────────────────────────────────

    Text {
        anchors.centerIn: parent
        text: "Waiting for data..."
        color: "#555"
        font.pixelSize: 14
        visible: !menuActive && root.chartData.length < 2
    }

    // ── Menu overlay (sensor selector) ────────────────────────────────────────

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
                    text: modelData.unit
                    color: "#3a4a58"; font.pixelSize: 11; font.family: "monospace"
                    anchors.right: parent.right; anchors.rightMargin: 24
                    anchors.verticalCenter: parent.verticalCenter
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

    // ── Connections ───────────────────────────────────────────────────────────

    Connections {
        target: dashboard

        function onSensorValuesChanged(values) {
            root.refreshChart()
        }

        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== root.sectionIndex) return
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
