import QtQuick 6.8

Rectangle {
    id: root
    anchors.fill: parent
    color: "transparent"

    property int sectionIndex: 0
    property var cachedValues: []

    // ── Two independent sensor selections ────────────────────────────────────
    property var cachedAvail: []   // per index: fresh reading present (else show "—")
    property string _keyA: ""
    property string _keyB: ""
    property var sensorProfiles: []
    property var cachedByKey: ({})   // live values by bus key (dashboard.sensorValuesByKey)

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

    // Which slot is being configured in the menu (0=top, 1=bottom)
    property int _menuSlot: 0
    property int _menuIndexA: 0
    property int _menuIndexB: 1   // default to second sensor

    property bool _menuActive: {
        if (!dashboard.gaugeMenuActive || dashboard.gaugeMenuActive.length <= sectionIndex) return false
        return dashboard.gaugeMenuActive[sectionIndex]
    }

    // Pit-wall mirror of this slot's menu: TOP/BOTTOM cell + the sensor list cursor.
    function reportMenu() {
        if (!_menuActive) { dashboard.report_ui("slot" + sectionIndex, null); return }
        var items = []
        for (var i = 0; i < sensorProfiles.length; i++) items.push(sensorProfiles[i].name + (sensorProfiles[i].unit ? "  " + sensorProfiles[i].unit : ""))
        var nA = sensorProfiles[_menuIndexA] ? sensorProfiles[_menuIndexA].name : _keyA
        var nB = sensorProfiles[_menuIndexB] ? sensorProfiles[_menuIndexB].name : _keyB
        dashboard.report_ui("slot" + sectionIndex, { "kind": "cells", "title": _menuSlot === 0 ? "TOP SLOT" : "BOTTOM SLOT",
                                                     "cells": [nA, nB], "cell": _menuSlot,
                                                     "items": items, "index": _menuSlot === 0 ? _menuIndexA : _menuIndexB })
    }
    on_MenuActiveChanged: reportMenu()
    on_MenuSlotChanged: if (_menuActive) reportMenu()
    on_MenuIndexAChanged: if (_menuActive) reportMenu()
    on_MenuIndexBChanged: if (_menuActive) reportMenu()

    Component.onCompleted: {
        cachedValues = dashboard.getSensorValues(); cachedAvail = dashboard.getSensorAvailable()
        _buildSensorList()
        _applySlotConfig()
    }

    // This car's channels; saved channels the car lacks are appended (available:false).
    function _buildSensorList() {
        sensorProfiles = dashboard.gaugeChannelsWith([_keyA, _keyB].filter(function (k) { return k !== "" }))
        _resolveIndices()
    }

    // A slot's readout: value, "—" with no fresh reading, or a note that this
    // car has no such channel.
    function valueTextFor(prof) {
        if (!prof) return "—"
        if (prof.available === false) return "brak w tym aucie"
        var v = cachedByKey[prof.key]
        if (v === undefined) return "—"
        return prof.unit === "bar" ? v.toFixed(2) : v.toFixed(1)
    }

    function _resolveIndices() {
        for (var i = 0; i < sensorProfiles.length; i++) {
            if (sensorProfiles[i].key === _keyA) _menuIndexA = i
            if (sensorProfiles[i].key === _keyB) _menuIndexB = i
        }
    }

    // The slot's Loader sets sectionIndex in onLoaded, i.e. AFTER
    // Component.onCompleted, which therefore read slot 0's config (issue #2).
    onSectionIndexChanged: _applySlotConfig()

    function _applySlotConfig() {
        var configs = dashboard.slotConfigs
        if (!configs || configs.length <= sectionIndex) return
        var cfg = configs[sectionIndex]
        if (!cfg || !cfg.config) return
        if (cfg.config.sensorKeyA && cfg.config.sensorKeyA !== "") _keyA = cfg.config.sensorKeyA
        if (cfg.config.sensorKeyB && cfg.config.sensorKeyB !== "") _keyB = cfg.config.sensorKeyB
        _buildSensorList()
    }

    function _profFor(key) {
        for (var i = 0; i < sensorProfiles.length; i++)
            if (sensorProfiles[i].key === key) return sensorProfiles[i]
        return sensorProfiles.length > 0 ? sensorProfiles[0] : null
    }

    Timer {
        interval: 50; running: true; repeat: true
        onTriggered: cachedByKey = dashboard.sensorValuesByKey()
    }

    // ── Layout ────────────────────────────────────────────────────────────────
    Column {
        anchors.fill: parent
        anchors.margins: 10
        spacing: 0

        // ── SLOT A (top) ──────────────────────────────────────────────────────
        SlotCard {
            id: slotA
            width: parent.width
            height: (parent.height - 1) / 2
            sensorKey: root._keyA
            profiles: root.sensorProfiles
            values: root.cachedByKey

            MouseArea {
                anchors.fill: parent
                onClicked: {
                    root._menuSlot = 0
                    // open menu via button system — just highlight visually
                }
            }
        }

        // Divider
        Rectangle {
            width: parent.width; height: 1
            color: "#1e2535"
        }

        // ── SLOT B (bottom) ───────────────────────────────────────────────────
        SlotCard {
            id: slotB
            width: parent.width
            height: (parent.height - 1) / 2
            sensorKey: root._keyB
            profiles: root.sensorProfiles
            values: root.cachedByKey

            MouseArea {
                anchors.fill: parent
                onClicked: {
                    root._menuSlot = 1
                }
            }
        }
    }

    // ── Sensor menu overlay ───────────────────────────────────────────────────
    Rectangle {
        id: menuOverlay
        anchors.fill: parent
        color: "#0d1018"
        radius: 14
        visible: root._menuActive

        // Header showing which slot is being configured
        Rectangle {
            id: menuHeaderBar
            anchors.top: parent.top
            anchors.left: parent.left; anchors.right: parent.right
            height: 38
            color: "transparent"

            Rectangle {
                id: tsBrand
                anchors.left: parent.left; anchors.leftMargin: 12
                anchors.verticalCenter: parent.verticalCenter
                width: 5; height: 17; color: "#E10600"
                transform: Matrix4x4 { matrix: Qt.matrix4x4(1,-0.45,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1) }
            }

            Row {
                anchors.centerIn: parent
                spacing: 6

                Rectangle {
                    width: 8; height: 8; radius: 4
                    color: "#29ABE2"
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: root._menuSlot === 0 ? "TOP SLOT" : "BOTTOM SLOT"
                    color: "#FFFFFF"; font.pixelSize: 11; font.bold: true; font.letterSpacing: 3
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }

        // Slot toggle buttons
        Row {
            anchors.top: menuHeaderBar.bottom
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 6

            Repeater {
                model: ["TOP", "BOTTOM"]
                delegate: Rectangle {
                    required property int   index
                    required property string modelData
                    width: 70; height: 22; radius: 11
                    color: root._menuSlot === index ? "#162030" : "#111620"
                    border.color: root._menuSlot === index ? "#29ABE2" : "#1e2535"
                    border.width: 1

                    Text {
                        anchors.centerIn: parent
                        text: modelData
                        color: root._menuSlot === index ? "#29ABE2" : "#3a4a5a"
                        font.pixelSize: 9; font.bold: true; font.letterSpacing: 1.5
                    }
                    MouseArea {
                        anchors.fill: parent
                        onClicked: root._menuSlot = index
                    }
                }
            }
        }

        Rectangle {
            anchors.top: menuHeaderBar.bottom; anchors.topMargin: 30
            anchors.left: parent.left; anchors.right: parent.right
            anchors.leftMargin: 14; anchors.rightMargin: 14
            height: 2; color: "#1a2535"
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

        // Sensor list
        ListView {
            id: menuList
            anchors.top: menuHeaderBar.bottom; anchors.topMargin: 38
            anchors.left: parent.left; anchors.right: parent.right
            anchors.bottom: menuHint.top; anchors.bottomMargin: 4
            clip: true; spacing: 2
            model: root.sensorProfiles

            property int _curIdx: root._menuSlot === 0 ? root._menuIndexA : root._menuIndexB

            delegate: Rectangle {
                required property int index
                required property var modelData
                width: ListView.view.width; height: 36
                color: index === menuList._curIdx ? "#0f1a26" : "transparent"
                radius: 7

                Rectangle {
                    visible: index === menuList._curIdx
                    anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                    anchors.topMargin: 5; anchors.bottomMargin: 5
                    width: 3; radius: 2; color: "#29ABE2"
                    SequentialAnimation on opacity {
                        running: index === menuList._curIdx; loops: Animation.Infinite
                        NumberAnimation { to: 1.0;  duration: 650; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 0.35; duration: 650; easing.type: Easing.InOutSine }
                    }
                }
                Text {
                    text: modelData.name
                    color: index === menuList._curIdx ? "#e8edf2" : "#3a4a5a"
                    font.pixelSize: 12
                    anchors.left: parent.left; anchors.leftMargin: 14
                    anchors.verticalCenter: parent.verticalCenter
                }
                Text {
                    text: root.liveText(modelData)
                    color: index === menuList._curIdx ? "#e8edf2" : "#29506a"; font.pixelSize: 11; font.family: "monospace"
                    anchors.right: parent.right; anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                }
                MouseArea {
                    anchors.fill: parent
                    onClicked: {
                        if (root._menuSlot === 0) {
                            root._menuIndexA = index
                            root._keyA = modelData.key
                        } else {
                            root._menuIndexB = index
                            root._keyB = modelData.key
                        }
                    }
                }
            }
        }

        Text {
            id: menuHint
            anchors.bottom: parent.bottom; anchors.bottomMargin: 8
            anchors.horizontalCenter: parent.horizontalCenter
            text: "↑↓ navigate  ·  OK confirm  ·  select slot above"
            color: "#1a2535"; font.pixelSize: 9
        }
    }

    // ── Connections ───────────────────────────────────────────────────────────
    Connections {
        target: dashboard
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== root.sectionIndex) return
            if (!root._menuActive) return
            var curIdx = root._menuSlot === 0 ? root._menuIndexA : root._menuIndexB
            var len = root.sensorProfiles.length
            if (btn === "Up") {
                curIdx = (curIdx - 1 + len) % len
            } else if (btn === "Down") {
                curIdx = (curIdx + 1) % len
            }
            if (root._menuSlot === 0) {
                root._menuIndexA = curIdx
                root._keyA = root.sensorProfiles[curIdx].key
            } else {
                root._menuIndexB = curIdx
                root._keyB = root.sensorProfiles[curIdx].key
            }
        }
        function onGaugeChannelsChanged() { root._buildSensorList() }
        function onSlotConfigsChanged() { root._applySlotConfig() }
    }

    // ── Slot card inline component ────────────────────────────────────────────
    component SlotCard: Item {
        property string sensorKey: ""
        property var    profiles:  []
        property var    values:    ({})

        property var _prof: {
            for (var i = 0; i < profiles.length; i++)
                if (profiles[i].key === sensorKey) return profiles[i]
            return profiles.length > 0 ? profiles[0] : null
        }
        property bool _hasVal: !!_prof && _prof.available !== false && values[_prof.key] !== undefined
        property real _val: _hasVal ? values[_prof.key] : (_prof ? _prof.min : 0)

        property real _animVal: _val
        Behavior on _animVal {
            NumberAnimation { duration: 500; easing.type: Easing.OutCubic }
        }

        property bool _isAlarm: _prof && _hasVal ? (
            _prof.alarmDirection === "low" ? _animVal <= _prof.alarm : _animVal >= _prof.alarm
        ) : false
        property bool _isWarn:  _prof && _hasVal ? (
            !_isAlarm && (_prof.alarmDirection === "low" ? _animVal <= _prof.warning : _animVal >= _prof.warning)
        ) : false
        property color _valColor: _isAlarm ? "#E74C3C" : _isWarn ? "#F39C12" : "#e8edf2"
        property real  _frac: _prof ? Math.max(0, Math.min(1, (_animVal - _prof.min) / Math.max(1, _prof.max - _prof.min))) : 0

        // Sensor name — top-left
        Text {
            anchors.top: parent.top; anchors.topMargin: 8
            anchors.left: parent.left; anchors.leftMargin: 12
            text: _prof ? _prof.name.toUpperCase() : "—"
            color: "#FFFFFF"
            font.pixelSize: Math.max(16, parent.height * 0.11); font.bold: true; font.letterSpacing: 1.5
        }

        // Value — center; shrinks so that it and its unit fit the slot
        Text {
            id: valTxt
            anchors.centerIn: parent
            anchors.verticalCenterOffset: -6
            width: parent.width - 2 * (unitTxt.implicitWidth + 16)
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignBottom          // a shrunk value keeps sitting on the unit's line
            fontSizeMode: Text.HorizontalFit
            minimumPixelSize: 10
            text: {
                if (!_prof) return "—"
                if (_prof.available === false) return "brak w tym aucie"
                if (!_hasVal) return "—"
                if (_prof.unit === "bar") return _animVal.toFixed(2)
                return _animVal.toFixed(1)
            }
            color: _valColor
            font.family:    "AspireSCBlackOblique-Regular"
            font.pixelSize: parent.height * (text.length > 8 ? 0.14 : 0.40)
            font.bold:      true
            Behavior on color { ColorAnimation { duration: 300 } }
        }

        // Unit — right of the value's digits
        Text {
            id: unitTxt
            x: valTxt.x + (valTxt.width + valTxt.contentWidth) / 2 + 4
            anchors.bottom: valTxt.bottom; anchors.bottomMargin: 4
            text:  _prof ? _prof.unit : ""
            color: "#FFFFFF"
            font.pixelSize: parent.height * 0.14
        }

        // Mini progress bar — bottom
        Item {
            anchors.bottom: parent.bottom; anchors.bottomMargin: 8
            anchors.left: parent.left; anchors.right: parent.right
            anchors.leftMargin: 12; anchors.rightMargin: 12
            height: 3

            Rectangle {
                anchors.fill: parent; radius: 2
                color: "#0e1420"
            }
            Rectangle {
                width: Math.max(4, parent.width * _frac)
                height: parent.height; radius: 2
                color: _valColor; opacity: 0.7
                Behavior on width { NumberAnimation { duration: 500; easing.type: Easing.OutCubic } }
                Behavior on color { ColorAnimation { duration: 300 } }
            }
        }
    }
}
