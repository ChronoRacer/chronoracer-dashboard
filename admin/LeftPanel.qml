import QtQuick 6.8

Item {
    id: root
    anchors.fill: parent

    property var win: null

    function hasAdmin()  { return typeof admin !== "undefined" && admin !== null }
    function canRisk()   { return !isDriving() || (hasAdmin() && admin.adminUnlocked) }
    function isDriving() { return hasAdmin() && admin.adminMode === "driving" }

    // ── Design tokens (match OverviewTab / AdminWindow theme) ────────────────
    readonly property color _card:      "#1a1e2b"
    readonly property color _border:    "#232b3d"
    readonly property color _cyan:      "#29ABE2"
    readonly property color _textPri:   "#e8edf2"
    readonly property color _textSec:   "#7a8a9a"
    readonly property color _textDim:   "#3a4a5a"
    readonly property color _textHdr:   "#c8d8e8"
    readonly property color _alarm:     "#E74C3C"
    readonly property color _warn:      "#F39C12"
    readonly property color _green:     "#2ECC71"

    // ── ALARMS section ───────────────────────────────────────────────────────
    Item {
        id: alarmSection
        anchors { top: parent.top; left: parent.left; right: parent.right
                  topMargin: 12; leftMargin: 10; rightMargin: 10 }
        height: _alarmHdr.height + (dashboard.hasAlarms ? 10 + _alarmList.height : 0)
        Behavior on height { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        clip: true

        // Header row
        Row {
            id: _alarmHdr
            anchors.top: parent.top; anchors.left: parent.left
            spacing: 8

            // Status dot
            Rectangle {
                width: 8; height: 8; radius: 4
                anchors.verticalCenter: parent.verticalCenter
                color: dashboard.hasAlarms ? root._alarm : root._green
                Behavior on color { ColorAnimation { duration: 300 } }
            }

            Text {
                text: "ALARMS"
                color: root._textHdr
                font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                anchors.verticalCenter: parent.verticalCenter
            }

            // Count badge
            Rectangle {
                visible: dashboard.hasAlarms
                width: Math.max(22, _badge.implicitWidth + 10); height: 16; radius: 8
                color: "#2a0d0d"; border.color: root._alarm; border.width: 1
                anchors.verticalCenter: parent.verticalCenter
                Text {
                    id: _badge
                    anchors.centerIn: parent
                    text: dashboard.activeWarnings.length.toString()
                    color: "#FF9090"; font.pixelSize: 9; font.bold: true
                }
            }

            // All clear
            Text {
                visible: !dashboard.hasAlarms
                anchors.verticalCenter: parent.verticalCenter
                text: "✓  ALL CLEAR"
                color: root._green; font.pixelSize: 9; font.bold: true; font.letterSpacing: 1
            }
        }

        // Alarm list
        Item {
            id: _alarmList
            anchors.top: _alarmHdr.bottom; anchors.topMargin: 10
            anchors.left: parent.left; anchors.right: parent.right
            visible: dashboard.hasAlarms
            height: Math.min(3 * 42 + 2 * 4, dashboard.activeWarnings.length * 46 - 4)
            clip: true

            ListView {
                anchors.fill: parent
                clip: true; spacing: 4
                model: dashboard.activeWarnings
                delegate: Rectangle {
                    required property var modelData
                    width: ListView.view.width; height: 42; radius: 9
                    color: _alMa.containsMouse ? "#22100f" : "#1a0c0c"
                    border.color: _alMa.containsMouse ? root._alarm : "#4a1515"
                    border.width: 1
                    Behavior on color       { ColorAnimation { duration: 80 } }
                    Behavior on border.color { ColorAnimation { duration: 80 } }

                    // Left accent bar
                    Rectangle {
                        x: 0; y: 4; width: 3; height: parent.height - 8; radius: 2
                        color: root._alarm
                    }

                    // Sensor name
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 12
                        anchors.right: parent.right; anchors.rightMargin: 40
                        anchors.bottom: parent.verticalCenter; anchors.bottomMargin: 1
                        text: modelData.name
                        color: root._textPri; font.pixelSize: 12; font.bold: true
                        elide: Text.ElideRight
                    }

                    // Value / limit
                    Text {
                        anchors.left: parent.left; anchors.leftMargin: 12
                        anchors.right: parent.right; anchors.rightMargin: 40
                        anchors.top: parent.verticalCenter; anchors.topMargin: 2
                        text: modelData.offline
                              ? "OFFLINE"
                              : modelData.value.toFixed(1) + "  /  limit " + modelData.alarm
                        color: "#FF8888"; font.pixelSize: 10
                        elide: Text.ElideRight
                    }

                    // Icon / action hint
                    Text {
                        anchors.right: parent.right; anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: _alMa.containsMouse ? "↗" : "⚠"
                        color: _alMa.containsMouse ? root._cyan : root._alarm
                        font.pixelSize: _alMa.containsMouse ? 15 : 18
                        Behavior on color { ColorAnimation { duration: 100 } }
                    }

                    MouseArea {
                        id: _alMa
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: {
                            if (!root.hasAdmin() || !root.win) return
                            var sl = dashboard.sensorList
                            for (var i = 0; i < sl.length; i++) {
                                if (sl[i].displayName === modelData.name) {
                                    admin.toggleChartChannel(sl[i].key)
                                    break
                                }
                            }
                            root.win.activeTab = 5
                        }
                    }
                }
            }
        }
    }

    // ── QUICK ACTIONS section ────────────────────────────────────────────────
    Item {
        id: qaSection
        anchors {
            top: alarmSection.bottom; topMargin: 12
            left: parent.left; right: parent.right; bottom: parent.bottom
            leftMargin: 10; rightMargin: 10; bottomMargin: 10
        }
        property real _cellW: Math.floor((width  - 8) / 3)
        property real _cellH: Math.floor((height - 22 - 3 * 5) / 4)

        // Header
        Row {
            id: _qaHdr
            anchors.top: parent.top; anchors.left: parent.left
            spacing: 8

            Rectangle {
                width: 8; height: 8; radius: 4
                anchors.verticalCenter: parent.verticalCenter
                color: root._cyan
            }
            Text {
                text: "QUICK ACTIONS"
                color: root._textHdr
                font.pixelSize: 10; font.bold: true; font.letterSpacing: 2
                anchors.verticalCenter: parent.verticalCenter
            }
        }

        // 3 × 4 grid
        Grid {
            anchors.top: _qaHdr.bottom; anchors.topMargin: 8
            anchors.left: parent.left
            columns: 3
            columnSpacing: 5; rowSpacing: 5

            Repeater {
                model: [
                    { label: "Pit Stop",   sub: "Box now",   icon: "⚙", color: "#F0923A", bg: "#1c1408", bgh: "#271c0e", on: true  },
                    { label: "Red Flag",   sub: "Stop race", icon: "⚑", color: "#E05555", bg: "#1a0c0c", bgh: "#23100f", on: true  },
                    { label: "Yellow",     sub: "Caution",   icon: "⚑", color: "#D4AA00", bg: "#1a1700", bgh: "#231f00", on: true  },
                    { label: "Engine Off", sub: "Cut power", icon: "⏻", color: "#29ABE2", bg: "#0e1820", bgh: "#121e2a", on: true  },
                    { label: "", sub: "", icon: "", color: "", bg: "", bgh: "", on: false },
                    { label: "", sub: "", icon: "", color: "", bg: "", bgh: "", on: false },
                    { label: "", sub: "", icon: "", color: "", bg: "", bgh: "", on: false },
                    { label: "", sub: "", icon: "", color: "", bg: "", bgh: "", on: false },
                    { label: "", sub: "", icon: "", color: "", bg: "", bgh: "", on: false },
                    { label: "", sub: "", icon: "", color: "", bg: "", bgh: "", on: false },
                    { label: "", sub: "", icon: "", color: "", bg: "", bgh: "", on: false },
                    { label: "", sub: "", icon: "", color: "", bg: "", bgh: "", on: false }
                ]
                delegate: Rectangle {
                    required property var modelData
                    required property int index

                    width:  qaSection._cellW
                    height: qaSection._cellH
                    radius: 10

                    color: modelData.on
                           ? (_ma.pressed        ? Qt.darker(modelData.bgh, 1.2)
                              : _ma.containsMouse ? modelData.bgh
                                                  : modelData.bg)
                           : (_ma.containsMouse  ? "#161e2a" : "#121825")

                    border.color: modelData.on
                                  ? (_ma.containsMouse ? modelData.color : Qt.darker(modelData.color, 2.2))
                                  : (_ma.containsMouse ? "#232b3d" : "#1a2030")
                    border.width: 1
                    Behavior on color        { ColorAnimation { duration: 100 } }
                    Behavior on border.color { ColorAnimation { duration: 100 } }

                    // Left accent stripe
                    Rectangle {
                        visible: modelData.on
                        x: 0; y: 6; width: 3; height: parent.height - 12; radius: 2
                        color: modelData.color
                        opacity: _ma.containsMouse ? 1.0 : 0.7
                        Behavior on opacity { NumberAnimation { duration: 120 } }
                    }

                    // Icon
                    Text {
                        visible: modelData.on
                        anchors.right: parent.right; anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        text: modelData.icon; color: modelData.color; font.pixelSize: 24
                        opacity: _ma.containsMouse ? 1.0 : 0.65
                        Behavior on opacity { NumberAnimation { duration: 120 } }
                    }

                    // Label
                    Text {
                        visible: modelData.on
                        anchors.left: parent.left; anchors.leftMargin: 12
                        anchors.right: parent.right; anchors.rightMargin: 42
                        anchors.bottom: parent.verticalCenter; anchors.bottomMargin: 1
                        text: modelData.label
                        color: root._textPri
                        font.pixelSize: 13; font.bold: true; elide: Text.ElideRight
                    }

                    // Sub-label
                    Text {
                        visible: modelData.on
                        anchors.left: parent.left; anchors.leftMargin: 12
                        anchors.right: parent.right; anchors.rightMargin: 42
                        anchors.top: parent.verticalCenter; anchors.topMargin: 2
                        text: modelData.sub
                        color: _ma.containsMouse ? root._textSec : root._textDim
                        font.pixelSize: 10; elide: Text.ElideRight
                        Behavior on color { ColorAnimation { duration: 100 } }
                    }

                    // Empty slot "+" placeholder
                    Text {
                        visible: !modelData.on
                        anchors.centerIn: parent
                        text: "+"
                        color: _ma.containsMouse ? "#3a4a5a" : "#232b3d"
                        font.pixelSize: 18
                        Behavior on color { ColorAnimation { duration: 100 } }
                    }

                    MouseArea {
                        id: _ma
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: modelData.on ? Qt.PointingHandCursor : Qt.ArrowCursor
                        onClicked: {
                            if (!modelData.on || !root.hasAdmin()) return
                            switch (index) {
                                case 0: admin.setFlagWithMessage("pit",  "PITSTOP NOW"); break
                                case 1: admin.setFlag("red");                             break
                                case 2: admin.setFlag("yellow");                          break
                                case 3: admin.setFlagWithMessage("info", "ENGINE OFF");  break
                            }
                        }
                    }
                }
            }
        }
    }
}
