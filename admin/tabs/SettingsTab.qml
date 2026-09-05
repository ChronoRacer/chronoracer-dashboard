import QtQuick 6.8

Item {
    id: root
    anchors.fill: parent

    property var win: null
    property var cachedSensorValues: win ? win.cachedSensorValues : []

    function hasAdmin() { return typeof admin !== "undefined" && admin !== null }

    property var thresholdData: []
    property int editingIndex:  -1

    onVisibleChanged: {
        if (visible && root.hasAdmin())
            root.thresholdData = admin.getSensorThresholds()
    }

    // ── Design tokens ─────────────────────────────────────────────────────────
    readonly property color _bg:         "#13161d"
    readonly property color _card:       "#1a1e2b"
    readonly property color _cardBorder: "#232b3d"
    readonly property color _cyan:       "#29ABE2"
    readonly property color _green:      "#2ECC71"
    readonly property color _textPri:    "#e8edf2"
    readonly property color _textSec:    "#7a8a9a"
    readonly property color _textHdr:    "#c8d8e8"
    readonly property color _warn:       "#F39C12"
    readonly property color _alarm:      "#E74C3C"

    component Card: Rectangle {
        color: root._card; radius: 12
        border.color: root._cardBorder; border.width: 1
    }

    // ── Step button (−/+) ─────────────────────────────────────────────────────
    component StepBtn: Rectangle {
        id: _sb
        property string label:  "−"
        property color  accent: root._warn
        signal clicked()
        width: 22; height: 26; radius: 4
        color: _sbMa.containsMouse
               ? Qt.rgba(accent.r*0.28, accent.g*0.28, accent.b*0.28, 1)
               : Qt.rgba(accent.r*0.08, accent.g*0.08, accent.b*0.08, 1)
        border.color: accent; border.width: 1
        Text {
            anchors.centerIn: parent; text: _sb.label
            color: _sb.accent; font.pixelSize: 14; font.bold: true
        }
        MouseArea {
            id: _sbMa; anchors.fill: parent; hoverEnabled: true
            cursorShape: Qt.PointingHandCursor; onClicked: _sb.clicked()
        }
    }

    Rectangle { anchors.fill: parent; color: root._bg }

    Row {
        anchors.fill: parent; anchors.margins: 14; spacing: 12

        // ── Sensor Thresholds Card ────────────────────────────────────────────
        Item {
            id: leftCol
            width: Math.round(parent.width * 0.68)
            height: parent.height

            Card {
                anchors.fill: parent; clip: true

                Item {
                    id: threshHdr
                    anchors.top: parent.top; anchors.topMargin: 14
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    height: 22

                    Text {
                        anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                        text: "SENSOR ALARM THRESHOLDS"
                        color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                    }
                    Text {
                        anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                        text: "tap a row to edit"
                        color: root._textSec; font.pixelSize: 10
                    }
                }

                // Column header labels
                Item {
                    id: colLabels
                    anchors.top: threshHdr.bottom; anchors.topMargin: 10
                    anchors.left: parent.left; anchors.leftMargin: 24
                    anchors.right: parent.right; anchors.rightMargin: 24
                    height: 14

                    Row {
                        anchors.fill: parent; spacing: 0
                        Text { text: "SENSOR";  color: root._textSec; font.pixelSize: 9; width: parent.width * 0.36 }
                        Text { text: "UNIT";    color: root._textSec; font.pixelSize: 9; width: 48 }
                        Text { text: "WARNING"; color: root._warn;    font.pixelSize: 9; width: 90 }
                        Text { text: "ALARM";   color: root._alarm;   font.pixelSize: 9; width: 90 }
                        Text { text: "DIR";     color: root._textSec; font.pixelSize: 9; width: 76 }
                        Text { text: "CURRENT"; color: root._textSec; font.pixelSize: 9 }
                    }
                }

                Rectangle {
                    id: hdrSep
                    anchors.top: colLabels.bottom; anchors.topMargin: 6
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    height: 1; color: root._cardBorder
                }

                ListView {
                    id: threshListView
                    anchors.top: hdrSep.bottom; anchors.topMargin: 6
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 10
                    clip: true; spacing: 3

                    model: root.thresholdData

                    delegate: Rectangle {
                        id: outerDelegate
                        required property var modelData
                        required property int index
                        property bool isEditing: root.editingIndex === index

                        property real sval: {
                            var sl = dashboard.sensorList
                            for (var i = 0; i < sl.length; i++) {
                                if (sl[i].key === modelData.key) {
                                    var si = sl[i].sensorIndex
                                    return root.cachedSensorValues.length > si ? root.cachedSensorValues[si] : 0
                                }
                            }
                            return 0
                        }
                        property bool _low:     modelData.alarmDirection === "low"
                        property bool _inAlarm: _low ? sval <= modelData.alarm   : sval >= modelData.alarm
                        property bool _inWarn:  !_inAlarm && (_low ? sval <= modelData.warning : sval >= modelData.warning)

                        width: threshListView.width
                        height: isEditing ? 96 : 34
                        radius: 8; clip: true
                        color: isEditing
                               ? Qt.rgba(root._green.r*0.03, root._green.g*0.07, root._green.b*0.03, 1)
                               : index % 2 === 0 ? "#1a1e2b" : "#161a27"
                        border.color: isEditing ? root._green : "transparent"
                        border.width: 1
                        Behavior on height { NumberAnimation { duration: 150; easing.type: Easing.OutQuad } }

                        // ── Collapsed row ─────────────────────────────────────
                        Row {
                            visible: !isEditing
                            anchors.fill: parent
                            anchors.leftMargin: 8; anchors.rightMargin: 8
                            spacing: 0

                            Text {
                                text: modelData.displayName
                                color: root._textPri; font.pixelSize: 12
                                width: parent.width * 0.36; elide: Text.ElideRight
                                anchors.verticalCenter: parent.verticalCenter
                            }
                            Text {
                                text: modelData.unit
                                color: root._textSec; font.pixelSize: 11
                                width: 48; anchors.verticalCenter: parent.verticalCenter
                            }
                            Text {
                                text: modelData.warning.toFixed(modelData.unit === "bar" ? 2 : 0)
                                color: root._warn; font.pixelSize: 12; font.bold: true
                                width: 90; anchors.verticalCenter: parent.verticalCenter
                            }
                            Text {
                                text: modelData.alarm.toFixed(modelData.unit === "bar" ? 2 : 0)
                                color: root._alarm; font.pixelSize: 12; font.bold: true
                                width: 90; anchors.verticalCenter: parent.verticalCenter
                            }
                            // Direction badge
                            Item {
                                width: 76; height: parent.height
                                anchors.verticalCenter: parent.verticalCenter
                                Rectangle {
                                    anchors.verticalCenter: parent.verticalCenter
                                    width: 62; height: 18; radius: 9
                                    color: modelData.alarmDirection === "low"
                                           ? Qt.rgba(root._cyan.r*0.10, root._cyan.g*0.10, root._cyan.b*0.10, 1)
                                           : Qt.rgba(root._warn.r*0.10, root._warn.g*0.10, root._warn.b*0.10, 1)
                                    border.color: modelData.alarmDirection === "low"
                                                  ? Qt.rgba(root._cyan.r*0.45, root._cyan.g*0.45, root._cyan.b*0.45, 1)
                                                  : Qt.rgba(root._warn.r*0.45, root._warn.g*0.45, root._warn.b*0.45, 1)
                                    border.width: 1
                                    Text {
                                        anchors.centerIn: parent
                                        text: modelData.alarmDirection === "low" ? "▼ LOW" : "▲ HIGH"
                                        color: modelData.alarmDirection === "low" ? root._cyan : root._warn
                                        font.pixelSize: 9; font.bold: true
                                    }
                                }
                            }
                            // Current value
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: modelData.unit === "bar" ? outerDelegate.sval.toFixed(2) : outerDelegate.sval.toFixed(1)
                                color: outerDelegate._inAlarm ? root._alarm
                                     : outerDelegate._inWarn  ? root._warn
                                     : root._textSec
                                font.pixelSize: 12
                            }
                        }

                        MouseArea {
                            anchors.fill: parent; visible: !isEditing; cursorShape: Qt.PointingHandCursor
                            onClicked: root.editingIndex = (root.editingIndex === index ? -1 : index)
                        }

                        // ── Expanded editor ───────────────────────────────────
                        Item {
                            visible: isEditing
                            anchors.fill: parent; anchors.margins: 10

                            Text {
                                id: editHdr
                                anchors.top: parent.top; anchors.left: parent.left
                                text: modelData.displayName + "  ·  " + modelData.unit
                                color: root._textHdr; font.pixelSize: 12; font.bold: true
                            }

                            Row {
                                anchors.top: editHdr.bottom; anchors.topMargin: 8
                                anchors.left: parent.left; anchors.right: parent.right
                                spacing: 12

                                // Warning
                                Row {
                                    spacing: 5; anchors.verticalCenter: parent.verticalCenter
                                    Text { text: "Warn"; color: root._warn; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                                    StepBtn {
                                        label: "−"; accent: root._warn
                                        onClicked: {
                                            var s = modelData.unit === "bar" ? 0.1 : 1
                                            var c = root.thresholdData.slice()
                                            c[index] = Object.assign({}, c[index], { warning: Math.round((c[index].warning - s) * 100) / 100 })
                                            root.thresholdData = c
                                        }
                                    }
                                    Rectangle {
                                        width: 54; height: 26; radius: 4
                                        color: Qt.rgba(root._warn.r*0.08, root._warn.g*0.08, root._warn.b*0.08, 1)
                                        border.color: root._warn; border.width: 1
                                        Text {
                                            anchors.centerIn: parent
                                            text: modelData.warning.toFixed(modelData.unit === "bar" ? 2 : 0)
                                            color: root._warn; font.pixelSize: 13; font.bold: true
                                        }
                                    }
                                    StepBtn {
                                        label: "+"; accent: root._warn
                                        onClicked: {
                                            var s2 = modelData.unit === "bar" ? 0.1 : 1
                                            var c2 = root.thresholdData.slice()
                                            c2[index] = Object.assign({}, c2[index], { warning: Math.round((c2[index].warning + s2) * 100) / 100 })
                                            root.thresholdData = c2
                                        }
                                    }
                                }

                                Rectangle { width: 1; height: 26; color: root._cardBorder; anchors.verticalCenter: parent.verticalCenter }

                                // Alarm
                                Row {
                                    spacing: 5; anchors.verticalCenter: parent.verticalCenter
                                    Text { text: "Alarm"; color: root._alarm; font.pixelSize: 11; anchors.verticalCenter: parent.verticalCenter }
                                    StepBtn {
                                        label: "−"; accent: root._alarm
                                        onClicked: {
                                            var s3 = modelData.unit === "bar" ? 0.1 : 1
                                            var c3 = root.thresholdData.slice()
                                            c3[index] = Object.assign({}, c3[index], { alarm: Math.round((c3[index].alarm - s3) * 100) / 100 })
                                            root.thresholdData = c3
                                        }
                                    }
                                    Rectangle {
                                        width: 54; height: 26; radius: 4
                                        color: Qt.rgba(root._alarm.r*0.08, root._alarm.g*0.08, root._alarm.b*0.08, 1)
                                        border.color: root._alarm; border.width: 1
                                        Text {
                                            anchors.centerIn: parent
                                            text: modelData.alarm.toFixed(modelData.unit === "bar" ? 2 : 0)
                                            color: root._alarm; font.pixelSize: 13; font.bold: true
                                        }
                                    }
                                    StepBtn {
                                        label: "+"; accent: root._alarm
                                        onClicked: {
                                            var s4 = modelData.unit === "bar" ? 0.1 : 1
                                            var c4 = root.thresholdData.slice()
                                            c4[index] = Object.assign({}, c4[index], { alarm: Math.round((c4[index].alarm + s4) * 100) / 100 })
                                            root.thresholdData = c4
                                        }
                                    }
                                }

                                Rectangle { width: 1; height: 26; color: root._cardBorder; anchors.verticalCenter: parent.verticalCenter }

                                // Direction toggle
                                Row {
                                    spacing: 4; anchors.verticalCenter: parent.verticalCenter
                                    Repeater {
                                        model: [["▲ HIGH", "high"], ["▼ LOW", "low"]]
                                        Rectangle {
                                            required property var modelData
                                            property bool _sel: {
                                                var oi = outerDelegate.index
                                                var td = root.thresholdData
                                                if (oi < 0 || oi >= td.length) return false
                                                return (td[oi].alarmDirection || "high") === modelData[1]
                                            }
                                            width: 60; height: 26; radius: 5
                                            color: _sel
                                                   ? Qt.rgba(root._cyan.r*0.14, root._cyan.g*0.14, root._cyan.b*0.14, 1)
                                                   : Qt.rgba(root._cyan.r*0.04, root._cyan.g*0.04, root._cyan.b*0.04, 1)
                                            border.color: _sel ? root._cyan : Qt.rgba(root._cyan.r*0.22, root._cyan.g*0.22, root._cyan.b*0.22, 1)
                                            border.width: 1
                                            Text {
                                                anchors.centerIn: parent; text: parent.modelData[0]
                                                color: parent._sel ? root._cyan : root._textSec
                                                font.pixelSize: 10; font.bold: parent._sel
                                            }
                                            MouseArea {
                                                anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                                onClicked: {
                                                    var oi = outerDelegate.index
                                                    var c = root.thresholdData.slice()
                                                    c[oi] = Object.assign({}, c[oi], { alarmDirection: parent.modelData[1] })
                                                    root.thresholdData = c
                                                }
                                            }
                                        }
                                    }
                                }

                                Rectangle { width: 1; height: 26; color: root._cardBorder; anchors.verticalCenter: parent.verticalCenter }

                                // Save / Cancel
                                Row {
                                    spacing: 6; anchors.verticalCenter: parent.verticalCenter

                                    Rectangle {
                                        width: 60; height: 26; radius: 5
                                        color: _saveMa.containsMouse
                                               ? Qt.rgba(root._green.r*0.22, root._green.g*0.22, root._green.b*0.22, 1)
                                               : Qt.rgba(root._green.r*0.08, root._green.g*0.08, root._green.b*0.08, 1)
                                        border.color: root._green; border.width: 1
                                        Text { anchors.centerIn: parent; text: "Save"; color: root._green; font.pixelSize: 11; font.bold: true }
                                        MouseArea {
                                            id: _saveMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: {
                                                if (!root.hasAdmin()) return
                                                admin.setSensorThreshold(modelData.key, modelData.warning, modelData.alarm)
                                                admin.setSensorDirection(modelData.key, modelData.alarmDirection || "high")
                                                root.editingIndex = -1
                                            }
                                        }
                                    }

                                    Rectangle {
                                        width: 28; height: 26; radius: 5
                                        color: _cancelMa.containsMouse ? "#2e0d0d" : "#1a0808"
                                        border.color: root._alarm; border.width: 1
                                        Text { anchors.centerIn: parent; text: "✕"; color: root._alarm; font.pixelSize: 12 }
                                        MouseArea {
                                            id: _cancelMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                                            onClicked: root.editingIndex = -1
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }

        // ── Other Settings Card ───────────────────────────────────────────────
        Item {
            width: parent.width - leftCol.width - 12
            height: parent.height

            Card {
                anchors.fill: parent

                Item {
                    id: otherHdr
                    anchors.top: parent.top; anchors.topMargin: 14
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    height: 22
                    Text {
                        anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                        text: "OTHER SETTINGS"
                        color: root._textHdr; font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                    }
                }

                Rectangle {
                    anchors.top: otherHdr.bottom; anchors.topMargin: 10
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    height: 1; color: root._cardBorder
                }

                Text {
                    anchors.top: otherHdr.bottom; anchors.topMargin: 22
                    anchors.left: parent.left; anchors.leftMargin: 16
                    anchors.right: parent.right; anchors.rightMargin: 16
                    text: "Additional settings will appear here as features are added."
                    color: root._textSec; font.pixelSize: 12
                    wrapMode: Text.WordWrap
                }
            }
        }
    }
}
