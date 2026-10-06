import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "transparent"

    property int sectionIndex: 0
    property var selectedSensors: ["oil_temperature", "water_temperature", "oil_pressure", "ambient_temperature"]
    property int menuCellIndex: 0

    property bool menuActive: {
        if (dashboard.gaugeMenuActive.length > sectionIndex)
            return dashboard.gaugeMenuActive[sectionIndex]
        return false
    }

    property var cachedValues: []
    property var cachedAvail: []   // per index: fresh reading present (else show "—")
    property var cachedByKey: ({})
    property var sensorProfilesList: []

    // Pit-wall mirror of this slot's menu: 4 cells + the sensor list cursor.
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

    function reportMenu() {
        if (!menuActive) { dashboard.report_ui("slot" + sectionIndex, null); return }
        var cells = [], items = []
        for (var c = 0; c < selectedSensors.length; c++) {
            var pi = profileIndexOf(selectedSensors[c])
            cells.push(pi >= 0 && sensorProfilesList[pi] ? sensorProfilesList[pi].name : String(selectedSensors[c]))
        }
        for (var i = 0; i < sensorProfilesList.length; i++) items.push(sensorProfilesList[i].name + (sensorProfilesList[i].unit ? "  " + sensorProfilesList[i].unit : ""))
        dashboard.report_ui("slot" + sectionIndex, { "kind": "cells", "title": "FOUR GAUGES", "cells": cells, "cell": menuCellIndex,
                                                     "items": items, "index": profileIndexOf(selectedSensors[menuCellIndex]) })
    }
    onMenuActiveChanged: reportMenu()
    onMenuCellIndexChanged: if (menuActive) reportMenu()
    onSelectedSensorsChanged: if (menuActive) reportMenu()

    Component.onCompleted: {
        cachedValues = dashboard.getSensorValues(); cachedAvail = dashboard.getSensorAvailable()
        cachedByKey = dashboard.sensorValuesByKey()
        buildSensorList()
        applySlotConfig()
    }

    function buildSensorList() {
        var list = dashboard.sensorList
        var result = []
        if (list) {
            for (var i = 0; i < list.length; i++) {
                result.push({
                    "name":           list[i].displayName,
                    "key":            list[i].key,
                    "sensorIndex":    list[i].sensorIndex,
                    "unit":           list[i].unit,
                    "min":            list[i].min,
                    "warning":        list[i].warning,
                    "alarm":          list[i].alarm,
                    "max":            list[i].max,
                    "alarmDirection": list[i].alarmDirection,
                    "byKey":          false
                })
            }
        }
        // Append OBD channels (RPM/throttle/etc.) — value looked up by key.
        var obd = dashboard.obdGaugeProfiles()
        if (obd) {
            for (var j = 0; j < obd.length; j++) {
                result.push({
                    "name":           obd[j].name,
                    "key":            obd[j].key,
                    "sensorIndex":    -1,
                    "unit":           obd[j].unit,
                    "min":            obd[j].min,
                    "warning":        obd[j].warning,
                    "alarm":          obd[j].alarm,
                    "max":            obd[j].max,
                    "alarmDirection": obd[j].alarmDirection,
                    "byKey":          true
                })
            }
        }
        sensorProfilesList = result
    }

    // The slot's Loader sets sectionIndex in onLoaded, i.e. AFTER
    // Component.onCompleted, which therefore read slot 0's config (issue #2).
    onSectionIndexChanged: applySlotConfig()

    function applySlotConfig() {
        var configs = dashboard.slotConfigs
        if (!configs || configs.length <= sectionIndex) return
        var cfg = configs[sectionIndex]
        if (!cfg || !cfg.config) return
        if (cfg.config.sensors && cfg.config.sensors.length >= 4)
            selectedSensors = cfg.config.sensors.slice(0, 4)
    }

    function getProfile(sensorKey) {
        for (var i = 0; i < sensorProfilesList.length; i++) {
            if (sensorProfilesList[i].key === sensorKey)
                return sensorProfilesList[i]
        }
        return null
    }

    function profileIndexOf(sensorKey) {
        for (var i = 0; i < sensorProfilesList.length; i++) {
            if (sensorProfilesList[i].key === sensorKey)
                return i
        }
        return 0
    }

    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: {
            var v = dashboard.getSensorValues()
            if (v && v.length > 0) cachedValues = v
            cachedAvail = dashboard.getSensorAvailable()
            cachedByKey = dashboard.sensorValuesByKey()
        }
    }

    // ── 2×2 gauge grid ────────────────────────────────────────────────────────
    Grid {
        id: gaugeGrid
        anchors.fill: parent
        anchors.margins: 3
        columns: 2
        rows: 2
        spacing: 3
        visible: !root.menuActive

        Repeater {
            model: 4
            delegate: Item {
                id: gaugeCell
                required property int index

                width:  (gaugeGrid.width  - gaugeGrid.spacing) / 2
                height: (gaugeGrid.height - gaugeGrid.spacing) / 2

                property var  prof: root.getProfile(root.selectedSensors[gaugeCell.index])
                property bool hasVal: {
                    var p = gaugeCell.prof
                    if (!p) return false
                    if (p.byKey) return root.cachedByKey[p.key] !== undefined
                    var idx = p.sensorIndex
                    return idx >= 0 && root.cachedAvail.length > idx && root.cachedAvail[idx] === true
                }
                property real val: {
                    var p = gaugeCell.prof
                    if (!p) return 0
                    if (!gaugeCell.hasVal) return p.min   // no reading → dial parked at min
                    if (p.byKey) {
                        var bv = root.cachedByKey[p.key]
                        return bv === undefined ? 0 : bv
                    }
                    var idx = p.sensorIndex
                    return (root.cachedValues.length > idx) ? root.cachedValues[idx] : 0
                }
                property color thresholdColor: {
                    var p = gaugeCell.prof
                    var v = gaugeCell.val
                    if (!p || !gaugeCell.hasVal) return "#666666"
                    var low = p.alarmDirection === "low"
                    if (low ? v <= p.alarm   : v >= p.alarm)   return "#FF3B30"
                    if (low ? v <= p.warning : v >= p.warning) return "#FFD60A"
                    return "#30D158"
                }

                Rectangle {
                    anchors.fill: parent
                    radius: 5
                    color: "#0e0e0e"
                    border.color: {
                        var v = gaugeCell.val
                        var p = gaugeCell.prof
                        if (!p || !gaugeCell.hasVal) return "#1f1f1f"
                        var low = p.alarmDirection === "low"
                        if (low ? v <= p.alarm   : v >= p.alarm)   return "#FF3B30"
                        if (low ? v <= p.warning : v >= p.warning) return "#FFD60A"
                        return "#1f1f1f"
                    }
                    border.width: {
                        var p = gaugeCell.prof
                        var v = gaugeCell.val
                        if (!p || !gaugeCell.hasVal) return 1
                        var low = p.alarmDirection === "low"
                        return (low ? v <= p.warning : v >= p.warning) ? 2 : 1
                    }

                    // Sensor name — top-left
                    Text {
                        anchors.top:        parent.top;   anchors.topMargin:  7
                        anchors.left:       parent.left;  anchors.leftMargin: 10
                        anchors.right:      parent.right; anchors.rightMargin: 10
                        text:  gaugeCell.prof ? gaugeCell.prof.name.toUpperCase() : "—"
                        color: gaugeCell.thresholdColor
                        font.pixelSize: 16; font.bold: true; font.letterSpacing: 1
                        elide: Text.ElideRight
                    }

                    // Value — large, centered
                    Text {
                        anchors.centerIn: parent
                        anchors.verticalCenterOffset: -6
                        text: {
                            var p = gaugeCell.prof
                            if (!p || !gaugeCell.hasVal) return "—"
                            var v = gaugeCell.val
                            return p.unit === "bar" ? v.toFixed(2) : Math.round(v).toString()
                        }
                        color: "#FFFFFF"
                        font.family: "AspireSCBlackOblique-Regular"
                        font.pixelSize: Math.min(parent.width, parent.height) * 0.36
                        font.bold: true
                    }

                    // Unit — below value
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.bottom: progressBg.top
                        anchors.bottomMargin: 5
                        text:  gaugeCell.prof ? gaugeCell.prof.unit : ""
                        color: "#555"
                        font.pixelSize: 9
                    }

                    // Progress bar track
                    Rectangle {
                        id: progressBg
                        anchors.bottom: parent.bottom; anchors.bottomMargin: 5
                        anchors.left:   parent.left;   anchors.leftMargin:   10
                        anchors.right:  parent.right;  anchors.rightMargin:  10
                        height: 3; radius: 1.5
                        color: "#252525"

                        // Progress fill
                        Rectangle {
                            radius: 1.5; height: parent.height
                            color: gaugeCell.thresholdColor
                            width: {
                                var p = gaugeCell.prof
                                var v = gaugeCell.val
                                if (!p || p.max === p.min) return 0
                                return progressBg.width * Math.min(1, Math.max(0, (v - p.min) / (p.max - p.min)))
                            }
                            Behavior on width { NumberAnimation { duration: 150 } }
                        }
                    }
                }
            }
        }
    }

    // ── Sensor-selector menu ──────────────────────────────────────────────────
    Rectangle {
        id: fgMenu
        anchors.fill: parent
        visible: root.menuActive
        color: "#0a0e14"

        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#0b1018" }
                GradientStop { position: 1.0; color: "#11171f" }
            }
        }

        // Header
        Item {
            id: menuHdr
            anchors.top: parent.top
            anchors.left: parent.left; anchors.right: parent.right
            height: 36

            Rectangle {
                id: fgBrand
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                width: 5; height: 16; color: "#E10600"
                transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
            }
            Text {
                anchors.left: fgBrand.right; anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                text: "GAUGE " + (root.menuCellIndex + 1) + " — SELECT SENSOR"
                color: "#FFFFFF"; font.pixelSize: 12; font.bold: true; font.letterSpacing: 2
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
                        running: fgMenu.visible; loops: Animation.Infinite
                        NumberAnimation { from: 0; to: parent.width - (parent.width * 0.34); duration: 2600; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 0; duration: 2600; easing.type: Easing.InOutSine }
                    }
                }
            }
        }

        // Cell selector pills
        Row {
            id: cellPills
            anchors.top: menuHdr.bottom; anchors.topMargin: 6
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 6

            Repeater {
                model: 4
                delegate: Rectangle {
                    required property int index
                    width: 26; height: 16; radius: 8
                    color:        index === root.menuCellIndex ? "#29ABE2" : "#11171f"
                    border.color: index === root.menuCellIndex ? "#29ABE2" : "#1e2a38"
                    border.width: 1
                    Text {
                        anchors.centerIn: parent
                        text:  (parent.index + 1).toString()
                        color: parent.index === root.menuCellIndex ? "#06121c" : "#566776"
                        font.pixelSize: 9; font.bold: true
                    }
                }
            }
        }

        ListView {
            id: sensorMenuList
            anchors.top: cellPills.bottom; anchors.topMargin: 6
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: menuHint.top
            anchors.leftMargin: 8; anchors.rightMargin: 8
            spacing: 2; clip: true
            model: root.sensorProfilesList
            currentIndex: root.profileIndexOf(root.selectedSensors[root.menuCellIndex])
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
                required property int    index
                required property var    modelData
                width: ListView.view.width; height: 34
                property bool current: index === sensorMenuList.currentIndex

                Text {
                    text:  modelData.name
                    color: parent.current ? "#FFFFFF" : "#5a6b7a"
                    font.pixelSize: 12; font.bold: parent.current
                    anchors.left: parent.left; anchors.leftMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    Behavior on color { ColorAnimation { duration: 120 } }
                }
                Text {
                    text:  root.liveText(modelData)
                    color: parent.current ? "#e8edf2" : "#3a4a58"; font.pixelSize: 11; font.family: "monospace"
                    anchors.right: parent.right; anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }

        Rectangle {
            id: menuHint
            anchors.bottom: parent.bottom
            anchors.left: parent.left; anchors.right: parent.right
            height: 22; color: "transparent"
            Rectangle { anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right; height: 1; color: "#1e2a38" }
            Text {
                anchors.centerIn: parent
                text: "◀▶  CELL      ▲▼  SENSOR      OK/CANCEL  CLOSE"
                color: "#3a4a58"; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1
            }
        }
    }

    // ── Button handling ───────────────────────────────────────────────────────
    Connections {
        target: dashboard

        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== root.sectionIndex) return
            if (dashboard.dashboardLevel !== 3 || !root.menuActive) return

            if (btn === "Left") {
                root.menuCellIndex = (root.menuCellIndex - 1 + 4) % 4
                sensorMenuList.currentIndex = root.profileIndexOf(root.selectedSensors[root.menuCellIndex])
            } else if (btn === "Right") {
                root.menuCellIndex = (root.menuCellIndex + 1) % 4
                sensorMenuList.currentIndex = root.profileIndexOf(root.selectedSensors[root.menuCellIndex])
            } else if (btn === "Up") {
                var ci = (sensorMenuList.currentIndex - 1 + root.sensorProfilesList.length) % root.sensorProfilesList.length
                sensorMenuList.currentIndex = ci
                var ns = root.selectedSensors.slice()
                ns[root.menuCellIndex] = root.sensorProfilesList[ci].key
                root.selectedSensors = ns
            } else if (btn === "Down") {
                var ci2 = (sensorMenuList.currentIndex + 1) % root.sensorProfilesList.length
                sensorMenuList.currentIndex = ci2
                var ns2 = root.selectedSensors.slice()
                ns2[root.menuCellIndex] = root.sensorProfilesList[ci2].key
                root.selectedSensors = ns2
            }
        }

        function onSensorListChanged() { root.buildSensorList() }
        function onSlotConfigsChanged() { root.applySlotConfig() }
    }
}
