import QtQuick 6.8
import QtQuick.Controls 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "transparent"

    property int sectionIndex: 0

    // The 6 channels shown, by key; `channels` = this car's list
    // (dashboard.gaugeChannelsWith) plus saved keys the car lacks.
    property var selectedSensors: []
    property var channels: []
    property var cachedByKey: ({})   // live values by bus key (dashboard.sensorValuesByKey)
    Component.onCompleted: { cachedByKey = dashboard.sensorValuesByKey(); applySlotConfig() }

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
        for (var i = 0; i < selectedSensors.length; i++) {
            var p = profOf(selectedSensors[i])
            names.push(p ? p.name : String(selectedSensors[i]))
        }
        dashboard.report_ui("slot" + sectionIndex, { "kind": "cells", "title": "SIX DATA", "cells": names, "cell": menuSlotIndex })
    }
    onMenuActiveChanged: reportMenu()
    onMenuSlotIndexChanged: if (menuActive) reportMenu()
    onSelectedSensorsChanged: if (menuActive) reportMenu()


    // The slot's Loader sets sectionIndex in onLoaded, i.e. AFTER
    // Component.onCompleted, which therefore read slot 0's config (issue #2).
    onSectionIndexChanged: applySlotConfig()

    function applySlotConfig() {
        var configs = dashboard.slotConfigs
        if (!configs || configs.length <= sectionIndex) return
        var cfg = configs[sectionIndex]
        if (!cfg || !cfg.config) return
        if (cfg.config.sensors && cfg.config.sensors.length === 6) {
            // Old saves hold indices into the retired analog registry.
            var keys = []
            for (var i = 0; i < 6; i++) {
                var k = cfg.config.sensors[i]
                keys.push(typeof k === "number" ? dashboard.keyForIndex(k) : String(k))
            }
            selectedSensors = keys
        }
        buildList()
    }

    function buildList() {
        channels = dashboard.gaugeChannelsWith(selectedSensors)
    }

    function profOf(key) {
        for (var i = 0; i < channels.length; i++)
            if (channels[i].key === key) return channels[i]
        return null
    }

    // A row's readout: value + unit, "—" with no fresh reading, or a note that
    // this car has no such channel.
    function valueTextFor(key) {
        var p = profOf(key)
        if (!p) return "—"
        if (p.available === false) return "brak w tym aucie"
        var v = cachedByKey[key]
        if (v === undefined) return "—"
        return (p.unit === "bar" ? v.toFixed(2) : Math.round(v).toString()) + (p.unit ? " " + p.unit : "")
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

                    property string sKey: root.selectedSensors.length > index ? root.selectedSensors[index] : ""
                    property var prof: root.profOf(sKey)
                    property bool sAvail: !!prof && prof.available !== false && root.cachedByKey[sKey] !== undefined
                    property real sValue: sAvail ? root.cachedByKey[sKey] : 0
                    property string displayName: prof ? prof.name : sKey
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
                        text: root.valueTextFor(sKey)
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

                        // Warning marker (none when the threshold is off the scale = no alarm)
                        Rectangle {
                            visible: warnVal >= minVal && warnVal <= maxVal
                            x: parent.width * barFraction(warnVal, minVal, maxVal) - 1
                            width: 2
                            height: parent.height
                            color: "#FFD60A"
                            opacity: 0.5
                        }

                        // Alarm marker
                        Rectangle {
                            visible: alarmVal >= minVal && alarmVal <= maxVal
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
                property string currentKey: root.selectedSensors.length > index ? root.selectedSensors[index] : ""
                property var sProf: root.profOf(currentKey)

                Text {
                    text: (index + 1).toString().padStart(2, "0")
                    color: parent.current ? "#29ABE2" : "#2f3e4c"
                    font.pixelSize: 11; font.bold: true; font.family: "monospace"
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: sProf ? sProf.name : currentKey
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
                        text: root.valueTextFor(currentKey)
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
        onTriggered: cachedByKey = dashboard.sensorValuesByKey()
    }

    Connections {
        target: dashboard

        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== root.sectionIndex) return
            if (dashboard.dashboardLevel !== 3 || !menuActive) return

            if (btn === "Up") {
                root.menuSlotIndex = (root.menuSlotIndex - 1 + 6) % 6
            } else if (btn === "Down") {
                root.menuSlotIndex = (root.menuSlotIndex + 1) % 6
            } else if (btn === "Left" || btn === "Right") {
                // step through this car's channels from the row's current one
                var n = root.channels.length
                if (n === 0) return
                var cur = 0
                for (var i = 0; i < n; i++)
                    if (root.channels[i].key === root.selectedSensors[root.menuSlotIndex]) { cur = i; break }
                var next = (cur + (btn === "Right" ? 1 : -1) + n) % n
                var ns = root.selectedSensors.slice()
                ns[root.menuSlotIndex] = root.channels[next].key
                root.selectedSensors = ns
            }
        }

        function onSlotConfigsChanged() {
            applySlotConfig()
        }
        function onGaugeChannelsChanged() { buildList() }
    }
}
