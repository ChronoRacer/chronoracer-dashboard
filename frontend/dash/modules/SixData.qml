import QtQuick 6.8
import QtQuick.Controls 6.8

ModuleBase {
    id: root

    // The 6 channels shown, by key; `channels` = this car's list
    // (dash.gaugeChannelsWith) plus saved keys the car lacks.
    property var selectedSensors: []
    property var channels: []
    currentConfig: ({ "sensors": selectedSensors.slice(0, 6) })
    Component.onCompleted: buildList()

    // Menu state
    property int menuSlotIndex: 0  // Which of the 6 slots is selected in menu

    // Pit-wall mirror of this slot's menu: the 6 cells (current sensor names) + cursor.
    function reportMenu() {
        if (!menuActive) { dash.report_ui("slot" + sectionIndex, null); return }
        var names = []
        for (var i = 0; i < selectedSensors.length; i++) {
            var p = profOf(selectedSensors[i])
            names.push(p ? p.name : String(selectedSensors[i]))
        }
        dash.report_ui("slot" + sectionIndex, { "kind": "cells", "title": "SIX DATA", "cells": names, "cell": menuSlotIndex })
    }
    onMenuActiveChanged: reportMenu()
    onMenuSlotIndexChanged: if (menuActive) reportMenu()
    onSelectedSensorsChanged: if (menuActive) reportMenu()


    onApplyRequested: function (cfg) {
        if (cfg.sensors && cfg.sensors.length === 6) {
            // Old saves hold indices into the retired analog registry.
            var keys = []
            for (var i = 0; i < 6; i++) {
                var k = cfg.sensors[i]
                keys.push(typeof k === "number" ? dash.keyForIndex(k) : String(k))
            }
            selectedSensors = keys
        }
        buildList()
        if (selectedSensors.length !== 6 && channels.length >= 6)   // nothing saved: the car's first six
            selectedSensors = channels.slice(0, 6).map(function (c) { return c.key })
    }

    function buildList() {
        channels = dash.gaugeChannelsWith(selectedSensors)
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
        var v = values[key]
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
                    property bool sAvail: !!prof && prof.available !== false && root.values[sKey] !== undefined
                    property real sValue: sAvail ? root.values[sKey] : 0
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

    // The picker (ChannelPicker.qml) lists the six positions; ◀▶ steps the
    // current one through this car's channels.
    property var menuRows: selectedSensors.map(function (k) {
        var p = profOf(k)
        return { "key": k, "name": p ? p.name : String(k), "unit": p ? p.unit : "" }
    })
    ChannelPicker {
        active: root.menuActive
        title: "CONFIGURE SENSORS"
        items: root.menuRows
        currentIndex: root.menuSlotIndex
        values: root.values
        numbered: true
        arrows: true
        hint: "\u25b2\u25bc  SLOT      \u25c0\u25b6  SENSOR      OK/CANCEL  CLOSE"
        onPicked: function (i) { root.menuSlotIndex = i }
    }

    Connections {
        target: dash

        function onButtonPressed(btn) {
            if (dash.selectedSection !== root.sectionIndex) return
            if (dash.dashboardLevel !== 3 || !menuActive) return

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

        function onGaugeChannelsChanged() { buildList() }
    }
}
