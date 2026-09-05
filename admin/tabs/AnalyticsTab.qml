import QtQuick 6.8
import QtCharts
import QtLocation 6.8
import QtPositioning 6.8

Item {
    id: root
    anchors.fill: parent

    property var win: null

    function hasAdmin()  { return typeof admin !== "undefined" && admin !== null }
    function fmtTime(secs) {
        var h  = Math.floor(secs / 3600)
        var m  = Math.floor((secs % 3600) / 60)
        var s  = Math.floor(secs % 60)
        var t  = Math.floor((secs % 1) * 10)
        var mm = (m < 10 ? "0" : "") + m
        var ss = (s < 10 ? "0" : "") + s
        return (h > 0 ? (h + ":") : "") + mm + ":" + ss + "." + t
    }

    property int activeSubTab: 0
    readonly property var subTabs: ["Charts", "Lap Compare", "Replay"]

    component ABtn: Rectangle {
        id: _ab
        property string label: ""
        property color btnColor: "#2a2a2a"
        property bool active: false
        signal clicked()
        height: 34; radius: 5
        color: _abMa.containsMouse ? Qt.lighter(btnColor, 1.4) : (active ? Qt.lighter(btnColor, 1.6) : btnColor)
        border.color: active ? "#FFD700" : "#444"; border.width: active ? 2 : 1
        Text { text: parent.label; color: parent.active ? "#FFD700" : "#ccc"; font.pixelSize: 12; font.bold: parent.active; anchors.centerIn: parent }
        MouseArea { id: _abMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: _ab.clicked() }
    }

    component SLabel: Text { color: "#FFD700"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 2 }

    // Sub-tab bar
    Rectangle {
        id: analyticsSubBar
        anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
        height: 30; color: "#0d0d0d"
        Row {
            anchors.fill: parent
            Repeater {
                model: root.subTabs
                Rectangle {
                    required property int index; required property string modelData
                    width: 140; height: parent.height
                    color: root.activeSubTab === index ? "#1a1a1a" : "transparent"
                    Rectangle { anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right; height: 2; color: root.activeSubTab === index ? "#4a90d9" : "transparent" }
                    Text { text: modelData; anchors.centerIn: parent; color: root.activeSubTab === index ? "#4a90d9" : "#555"; font.pixelSize: 11; font.bold: root.activeSubTab === index }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: root.activeSubTab = index }
                }
            }
        }
    }

    // ── Sub 0: Charts ─────────────────────────────────────────────────────────
    Item {
        id: chartTabItem
        anchors.top: analyticsSubBar.bottom; anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        visible: root.activeSubTab === 0

        readonly property var serColors: ["#4a90d9", "#2ECC71", "#E74C3C", "#F39C12"]

        function refreshChart() {
            if (!root.hasAdmin()) return
            var keys   = admin.chartSeries
            var serArr = [s0, s1, s2, s3]
            var yMin   = 1e9, yMax = -1e9, hasData = false
            for (var i = 0; i < 4; i++) {
                var key = i < keys.length ? keys[i] : ""
                if (key === "") { serArr[i].visible = false; continue }
                serArr[i].visible = true
                var pts = admin.getChartPoints(key, 200)
                serArr[i].clear()
                for (var p = 0; p < pts.length; p++) {
                    serArr[i].append(pts[p][0], pts[p][1])
                    if (pts[p][1] < yMin) yMin = pts[p][1]
                    if (pts[p][1] > yMax) yMax = pts[p][1]
                    hasData = true
                }
            }
            if (hasData) {
                var pad = Math.max(0.5, (yMax - yMin) * 0.1)
                axisY.min = yMin - pad
                axisY.max = yMax + pad
            }
            axisX.max = admin.chartTimeWindow
            evtCanvas.requestPaint()
        }

        Timer {
            interval: 75
            running: root.visible && root.activeSubTab === 0 && root.hasAdmin() && !admin.chartPaused
            repeat: true
            onTriggered: chartTabItem.refreshChart()
        }

        Item {
            id: chartToolbar
            anchors { top: parent.top; topMargin: 6; left: parent.left; leftMargin: 8; right: parent.right; rightMargin: 8 }
            height: 28
            Row {
                anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter; spacing: 4
                Text { text: "WIN:"; color: "#555"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1; anchors.verticalCenter: parent.verticalCenter }
                Repeater {
                    model: [{l:"10s",v:10},{l:"60s",v:60},{l:"5m",v:300},{l:"30m",v:1800}]
                    ABtn { required property var modelData; label: modelData.l; height: 24; width: 40; active: root.hasAdmin() && admin.chartTimeWindow === modelData.v; onClicked: if (root.hasAdmin()) admin.setChartTimeWindow(modelData.v) }
                }
            }
            ABtn { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; label: root.hasAdmin() && admin.chartPaused ? "▶ LIVE" : "⏸ PAUSE"; height: 24; width: 70; btnColor: root.hasAdmin() && admin.chartPaused ? "#2a1010" : "#102210"; active: root.hasAdmin() && admin.chartPaused; onClicked: if (root.hasAdmin()) admin.toggleChartPause() }
        }

        Row {
            anchors { top: chartToolbar.bottom; topMargin: 4; left: parent.left; right: parent.right; bottom: parent.bottom; bottomMargin: 4 }
            spacing: 0

            // ── Channel picker ────────────────────────────────────────────────
            Rectangle {
                id: pickerCol
                width: 186; height: parent.height
                color: "#0b0b0b"
                border.color: "#181818"; border.width: 0

                Column {
                    anchors.fill: parent; anchors.margins: 6; spacing: 4

                    Text { text: "CHANNELS"; color: "#3a3a3a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2 }

                    Rectangle {
                        width: parent.width; height: 26; color: "#141414"; radius: 4; border.color: "#252525"; border.width: 1
                        TextInput {
                            id: chanSearch
                            anchors.fill: parent; anchors.margins: 6; color: "#ccc"; font.pixelSize: 11; clip: true
                            Text { visible: chanSearch.text.length === 0; text: "Filter channels..."; color: "#2a2a2a"; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                        }
                    }

                    ListView {
                        id: chanList
                        width: parent.width; height: parent.height - 56; clip: true; spacing: 2
                        model: {
                            var sl = dashboard.sensorList
                            var q  = chanSearch.text.toLowerCase()
                            if (q === "") return sl
                            var out = []
                            for (var i = 0; i < sl.length; i++) {
                                if (sl[i].displayName.toLowerCase().indexOf(q) >= 0 || sl[i].key.toLowerCase().indexOf(q) >= 0) out.push(sl[i])
                            }
                            return out
                        }
                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            width: chanList.width; height: 34; radius: 4
                            property var   cSeries: root.hasAdmin() ? admin.chartSeries : []
                            property int   slot:    { for (var k = 0; k < cSeries.length; k++) if (cSeries[k] === modelData.key) return k; return -1 }
                            property bool  active:  slot >= 0
                            property color lineCol: active ? chartTabItem.serColors[slot] : "#282828"
                            color: _chMa.containsMouse ? "#181818" : (active ? "#111c2a" : "#111111")
                            border.color: active ? lineCol : "transparent"; border.width: active ? 1 : 0
                            Behavior on color { ColorAnimation { duration: 80 } }

                            Rectangle {
                                visible: active
                                x: 0; width: 3; height: parent.height; radius: 2
                                color: parent.lineCol
                            }

                            Rectangle {
                                visible: active
                                anchors.right: parent.right; anchors.rightMargin: 6
                                anchors.verticalCenter: parent.verticalCenter
                                width: 16; height: 16; radius: 3
                                color: parent.lineCol
                                Text {
                                    anchors.centerIn: parent
                                    text: String.fromCharCode(65 + parent.parent.slot)
                                    color: "#000"; font.pixelSize: 9; font.bold: true
                                }
                            }

                            Column {
                                anchors.left: parent.left; anchors.leftMargin: active ? 10 : 7
                                anchors.right: parent.right; anchors.rightMargin: active ? 26 : 7
                                anchors.verticalCenter: parent.verticalCenter
                                spacing: 2
                                Text {
                                    text: modelData.displayName; width: parent.width
                                    color: active ? "#e8e8e8" : (_chMa.containsMouse ? "#888" : "#444")
                                    font.pixelSize: 11; font.bold: active; elide: Text.ElideRight
                                }
                                Text {
                                    visible: active
                                    text: modelData.key.replace(/_/g, " ")
                                    color: parent.parent.lineCol; opacity: 0.7
                                    font.pixelSize: 9; width: parent.width; elide: Text.ElideRight
                                }
                            }

                            MouseArea { id: _chMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (root.hasAdmin()) admin.toggleChartChannel(modelData.key) }
                        }
                    }
                }
            }

            Rectangle { width: 1; height: parent.height; color: "#181818" }

            // ── Chart area ────────────────────────────────────────────────────
            Item {
                id: chartArea
                width: parent.width - pickerCol.width - 1
                height: parent.height

                ChartView {
                    id: chartView
                    anchors.fill: parent; antialiasing: true
                    backgroundColor: "#0a0a0a"; legend.visible: false
                    margins { top: 4; bottom: 4; left: 0; right: 4 }
                    ValueAxis {
                        id: axisX; min: 0; max: 60; tickCount: 7
                        labelFormat: "%.0fs"
                        color: "#1e1e1e"; labelsColor: "#444"
                        gridLineColor: "#141414"; minorGridLineColor: "#0f0f0f"
                        labelsFont.pixelSize: 9
                        titleText: "Time (s)"; titleFont.pixelSize: 9
                    }
                    ValueAxis {
                        id: axisY; min: 0; max: 150; tickCount: 6
                        labelFormat: "%.1f"
                        color: "#1e1e1e"; labelsColor: "#555"
                        gridLineColor: "#141414"; minorGridLineColor: "#0f0f0f"
                        labelsFont.pixelSize: 9
                        titleVisible: false
                    }
                    LineSeries { id: s0; axisX: axisX; axisY: axisY; color: "#4a90d9"; width: 2; visible: false }
                    LineSeries { id: s1; axisX: axisX; axisY: axisY; color: "#2ECC71"; width: 2; visible: false }
                    LineSeries { id: s2; axisX: axisX; axisY: axisY; color: "#E74C3C"; width: 2; visible: false }
                    LineSeries { id: s3; axisX: axisX; axisY: axisY; color: "#F39C12"; width: 2; visible: false }
                }

                Row {
                    id: chartLegend
                    anchors.top: parent.top; anchors.topMargin: 6
                    anchors.left: parent.left; anchors.leftMargin: 46
                    spacing: 14; z: 8
                    Repeater {
                        model: root.hasAdmin() ? admin.chartSeries : []
                        Row {
                            required property string modelData
                            required property int index
                            spacing: 5
                            Rectangle {
                                width: 18; height: 3; radius: 1.5
                                color: chartTabItem.serColors[index]
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            Text {
                                text: {
                                    var sl = dashboard.sensorList
                                    for (var i = 0; i < sl.length; i++) if (sl[i].key === modelData) return sl[i].displayName
                                    return modelData
                                }
                                color: chartTabItem.serColors[index]; font.pixelSize: 9; font.bold: true
                            }
                        }
                    }
                }

                Text { anchors.centerIn: parent; visible: root.hasAdmin() && admin.chartSeries.length === 0; text: "Select channels from the list\nto plot them here"; color: "#2a2a2a"; font.pixelSize: 12; horizontalAlignment: Text.AlignHCenter }

                Canvas {
                    id: evtCanvas
                    anchors.fill: parent; z: 5
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)
                        if (!root.hasAdmin()) return
                        var evts = admin.getChartEvents()
                        if (!evts || evts.length === 0) return
                        var pa = chartView.plotArea
                        var tw = admin.chartTimeWindow
                        if (tw <= 0) return
                        ctx.lineWidth = 1
                        for (var i = 0; i < evts.length; i++) {
                            var ev = evts[i]
                            var px = pa.x + (ev.x_offset / tw) * pa.width
                            if (px < pa.x || px > pa.x + pa.width) continue
                            var col = ev.type === "lap" ? "#4a90d9" : ev.type === "driver_change" ? "#2ECC71" : "#FFD700"
                            ctx.strokeStyle = col; ctx.setLineDash([2, 4])
                            ctx.beginPath(); ctx.moveTo(px, pa.y + 14); ctx.lineTo(px, pa.y + pa.height); ctx.stroke()
                            ctx.setLineDash([]); ctx.font = "bold 7px sans-serif"; ctx.fillStyle = col; ctx.textAlign = "center"
                            ctx.fillText(ev.label, px, pa.y + 10)
                        }
                    }
                }

                Canvas {
                    id: crosshairCanvas
                    anchors.fill: parent; z: 6
                    property real crossX: -1
                    onPaint: {
                        var ctx = getContext("2d")
                        ctx.clearRect(0, 0, width, height)
                        if (crossX < 0) return
                        var pa = chartView.plotArea
                        if (crossX < pa.x || crossX > pa.x + pa.width) return
                        ctx.strokeStyle = "#ffffff"; ctx.globalAlpha = 0.25; ctx.lineWidth = 1; ctx.setLineDash([])
                        ctx.beginPath(); ctx.moveTo(crossX, pa.y); ctx.lineTo(crossX, pa.y + pa.height); ctx.stroke()
                        ctx.globalAlpha = 1.0
                    }
                }

                MouseArea {
                    id: chartMouse
                    anchors.fill: chartView; hoverEnabled: true; z: 10
                    onContainsMouseChanged: {
                        if (!containsMouse) {
                            chartTooltip.visible = false
                            crosshairCanvas.crossX = -1
                            crosshairCanvas.requestPaint()
                        }
                    }
                    onPositionChanged: {
                        if (!containsMouse) return
                        var serArr = [s0, s1, s2, s3]
                        var ref = null
                        for (var i = 0; i < 4; i++) { if (serArr[i].visible && serArr[i].count > 0) { ref = serArr[i]; break } }
                        if (!ref) { chartTooltip.visible = false; crosshairCanvas.crossX = -1; crosshairCanvas.requestPaint(); return }
                        var pt = chartView.mapToValue(Qt.point(mouseX, mouseY), ref)
                        if (pt.x < axisX.min || pt.x > axisX.max) { chartTooltip.visible = false; crosshairCanvas.crossX = -1; crosshairCanvas.requestPaint(); return }
                        var keys = root.hasAdmin() ? admin.chartSeries : []
                        var sl   = dashboard.sensorList
                        var lines = []
                        for (var j = 0; j < 4; j++) {
                            if (!serArr[j].visible || serArr[j].count === 0 || j >= keys.length) continue
                            var bestY = null, bestD = 1e9
                            for (var p = 0; p < serArr[j].count; p++) { var sp = serArr[j].at(p); var d = Math.abs(sp.x - pt.x); if (d < bestD) { bestD = d; bestY = sp.y } }
                            if (bestY !== null) {
                                var dname = keys[j]
                                for (var k = 0; k < sl.length; k++) { if (sl[k].key === keys[j]) { dname = sl[k].displayName; break } }
                                lines.push({name: dname, val: bestY.toFixed(2), color: chartTabItem.serColors[j]})
                            }
                        }
                        crosshairCanvas.crossX = mouseX
                        crosshairCanvas.requestPaint()
                        ttTimeText2.text = pt.x.toFixed(1) + "s"
                        ttBodyRepeater.model = lines
                        chartTooltip.visible = lines.length > 0
                        chartTooltip.x = Math.min(mouseX + 14, chartArea.width - chartTooltip.width - 5)
                        chartTooltip.y = Math.max(5, mouseY - Math.round(chartTooltip.height / 2))
                    }
                }

                Rectangle {
                    id: chartTooltip
                    visible: false; z: 20
                    width: Math.max(100, ttTimeText2.implicitWidth + 24)
                    height: ttTimeText2.implicitHeight + (ttBodyRepeater.count * 18) + 20
                    color: "#111a22"; radius: 4; border.color: "#4a90d9"; border.width: 1
                    Column {
                        anchors.fill: parent; anchors.margins: 8; spacing: 4
                        Text { id: ttTimeText2; text: ""; color: "#666"; font.pixelSize: 9 }
                        Repeater {
                            id: ttBodyRepeater
                            delegate: Row {
                                required property var modelData
                                spacing: 5
                                Rectangle { width: 8; height: 8; radius: 2; color: modelData.color; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: modelData.name + ": " + modelData.val; color: "#eee"; font.pixelSize: 10; font.family: "monospace" }
                            }
                        }
                    }
                }
            }
        }
    }

    // ── Sub 1: Lap Compare ────────────────────────────────────────────────────
    Item {
        id: lapCompareItem
        anchors.top: analyticsSubBar.bottom; anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        visible: root.activeSubTab === 1

        property var selectedLaps: []
        property string compareKey: ""

        Row {
            anchors.fill: parent; spacing: 0

            Item {
                width: 220; height: parent.height

                Column {
                    anchors.fill: parent; anchors.margins: 12; spacing: 8

                    SLabel { text: "SELECT LAPS" }
                    ListView {
                        width: parent.width; height: 180; clip: true; spacing: 1
                        model: root.hasAdmin() ? admin.lapTimes : []
                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            property int lapNum: index + 1
                            property bool sel: lapCompareItem.selectedLaps.indexOf(lapNum) >= 0
                            width: parent.width; height: 26; radius: 3
                            color: sel ? "#1a2535" : "#181818"
                            border.color: sel ? "#4a90d9" : "transparent"; border.width: 1
                            Row {
                                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 8
                                Text { text: "L" + lapNum; color: sel ? "#4a90d9" : "#666"; font.pixelSize: 11; width: 30; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: root.fmtTime(modelData.split); color: sel ? "#fff" : "#888"; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: modelData.driver || ""; color: sel ? "#4a90d9" : "#555"; font.pixelSize: 10; anchors.verticalCenter: parent.verticalCenter }
                            }
                            MouseArea {
                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                onClicked: {
                                    var copy = lapCompareItem.selectedLaps.slice()
                                    var idx = copy.indexOf(lapNum)
                                    if (idx >= 0) copy.splice(idx, 1)
                                    else if (copy.length < 4) copy.push(lapNum)
                                    lapCompareItem.selectedLaps = copy
                                }
                            }
                        }
                    }

                    Rectangle { height: 1; color: "#222"; anchors.left: parent.left; anchors.right: parent.right }
                    SLabel { text: "CHANNEL" }
                    ListView {
                        width: parent.width; height: 160; clip: true; spacing: 1
                        model: dashboard.sensorList
                        delegate: Rectangle {
                            required property var modelData
                            property bool sel: lapCompareItem.compareKey === modelData.key
                            width: parent.width; height: 24; radius: 3
                            color: sel ? "#131d28" : "#181818"
                            border.color: sel ? "#4a90d9" : "transparent"; border.width: 1
                            Text { text: modelData.displayName; color: sel ? "#4a90d9" : "#666"; font.pixelSize: 10; font.bold: sel; anchors.left: parent.left; anchors.leftMargin: 8; anchors.verticalCenter: parent.verticalCenter }
                            MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: lapCompareItem.compareKey = modelData.key }
                        }
                    }
                }
            }

            Rectangle { width: 1; height: parent.height; color: "#222" }

            Item {
                width: parent.width - 220 - 1; height: parent.height

                Column {
                    anchors.centerIn: parent; spacing: 16; visible: lapCompareItem.selectedLaps.length === 0 || lapCompareItem.compareKey === ""
                    Text { text: lapCompareItem.selectedLaps.length === 0 ? "Select laps to compare" : "Select a channel"; color: "#2a2a2a"; font.pixelSize: 14; anchors.horizontalCenter: parent.horizontalCenter }
                    Text { text: "Choose up to 4 laps and one channel\nfrom the left panel"; color: "#1a1a1a"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; anchors.horizontalCenter: parent.horizontalCenter }
                }

                Column {
                    anchors.fill: parent; anchors.margins: 14; spacing: 8
                    visible: lapCompareItem.selectedLaps.length > 0 && lapCompareItem.compareKey !== ""

                    SLabel { text: "LAP COMPARISON — " + lapCompareItem.compareKey.toUpperCase().replace(/_/g, " ") }

                    Row {
                        spacing: 0; width: parent.width
                        Text { text: "LAP"; color: "#444"; font.pixelSize: 11; width: 50 }
                        Text { text: "DRIVER"; color: "#444"; font.pixelSize: 11; width: 120 }
                        Text { text: "SPLIT"; color: "#444"; font.pixelSize: 11; width: 100 }
                        Text { text: "DIFF"; color: "#444"; font.pixelSize: 11; width: 80 }
                    }
                    Rectangle { width: parent.width; height: 1; color: "#222" }

                    Repeater {
                        model: {
                            if (!root.hasAdmin()) return []
                            var allLaps = admin.lapTimes
                            var out = []
                            var bestSplit = null
                            for (var i = 0; i < lapCompareItem.selectedLaps.length; i++) {
                                var ln = lapCompareItem.selectedLaps[i]
                                if (ln >= 1 && ln <= allLaps.length) {
                                    var ldata = allLaps[ln - 1]
                                    if (bestSplit === null || ldata.split < bestSplit) bestSplit = ldata.split
                                    out.push({lapNum: ln, data: ldata, best: false})
                                }
                            }
                            for (var j = 0; j < out.length; j++) { if (out[j].data.split === bestSplit) out[j].best = true }
                            return out
                        }
                        delegate: Rectangle {
                            required property var modelData
                            required property int index
                            width: parent.width; height: 36; radius: 3
                            color: modelData.best ? "#181e14" : (index % 2 === 0 ? "#181818" : "#141414")
                            border.color: modelData.best ? "#2ECC71" : "transparent"; border.width: 1
                            Row {
                                anchors.fill: parent; anchors.leftMargin: 0; spacing: 0
                                Text { text: "L" + modelData.lapNum; color: modelData.best ? "#2ECC71" : "#666"; font.pixelSize: 12; font.bold: modelData.best; width: 50; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: modelData.data.driver || ""; color: "#aaa"; font.pixelSize: 11; width: 120; elide: Text.ElideRight; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: root.fmtTime(modelData.data.split); color: modelData.best ? "#2ECC71" : "#fff"; font.pixelSize: 12; font.bold: true; width: 100; anchors.verticalCenter: parent.verticalCenter }
                                Text { text: modelData.best ? "BEST" : ""; color: "#2ECC71"; font.pixelSize: 10; font.bold: true; width: 80; anchors.verticalCenter: parent.verticalCenter }
                            }
                        }
                    }

                    Text {
                        text: "Note: Full telemetry overlay (per-lap channel data) requires\nlap-indexed data storage — coming in a future update."
                        color: "#2a2a2a"; font.pixelSize: 10; wrapMode: Text.WordWrap; width: parent.width
                    }
                }
            }
        }
    }

    // ── Sub 2: Replay ─────────────────────────────────────────────────────────
    Item {
        id: replayItem
        anchors.top: analyticsSubBar.bottom; anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        visible: root.activeSubTab === 2

        Row {
            anchors.fill: parent; spacing: 0

            // ── Left: session picker + channel picker ─────────────────────────
            Rectangle {
                id: rLeftCol
                width: 220; height: parent.height
                color: "#0b0b0b"; clip: true

                Flickable {
                    anchors.fill: parent
                    contentHeight: rInner.implicitHeight + 16
                    contentWidth: width
                    flickableDirection: Flickable.VerticalFlick
                    clip: true

                    Column {
                        id: rInner
                        x: 8; y: 8
                        width: parent.width - 16
                        spacing: 6

                        Text { text: "SESSIONS"; color: "#3a3a3a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2 }

                        Rectangle {
                            id: rSessionRect
                            width: parent.width; height: 150
                            color: "#0a0a0a"; border.color: "#333"; border.width: 1; radius: 4; clip: true

                            property var sessions: []
                            property int selectedIdx: -1

                            Component.onCompleted: sessions = dashboard.getSessionFiles()

                            Connections {
                                target: dashboard
                                function onReplayChanged() {
                                    if (!dashboard.replayActive)
                                        rSessionRect.sessions = dashboard.getSessionFiles()
                                }
                            }

                            ListView {
                                anchors.fill: parent; anchors.margins: 2
                                clip: true; spacing: 1
                                model: rSessionRect.sessions
                                delegate: Rectangle {
                                    required property var modelData
                                    required property int index
                                    width: ListView.view.width; height: 34; radius: 3
                                    color: rSessionRect.selectedIdx === index ? "#1a2a1a"
                                         : index % 2 === 0 ? "#121212" : "#0e0e0e"
                                    border.color: rSessionRect.selectedIdx === index ? "#2ECC71" : "transparent"; border.width: 1
                                    Column {
                                        anchors.left: parent.left; anchors.leftMargin: 6
                                        anchors.right: parent.right; anchors.rightMargin: 6
                                        anchors.verticalCenter: parent.verticalCenter
                                        spacing: 2
                                        Text {
                                            text: {
                                                if (!modelData.started_ts) return "—"
                                                var d = new Date(modelData.started_ts * 1000)
                                                return (d.getMonth()+1) + "/" + d.getDate() + " " +
                                                       (d.getHours() < 10 ? "0" : "") + d.getHours() + ":" +
                                                       (d.getMinutes() < 10 ? "0" : "") + d.getMinutes()
                                            }
                                            color: "#fff"; font.pixelSize: 11; font.bold: true
                                        }
                                        Text {
                                            text: modelData.driver || modelData.track || modelData.filename || "—"
                                            color: "#555"; font.pixelSize: 9; elide: Text.ElideRight; width: parent.width
                                        }
                                    }
                                    MouseArea { anchors.fill: parent; onClicked: rSessionRect.selectedIdx = index }
                                }
                            }
                        }

                        // Speed + play/stop
                        Row {
                            id: rPlayRow
                            spacing: 6
                            property var speeds: [1.0, 2.0, 5.0]
                            property int speedIdx: 0

                            Rectangle {
                                width: 44; height: 28; radius: 4; color: "#1a1a2e"
                                border.color: "#4a4a8a"; border.width: 1
                                Text { anchors.centerIn: parent; text: rPlayRow.speeds[rPlayRow.speedIdx].toFixed(0) + "×"; color: "#aaa"; font.pixelSize: 11; font.bold: true }
                                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: rPlayRow.speedIdx = (rPlayRow.speedIdx + 1) % rPlayRow.speeds.length }
                            }

                            Rectangle {
                                width: 120; height: 28; radius: 4
                                color: dashboard.replayActive ? "#1e0808" : "#081e08"
                                border.color: dashboard.replayActive ? "#E74C3C" : "#2ECC71"; border.width: 1
                                Row {
                                    anchors.centerIn: parent; spacing: 5
                                    Text { text: dashboard.replayActive ? "■" : "▶"; color: dashboard.replayActive ? "#E74C3C" : "#2ECC71"; font.pixelSize: 12; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
                                    Text { text: dashboard.replayActive ? "STOP" : "PLAY"; color: "#fff"; font.pixelSize: 11; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
                                }
                                MouseArea {
                                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    onClicked: {
                                        if (dashboard.replayActive) {
                                            dashboard.stopReplay()
                                        } else {
                                            var idx = rSessionRect.selectedIdx
                                            if (idx >= 0 && idx < rSessionRect.sessions.length)
                                                dashboard.startReplay(rSessionRect.sessions[idx].path, rPlayRow.speeds[rPlayRow.speedIdx])
                                        }
                                    }
                                }
                            }
                        }

                        // Progress bar
                        Rectangle {
                            width: parent.width; height: 6; color: "#111"; radius: 3
                            visible: dashboard.replayActive || dashboard.replayProgress > 0
                            Rectangle {
                                width: parent.width * dashboard.replayProgress
                                height: parent.height; color: "#4a90d9"; radius: 3
                                Behavior on width { NumberAnimation { duration: 200 } }
                            }
                        }

                        // Status row
                        Row {
                            spacing: 6; visible: dashboard.replayActive
                            Rectangle { width: 6; height: 6; radius: 3; color: "#4a90d9"; anchors.verticalCenter: parent.verticalCenter }
                            Text { text: "Replaying " + (dashboard.replayProgress * 100).toFixed(0) + "%"; color: "#4a90d9"; font.pixelSize: 9 }
                        }

                        Rectangle { width: parent.width; height: 1; color: "#252525" }
                        Text { text: "CHANNELS"; color: "#3a3a3a"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 2 }

                        // Channel picker — shares admin.chartSeries with Charts tab
                        Column {
                            width: parent.width; spacing: 2
                            Repeater {
                                model: dashboard.sensorList
                                Rectangle {
                                    required property var modelData
                                    required property int index
                                    width: rInner.width; height: 26; radius: 3
                                    property var   cSeries: root.hasAdmin() ? admin.chartSeries : []
                                    property int   slot:    { for (var k = 0; k < cSeries.length; k++) if (cSeries[k] === modelData.key) return k; return -1 }
                                    property bool  active:  slot >= 0
                                    property color lineCol: active ? chartTabItem.serColors[slot] : "#282828"
                                    color: _rCh.containsMouse ? "#181818" : (active ? "#111c2a" : "#111111")
                                    border.color: active ? lineCol : "transparent"; border.width: active ? 1 : 0
                                    Rectangle { visible: active; x: 0; width: 3; height: parent.height; radius: 2; color: parent.lineCol }
                                    Rectangle {
                                        visible: active; anchors.right: parent.right; anchors.rightMargin: 4
                                        anchors.verticalCenter: parent.verticalCenter; width: 14; height: 14; radius: 3; color: parent.lineCol
                                        Text { anchors.centerIn: parent; text: String.fromCharCode(65 + parent.parent.slot); color: "#000"; font.pixelSize: 8; font.bold: true }
                                    }
                                    Text {
                                        anchors.left: parent.left; anchors.leftMargin: active ? 8 : 6
                                        anchors.right: parent.right; anchors.rightMargin: active ? 22 : 6
                                        anchors.verticalCenter: parent.verticalCenter
                                        text: modelData.displayName
                                        color: active ? "#e8e8e8" : (_rCh.containsMouse ? "#888" : "#444")
                                        font.pixelSize: 10; font.bold: active; elide: Text.ElideRight
                                    }
                                    MouseArea { id: _rCh; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: if (root.hasAdmin()) admin.toggleChartChannel(modelData.key) }
                                }
                            }
                        }

                    } // Column rInner
                } // Flickable
            } // rLeftCol

            Rectangle { width: 1; height: parent.height; color: "#181818" }

            // ── Right: chart (top) + map (bottom) ────────────────────────────
            Item {
                id: rRightCol
                width: parent.width - rLeftCol.width - 1
                height: parent.height

                // Chart — top 55%
                Item {
                    id: rChartItem
                    anchors.top: parent.top
                    anchors.left: parent.left; anchors.right: parent.right
                    height: Math.round(parent.height * 0.55)

                    ChartView {
                        id: rChartView
                        anchors.fill: parent; antialiasing: true
                        backgroundColor: "#0a0a0a"; legend.visible: false
                        margins { top: 4; bottom: 4; left: 0; right: 4 }
                        ValueAxis {
                            id: rAxisX; min: 0; max: 60; tickCount: 7
                            labelFormat: "%.0fs"; color: "#1e1e1e"; labelsColor: "#444"
                            gridLineColor: "#141414"; minorGridLineColor: "#0f0f0f"
                            labelsFont.pixelSize: 9; titleText: "Time (s)"; titleFont.pixelSize: 9
                        }
                        ValueAxis {
                            id: rAxisY; min: 0; max: 150; tickCount: 5
                            color: "#1e1e1e"; labelsColor: "#555"
                            gridLineColor: "#141414"; minorGridLineColor: "#0f0f0f"
                            labelsFont.pixelSize: 9; titleVisible: false
                        }
                        LineSeries { id: rs0; axisX: rAxisX; axisY: rAxisY; color: "#4a90d9"; width: 2; visible: false }
                        LineSeries { id: rs1; axisX: rAxisX; axisY: rAxisY; color: "#2ECC71"; width: 2; visible: false }
                        LineSeries { id: rs2; axisX: rAxisX; axisY: rAxisY; color: "#E74C3C"; width: 2; visible: false }
                        LineSeries { id: rs3; axisX: rAxisX; axisY: rAxisY; color: "#F39C12"; width: 2; visible: false }
                    }

                    // Channel legend
                    Row {
                        anchors.top: parent.top; anchors.topMargin: 6
                        anchors.left: parent.left; anchors.leftMargin: 46
                        spacing: 14; z: 8
                        Repeater {
                            model: root.hasAdmin() ? admin.chartSeries : []
                            Row {
                                required property string modelData; required property int index
                                spacing: 5
                                Rectangle { width: 18; height: 3; radius: 1.5; color: chartTabItem.serColors[index]; anchors.verticalCenter: parent.verticalCenter }
                                Text {
                                    text: {
                                        var sl = dashboard.sensorList
                                        for (var i = 0; i < sl.length; i++) if (sl[i].key === modelData) return sl[i].displayName
                                        return modelData
                                    }
                                    color: chartTabItem.serColors[index]; font.pixelSize: 9; font.bold: true
                                }
                            }
                        }
                    }

                    // Replay status badge
                    Rectangle {
                        visible: dashboard.replayActive
                        anchors.top: parent.top; anchors.right: parent.right
                        anchors.topMargin: 6; anchors.rightMargin: 8; z: 10
                        width: 72; height: 16; radius: 3; color: "#0d1a2a"; border.color: "#4a90d9"
                        Text { anchors.centerIn: parent; text: "◉ REPLAY"; color: "#4a90d9"; font.pixelSize: 8; font.bold: true }
                    }

                    Text { anchors.centerIn: parent; visible: root.hasAdmin() && admin.chartSeries.length === 0; text: "Select channels from the list"; color: "#2a2a2a"; font.pixelSize: 11 }
                }

                // Divider
                Rectangle {
                    id: rDivider
                    anchors.top: rChartItem.bottom
                    width: parent.width; height: 1; color: "#181818"
                }

                // Map — bottom 45%
                Item {
                    id: rMapItem
                    anchors.top: rDivider.bottom
                    anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom

                    Map {
                        id: replayMap
                        anchors.fill: parent
                        plugin: Plugin {
                            name: "osm"
                            PluginParameter { name: "osm.mapping.providersrepository.disabled"; value: "true" }
                            PluginParameter { name: "osm.useragent";              value: "DashboardApp/1.0" }
                            PluginParameter { name: "osm.mapping.custom.host";    value: "https://tile.openstreetmap.org/" }
                            PluginParameter { name: "osm.mapping.custom.min.zoom"; value: "0" }
                            PluginParameter { name: "osm.mapping.custom.max.zoom"; value: "19" }
                        }
                        zoomLevel: 15
                        center: QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)

                        function _applyMapType() {
                            if (supportedMapTypes.length === 0) return
                            for (var i = 0; i < supportedMapTypes.length; i++) {
                                if (supportedMapTypes[i].name.toLowerCase().indexOf("custom") >= 0) {
                                    activeMapType = supportedMapTypes[i]; return
                                }
                            }
                            activeMapType = supportedMapTypes[supportedMapTypes.length - 1]
                        }
                        onSupportedMapTypesChanged: _applyMapType()
                        Component.onCompleted: _applyMapType()
                        Timer { interval: 400; running: true; repeat: false; onTriggered: replayMap._applyMapType() }

                        // Car position dot
                        MapQuickItem {
                            anchorPoint.x: 8; anchorPoint.y: 8
                            coordinate: QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)
                            sourceItem: Rectangle {
                                width: 14; height: 14; radius: 7
                                color: dashboard.replayActive ? "#4a90d9" : (dashboard.gpsFix ? "#2ECC71" : "#888")
                                border.color: "white"; border.width: 2
                            }
                        }
                    }

                    // Zoom controls
                    Row {
                        anchors.bottom: parent.bottom; anchors.right: parent.right
                        anchors.margins: 6; spacing: 4; z: 10
                        Rectangle { width: 26; height: 26; radius: 4; color: "#cc111111"; border.color: "#555"
                            Text { anchors.centerIn: parent; text: "+"; color: "#fff"; font.pixelSize: 14; font.bold: true }
                            MouseArea { anchors.fill: parent; onClicked: replayMap.zoomLevel = Math.min(19, replayMap.zoomLevel + 1) }
                        }
                        Rectangle { width: 26; height: 26; radius: 4; color: "#cc111111"; border.color: "#555"
                            Text { anchors.centerIn: parent; text: "−"; color: "#fff"; font.pixelSize: 14; font.bold: true }
                            MouseArea { anchors.fill: parent; onClicked: replayMap.zoomLevel = Math.max(1, replayMap.zoomLevel - 1) }
                        }
                        Rectangle { width: 42; height: 26; radius: 4; color: "#cc111111"; border.color: "#555"
                            Text { anchors.centerIn: parent; text: "⊙ CTR"; color: "#ccc"; font.pixelSize: 9; font.bold: true }
                            MouseArea { anchors.fill: parent; onClicked: replayMap.center = QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon) }
                        }
                    }

                    // Replay progress strip along top of map
                    Rectangle {
                        anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
                        height: 4; z: 5; color: "#80111111"
                        visible: dashboard.replayActive || dashboard.replayProgress > 0
                        Rectangle {
                            width: parent.width * dashboard.replayProgress; height: parent.height; color: "#4a90d9"
                            Behavior on width { NumberAnimation { duration: 200 } }
                        }
                    }
                }

                // Chart refresh + map auto-follow timer (only active on Replay subtab)
                Timer {
                    interval: 75
                    running: root.visible && root.activeSubTab === 2 && root.hasAdmin()
                    repeat: true
                    onTriggered: {
                        if (!root.hasAdmin()) return
                        var keys   = admin.chartSeries
                        var serArr = [rs0, rs1, rs2, rs3]
                        var yMin   = 1e9, yMax = -1e9, hasData = false
                        for (var i = 0; i < 4; i++) {
                            var key = i < keys.length ? keys[i] : ""
                            if (key === "") { serArr[i].visible = false; continue }
                            serArr[i].visible = true
                            var pts = admin.getChartPoints(key, 200)
                            serArr[i].clear()
                            for (var p = 0; p < pts.length; p++) {
                                serArr[i].append(pts[p][0], pts[p][1])
                                if (pts[p][1] < yMin) yMin = pts[p][1]
                                if (pts[p][1] > yMax) yMax = pts[p][1]
                                hasData = true
                            }
                        }
                        if (hasData) {
                            var pad = Math.max(0.5, (yMax - yMin) * 0.1)
                            rAxisY.min = yMin - pad; rAxisY.max = yMax + pad
                        }
                        rAxisX.max = admin.chartTimeWindow
                        // Auto-center map while replay is running
                        if (dashboard.replayActive && dashboard.currentLat !== 0)
                            replayMap.center = QtPositioning.coordinate(dashboard.currentLat, dashboard.currentLon)
                    }
                }

            } // rRightCol
        } // Row
    } // replayItem
}
