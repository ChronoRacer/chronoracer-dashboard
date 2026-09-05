import QtQuick 6.8

Item {
    id: root
    anchors.fill: parent

    property var win: null
    property var cachedSensorValues: win ? win.cachedSensorValues : []

    function hasAdmin()  { return typeof admin !== "undefined" && admin !== null }
    function canRisk()   { return !isDriving() || (hasAdmin() && admin.adminUnlocked) }
    function isDriving() { return hasAdmin() && admin.adminMode === "driving" }
    function fmtTime(secs) {
        var h  = Math.floor(secs / 3600)
        var m  = Math.floor((secs % 3600) / 60)
        var s  = Math.floor(secs % 60)
        var t  = Math.floor((secs % 1) * 10)
        var mm = (m < 10 ? "0" : "") + m
        var ss = (s < 10 ? "0" : "") + s
        return (h > 0 ? (h + ":") : "") + mm + ":" + ss + "." + t
    }

    // ── Design tokens ────────────────────────────────────────────────────────
    readonly property color _bg:         "#13161d"
    readonly property color _card:       "#1a1e2b"
    readonly property color _cardBorder: "#232b3d"
    readonly property color _cyan:       "#29ABE2"
    readonly property color _textPri:    "#e8edf2"
    readonly property color _textSec:    "#7a8a9a"
    readonly property color _textDim:    "#3a4a5a"
    readonly property color _textHdr:    "#c8d8e8"
    readonly property color _warn:       "#F39C12"
    readonly property color _alarm:      "#E74C3C"

    // ── Card component ───────────────────────────────────────────────────────
    component Card: Rectangle {
        color: root._card
        radius: 12
        border.color: root._cardBorder
        border.width: 1
    }

    // ── Button component ─────────────────────────────────────────────────────
    component Btn: Rectangle {
        id: _btn
        property string label:    ""
        property color  accent:   root._cyan
        property bool   danger:   false
        property bool   disabled: false
        signal clicked()
        radius: 9; height: 42
        color: _bma.containsMouse && !disabled
               ? Qt.rgba(accent.r * 0.25, accent.g * 0.25, accent.b * 0.25, 1)
               : Qt.rgba(accent.r * 0.12, accent.g * 0.12, accent.b * 0.12, 1)
        border.color: disabled ? root._textDim : accent
        border.width: 1
        opacity: disabled ? 0.35 : 1.0
        Text {
            anchors.centerIn: parent
            text: _btn.label
            color: disabled ? root._textDim : _btn.accent
            font.pixelSize: 13; font.bold: true
        }
        MouseArea {
            id: _bma; anchors.fill: parent
            enabled: !_btn.disabled
            hoverEnabled: true; cursorShape: Qt.PointingHandCursor
            onClicked: _btn.clicked()
        }
    }

    // ── Background ───────────────────────────────────────────────────────────
    Rectangle { anchors.fill: parent; color: root._bg }

    // ════════════════════════════════════════════════════════════════════════
    // LAYOUT  — two columns
    // ════════════════════════════════════════════════════════════════════════
    Row {
        anchors.fill: parent
        anchors.margins: 14
        spacing: 12

        // ── LEFT COLUMN (38%) ────────────────────────────────────────────────
        Column {
            width: Math.round(parent.width * 0.38)
            height: parent.height
            spacing: 12

            // ── Quick Actions card ───────────────────────────────────────────
            Card {
                width: parent.width
                height: 130

                Column {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 12

                    Text {
                        text: "QUICK ACTIONS"
                        color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                    }

                    Row {
                        width: parent.width; spacing: 10

                        Btn {
                            label: "Ack All Alarms"
                            width: (parent.width - 10) * 0.52
                            accent: root._alarm
                            onClicked: dashboard.acknowledge_warning()
                        }
                        Btn {
                            label: "Reset Stint"
                            width: (parent.width - 10) * 0.48
                            disabled: !root.canRisk()
                            onClicked: if (root.hasAdmin() && root.canRisk()) admin.stintReset()
                        }
                    }
                }
            }

            // ── Position card ────────────────────────────────────────────────
            Card {
                width: parent.width
                height: 114

                Column {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 12

                    Text {
                        text: "POSITION IN CLASS"
                        color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                    }

                    Row {
                        width: parent.width; height: 46; spacing: 10

                        // Decrement
                        Rectangle {
                            width: 46; height: 46; radius: 10
                            color: _dMa.containsMouse ? "#1e2a38" : "#161e2a"
                            border.color: _dMa.containsMouse ? root._cyan : "#3a4f6a"; border.width: 1
                            Behavior on border.color { ColorAnimation { duration: 100 } }
                            Text { anchors.centerIn: parent; text: "−"; color: root._textPri; font.pixelSize: 24; font.bold: true }
                            MouseArea { id: _dMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { if (root.hasAdmin()) { var c = admin.positionInClass; if (c > 1) admin.setPositionInClass(c - 1) } } }
                        }

                        // Position value
                        Rectangle {
                            width: 86; height: 46; radius: 10
                            color: "#111827"
                            border.color: root._cyan; border.width: 1

                            Column {
                                anchors.centerIn: parent; spacing: 0
                                Text {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: root.hasAdmin() && admin.positionInClass > 0 ? "P" + admin.positionInClass : "—"
                                    color: root._cyan; font.pixelSize: 22; font.bold: true; font.family: "monospace"
                                }
                                Text {
                                    anchors.horizontalCenter: parent.horizontalCenter
                                    text: "IN CLASS"
                                    color: root._textDim; font.pixelSize: 7; font.bold: true; font.letterSpacing: 1
                                }
                            }
                        }

                        // Increment
                        Rectangle {
                            width: 46; height: 46; radius: 10
                            color: _iMa.containsMouse ? "#1e2a38" : "#161e2a"
                            border.color: _iMa.containsMouse ? root._cyan : "#3a4f6a"; border.width: 1
                            Behavior on border.color { ColorAnimation { duration: 100 } }
                            Text { anchors.centerIn: parent; text: "+"; color: root._textPri; font.pixelSize: 24; font.bold: true }
                            MouseArea { id: _iMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                onClicked: { if (root.hasAdmin()) admin.setPositionInClass(admin.positionInClass + 1) } }
                        }

                        // Freshness column
                        Column {
                            anchors.verticalCenter: parent.verticalCenter; spacing: 3

                            Rectangle {
                                width: 8; height: 8; radius: 4; anchors.horizontalCenter: parent.horizontalCenter
                                color: {
                                    if (!root.hasAdmin() || !admin.lastPositionUpdateTs) return root._textDim
                                    var f = Math.max(0, 1.0 - (admin.now - admin.lastPositionUpdateTs) / admin.positionDecayDuration)
                                    return Qt.rgba((85+(46-85)*f)/255, (85+(204-85)*f)/255, (85+(113-85)*f)/255, 1)
                                }
                            }
                            Text {
                                text: {
                                    if (!root.hasAdmin() || !admin.lastPositionUpdateTs) return "no data"
                                    var ago = Math.round(admin.now - admin.lastPositionUpdateTs)
                                    return ago < 60 ? ago + "s ago" : Math.floor(ago/60) + "m ago"
                                }
                                color: root._textSec; font.pixelSize: 9; anchors.horizontalCenter: parent.horizontalCenter
                            }
                        }
                    }
                }
            }

            // ── Last 5 laps card ─────────────────────────────────────────────
            Card {
                width: parent.width
                height: parent.height - 130 - 114 - 24   // fill remaining

                Column {
                    anchors.fill: parent
                    anchors.margins: 16
                    spacing: 10

                    Text {
                        text: "LAST 5 LAPS"
                        color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                    }

                    // Header row
                    Row {
                        width: parent.width; height: 18
                        Text { text: "LAP";    color: root._textHdr; font.pixelSize: 11; font.bold: true; width: 44 }
                        Text { text: "TIME";   color: root._textHdr; font.pixelSize: 11; font.bold: true; width: 110 }
                        Text { text: "TOTAL";  color: root._textHdr; font.pixelSize: 11; font.bold: true; width: 110 }
                        Text { text: "DRIVER"; color: root._textHdr; font.pixelSize: 11; font.bold: true }
                    }

                    Rectangle { width: parent.width; height: 1; color: "#2e3a50" }

                    // Lap rows
                    Column {
                        width: parent.width; spacing: 5
                        Repeater {
                            model: {
                                if (!root.hasAdmin()) return []
                                var laps = admin.lapTimes
                                var start = Math.max(0, laps.length - 5)
                                var out = []
                                for (var i = start; i < laps.length; i++) out.push({ lapNum: i + 1, data: laps[i] })
                                out.reverse()
                                return out
                            }
                            Rectangle {
                                required property var modelData
                                required property int index
                                width: parent.width; height: 44; radius: 8
                                color: index === 0 ? "#192030" : "#161d2c"
                                border.color: index === 0 ? "#29ABE2" : "#252f42"; border.width: 1

                                Row {
                                    anchors.fill: parent
                                    anchors.leftMargin: 10; anchors.rightMargin: 10
                                    spacing: 0

                                    Text {
                                        text: "L" + modelData.lapNum
                                        color: root._textSec; font.pixelSize: 13; width: 44
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                    Text {
                                        text: root.fmtTime(modelData.data.split)
                                        color: index === 0 ? root._cyan : root._textPri
                                        font.pixelSize: 16; font.bold: index === 0; font.family: "monospace"
                                        width: 110; anchors.verticalCenter: parent.verticalCenter
                                    }
                                    Text {
                                        text: root.fmtTime(modelData.data.elapsed)
                                        color: root._textSec; font.pixelSize: 14; font.family: "monospace"
                                        width: 110; anchors.verticalCenter: parent.verticalCenter
                                    }
                                    Text {
                                        text: modelData.data.driver || ""
                                        color: "#5a9fd4"; font.pixelSize: 13; font.bold: true
                                        elide: Text.ElideRight
                                        anchors.verticalCenter: parent.verticalCenter
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // ── RIGHT COLUMN (62%) — sensor bars ────────────────────────────────
        Card {
            width: parent.width - Math.round(parent.width * 0.38) - 12
            height: parent.height

            Column {
                anchors.fill: parent
                anchors.margins: 16
                spacing: 10

                // Header
                Row {
                    width: parent.width
                    Text {
                        text: "SENSORS"
                        color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }

                Rectangle { width: parent.width; height: 1; color: root._cardBorder }

                // Sensor grid — 2 columns
                GridView {
                    id: sensorGrid
                    width: parent.width
                    height: parent.height - 10 - 1 - 32  // remaining after header
                    clip: true

                    cellWidth:  Math.floor(width / 2)
                    cellHeight: 76

                    model: dashboard.sensorList

                    delegate: Item {
                        required property var modelData
                        required property int index

                        width:  GridView.view.cellWidth
                        height: GridView.view.cellHeight

                        property real _val: {
                            var i = modelData.sensorIndex
                            return root.cachedSensorValues.length > i ? root.cachedSensorValues[i] : 0
                        }
                        property bool _isAlarm: modelData.alarmDirection === "low"
                                               ? _val <= modelData.alarm
                                               : _val >= modelData.alarm
                        property bool _isWarn:  !_isAlarm && (modelData.alarmDirection === "low"
                                               ? _val <= modelData.warning
                                               : _val >= modelData.warning)
                        property real _range:   modelData.max - modelData.min
                        property real _ratio:   _range > 0 ? Math.max(0, Math.min(1, (_val - modelData.min) / _range)) : 0
                        property real _wRatio:  _range > 0 ? Math.max(0, Math.min(1, (modelData.warning - modelData.min) / _range)) : 0
                        property real _aRatio:  _range > 0 ? Math.max(0, Math.min(1, (modelData.alarm   - modelData.min) / _range)) : 0
                        property color _barClr: _isAlarm ? root._alarm : _isWarn ? root._warn : root._cyan

                        Rectangle {
                            anchors.fill: parent
                            anchors.margins: 4
                            radius: 10
                            color:        _isAlarm ? "#1f0d0d" : _isWarn ? "#1f1508" : "#161e2a"
                            border.color: _isAlarm ? "#5a1515" : _isWarn ? "#5a3a10" : root._cardBorder
                            border.width: 1
                            Behavior on color        { ColorAnimation { duration: 300 } }
                            Behavior on border.color { ColorAnimation { duration: 300 } }

                            Column {
                                anchors.fill: parent
                                anchors.leftMargin: 14
                                anchors.rightMargin: 14
                                anchors.topMargin: 11
                                anchors.bottomMargin: 11
                                spacing: 7

                                // Name + value row
                                Row {
                                    width: parent.width
                                    Text {
                                        text: modelData.displayName
                                        color: root._textSec
                                        font.pixelSize: 12
                                        width: parent.width * 0.58
                                        elide: Text.ElideRight
                                        anchors.bottom: parent.bottom
                                        anchors.bottomMargin: 1
                                    }
                                    Item {
                                        width: parent.width * 0.42; height: 26
                                        Row {
                                            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                            spacing: 3
                                            Text {
                                                text: modelData.unit === "bar" ? _val.toFixed(2) : Math.round(_val).toString()
                                                color: _isAlarm ? root._alarm : _isWarn ? root._warn : root._textPri
                                                font.pixelSize: 20; font.bold: true; font.family: "monospace"
                                                Behavior on color { ColorAnimation { duration: 200 } }
                                            }
                                            Text {
                                                text: modelData.unit
                                                color: root._textDim; font.pixelSize: 11
                                                anchors.bottom: parent.bottom; anchors.bottomMargin: 2
                                            }
                                        }
                                    }
                                }

                                // Progress bar
                                Item {
                                    width: parent.width; height: 8

                                    // Track
                                    Rectangle { anchors.fill: parent; radius: 4; color: "#0d1320" }

                                    // Fill
                                    Rectangle {
                                        width: Math.max(8, Math.round(parent.width * _ratio))
                                        height: parent.height; radius: 4
                                        color: _barClr
                                        Behavior on width { NumberAnimation { duration: 120 } }
                                        Behavior on color { ColorAnimation { duration: 300 } }

                                        // Subtle inner highlight
                                        Rectangle {
                                            anchors.top: parent.top; anchors.left: parent.left; anchors.right: parent.right
                                            height: 2; radius: 2
                                            color: Qt.lighter(_barClr, 1.6); opacity: 0.45
                                        }
                                    }

                                    // Warning threshold marker
                                    Rectangle {
                                        visible: _wRatio > 0.02 && _wRatio < 0.98
                                        x: Math.round(parent.width * _wRatio) - 1
                                        width: 2; height: parent.height; radius: 1
                                        color: root._warn; opacity: 0.75
                                    }

                                    // Alarm threshold marker
                                    Rectangle {
                                        visible: _aRatio > 0.02 && _aRatio < 0.98
                                        x: Math.round(parent.width * _aRatio) - 1
                                        width: 2; height: parent.height; radius: 1
                                        color: root._alarm; opacity: 0.85
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
