import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "transparent"

    property int sectionIndex: 0

    // Which 6 sensor indices to display (from central registry)
    property var selectedSensors: [0, 1, 2, 3, 4, 5]

    property var cachedValues: []

    property var cachedAvail: []   // per index: fresh reading present (else show "—")
    Component.onCompleted: { cachedValues = dashboard.getSensorValues(); cachedAvail = dashboard.getSensorAvailable(); applySlotConfig() }

    property bool menuActive: {
        if (dashboard.gaugeMenuActive.length > sectionIndex) {
            return dashboard.gaugeMenuActive[sectionIndex]
        }
        return false
    }

    // Menu state
    property int menuSlotIndex: 0  // Which of the 6 slots is selected in menu

    // Pit-wall mirror of this slot's menu: the 6 cells (current sensor names) + cursor.
    function reportMenu() {
        if (!menuActive) { dashboard.report_ui("slot" + sectionIndex, null); return }
        var names = []
        var list = dashboard.sensorList || []
        for (var i = 0; i < selectedSensors.length; i++) {
            var p = list[selectedSensors[i]]
            names.push(p ? (p.displayName || p.name || ("Index " + selectedSensors[i])) : ("Index " + selectedSensors[i]))
        }
        dashboard.report_ui("slot" + sectionIndex, { "kind": "cells", "title": "SIX DATA", "cells": names, "cell": menuSlotIndex })
    }
    onMenuActiveChanged: reportMenu()
    onMenuSlotIndexChanged: if (menuActive) reportMenu()
    onSelectedSensorsChanged: if (menuActive) reportMenu()

    // Component.onCompleted moved above to also init cachedValues

    // The slot's Loader sets sectionIndex in onLoaded, i.e. AFTER
    // Component.onCompleted, which therefore read slot 0's config (issue #2).
    onSectionIndexChanged: applySlotConfig()

    function applySlotConfig() {
        var configs = dashboard.slotConfigs
        if (!configs || configs.length <= sectionIndex) return
        var cfg = configs[sectionIndex]
        if (!cfg || !cfg.config) return
        if (cfg.config.sensors && cfg.config.sensors.length === 6) {
            selectedSensors = cfg.config.sensors
        }
    }

    function getSensorProfile(sensorIdx) {
        var list = dashboard.sensorList
        if (!list) return null
        for (var i = 0; i < list.length; i++) {
            if (list[i].sensorIndex === sensorIdx) return list[i]
        }
        return null
    }

    function valueColor(value, warning, alarm, direction) {
        var low = direction === "low"
        if (low ? value <= alarm   : value >= alarm)   return "#E74C3C"
        if (low ? value <= warning : value >= warning) return "#F39C12"
        return "#4758a8"
    }

    function barFraction(value, minVal, maxVal) {
        if (maxVal <= minVal) return 0
        var f = (value - minVal) / (maxVal - minVal)
        if (f < 0) f = 0
        if (f > 1) f = 1
        return f
    }

    // === MAIN VIEW ===
    Item {
        id: mainContent
        anchors.fill: parent
        anchors.margins: 6
        visible: !menuActive

        Column {
            anchors.fill: parent
            spacing: 2

            Repeater {
                model: 6
                delegate: Item {
                    required property int index
                    width: parent.width
                    height: (mainContent.height - 10) / 6

                    property int sIdx: root.selectedSensors[index]
                    property var prof: getSensorProfile(sIdx)
                    property real sValue: root.cachedValues.length > sIdx ? root.cachedValues[sIdx] : 0
                    property bool sAvail: root.cachedAvail.length > sIdx && root.cachedAvail[sIdx] === true
                    property string displayName: prof ? prof.displayName : ("Sensor " + sIdx)
                    property string unit: prof ? prof.unit : ""
                    property real minVal: prof ? prof.min : 0
                    property real maxVal: prof ? prof.max : 100
                    property real warnVal: prof ? prof.warning : 80
                    property real alarmVal: prof ? prof.alarm : 90
                    property string dirVal: prof ? prof.alarmDirection : "high"

                    // Sensor name (left)
                    Text {
                        id: nameText
                        text: displayName
                        color: "#999"
                        font.pixelSize: Math.max(11, parent.height * 0.22)
                        font.bold: true
                        anchors.left: parent.left
                        anchors.leftMargin: 8
                        anchors.top: parent.top
                        anchors.topMargin: 2
                    }

                    // Value + unit (right)
                    Text {
                        id: valueText
                        text: {
                            if (!sAvail) return "—"
                            if (unit === "bar") return sValue.toFixed(2) + " " + unit
                            return Math.round(sValue) + " " + unit
                        }
                        color: sAvail ? valueColor(sValue, warnVal, alarmVal, dirVal) : "#4758a8"
                        font.pixelSize: Math.max(13, parent.height * 0.28)
                        font.bold: true
                        anchors.right: parent.right
                        anchors.rightMargin: 8
                        anchors.top: parent.top
                        anchors.topMargin: 2
                    }

                    // Bar background
                    Rectangle {
                        id: barBg
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.bottom: parent.bottom
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        anchors.bottomMargin: 2
                        height: Math.max(6, parent.height * 0.28)
                        radius: 3
                        color: "#222222"

                        // Colored bar
                        Rectangle {
                            width: Math.max(2, parent.width * (sAvail ? barFraction(sValue, minVal, maxVal) : 0))
                            height: parent.height
                            radius: 3
                            color: sAvail ? valueColor(sValue, warnVal, alarmVal, dirVal) : "#4758a8"

                            Behavior on width {
                                NumberAnimation { duration: 300; easing.type: Easing.OutQuad }
                            }
                        }

                        // Warning marker
                        Rectangle {
                            x: parent.width * barFraction(warnVal, minVal, maxVal) - 1
                            width: 2
                            height: parent.height
                            color: "#FFD60A"
                            opacity: 0.5
                        }

                        // Alarm marker
                        Rectangle {
                            x: parent.width * barFraction(alarmVal, minVal, maxVal) - 1
                            width: 2
                            height: parent.height
                            color: "#FF3B30"
                            opacity: 0.5
                        }
                    }

                    // Separator line
                    Rectangle {
                        anchors.bottom: parent.bottom
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.leftMargin: 8
                        anchors.rightMargin: 8
                        height: 1
                        color: "#1a1a1a"
                        visible: index < 5
                    }
                }
            }
        }
    }

    // === MENU OVERLAY (F1 style) ===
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
                text: "CONFIGURE SENSORS"; color: "#FFFFFF"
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
            id: slotList
            anchors.top: menuHeader.bottom
            anchors.topMargin: 6
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: menuHintBar.top
            anchors.leftMargin: 8
            anchors.rightMargin: 8
            spacing: 2
            clip: true
            model: 6
            currentIndex: root.menuSlotIndex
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
                required property int index
                width: ListView.view.width
                height: 42
                property bool current: index === root.menuSlotIndex
                property int currentSensorIdx: root.selectedSensors[index]
                property var sProf: getSensorProfile(currentSensorIdx)

                Text {
                    text: (index + 1).toString().padStart(2, "0")
                    color: parent.current ? "#29ABE2" : "#2f3e4c"
                    font.pixelSize: 11; font.bold: true; font.family: "monospace"
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: sProf ? sProf.displayName : ("Index " + currentSensorIdx)
                    color: parent.current ? "#FFFFFF" : "#5a6b7a"
                    font.pixelSize: 14; font.bold: parent.current
                    anchors.left: parent.left; anchors.leftMargin: 56
                    anchors.verticalCenter: parent.verticalCenter
                    Behavior on color { ColorAnimation { duration: 120 } }
                }
                Row {
                    anchors.right: parent.right; anchors.rightMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 8
                    Text { text: "\u25c0"; color: "#29ABE2"; font.pixelSize: 13; font.bold: true; visible: parent.parent.current }
                    Text {
                        // live reading of the sensor in this slot
                        text: {
                            var i = currentSensorIdx
                            if (!sProf || !(root.cachedAvail.length > i && root.cachedAvail[i] === true)) return "—"
                            var v = root.cachedValues[i]
                            return (sProf.unit === "bar" ? v.toFixed(2) : Math.round(v).toString()) + (sProf.unit ? " " + sProf.unit : "")
                        }
                        color: parent.parent.current ? "#e8edf2" : "#3a4a58"; font.pixelSize: 12; font.family: "monospace"
                        anchors.verticalCenter: parent.verticalCenter
                    }
                    Text { text: "\u25b6"; color: "#29ABE2"; font.pixelSize: 13; font.bold: true; visible: parent.parent.current }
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
                text: "\u25b2\u25bc  SLOT      \u25c0\u25b6  SENSOR      OK/CANCEL  CLOSE"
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
        }
    }

    Connections {
        target: dashboard

        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== root.sectionIndex) return
            if (dashboard.dashboardLevel !== 3 || !menuActive) return

            var totalSensors = dashboard.sensorList ? dashboard.sensorList.length : 12

            if (btn === "Up") {
                root.menuSlotIndex = (root.menuSlotIndex - 1 + 6) % 6
            } else if (btn === "Down") {
                root.menuSlotIndex = (root.menuSlotIndex + 1) % 6
            } else if (btn === "Left") {
                var newSensors = root.selectedSensors.slice()
                newSensors[root.menuSlotIndex] = (newSensors[root.menuSlotIndex] - 1 + totalSensors) % totalSensors
                root.selectedSensors = newSensors
            } else if (btn === "Right") {
                var newSensors2 = root.selectedSensors.slice()
                newSensors2[root.menuSlotIndex] = (newSensors2[root.menuSlotIndex] + 1) % totalSensors
                root.selectedSensors = newSensors2
            }
        }

        function onSlotConfigsChanged() {
            applySlotConfig()
        }
    }
}
