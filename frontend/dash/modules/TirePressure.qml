import QtQuick 6.8
import QtQuick.Controls 6.8

ModuleBase {
    id: root

    property bool adjusting: dashReady && sectionIndex >= 0 && dash.gaugeAdjusting.length > sectionIndex
                             ? dash.gaugeAdjusting[sectionIndex] : false

    property int selectedOptionIndex: 0

    // Pit-wall mirror of this slot's menu: the two range options + cursor.
    function reportMenu() {
        if (!menuActive) { dash.report_ui("slot" + sectionIndex, null); return }
        dash.report_ui("slot" + sectionIndex, { "kind": "list", "title": "TIRE PRESSURE",
                                                     "items": ["MIN  " + minPressure.toFixed(2) + " bar", "MAX  " + maxPressure.toFixed(2) + " bar"],
                                                     "index": selectedOptionIndex })
    }
    onMenuActiveChanged: reportMenu()
    onSelectedOptionIndexChanged: if (menuActive) reportMenu()
    onMinPressureChanged: if (menuActive) reportMenu()
    onMaxPressureChanged: if (menuActive) reportMenu()

    property real minPressure: 2.0
    property real maxPressure: 3.0

    // The four pressures by channel key; a corner without a fresh reading shows "—".
    property bool aFL: values["tire_pressure_fl"] !== undefined
    property bool aFR: values["tire_pressure_fr"] !== undefined
    property bool aRL: values["tire_pressure_rl"] !== undefined
    property bool aRR: values["tire_pressure_rr"] !== undefined
    property real pFL: aFL ? values["tire_pressure_fl"] : 0
    property real pFR: aFR ? values["tire_pressure_fr"] : 0
    property real pRL: aRL ? values["tire_pressure_rl"] : 0
    property real pRR: aRR ? values["tire_pressure_rr"] : 0

    function pressureColor(val) {
        if (val <= 0) return "#555555"
        if (val < minPressure || val > maxPressure) return "#E74C3C"
        if (val < minPressure + 0.15 || val > maxPressure - 0.15) return "#F39C12"
        return "#2ECC71"
    }

    // Up/Down pick which threshold is highlighted, Left/Right nudge its value.
    // OK/Cancel close the menu — those are owned centrally by Python at the
    // gauge-menu level (see handle_button), so the module must not consume them
    // (and there was no single-menu-close slot to call anyway).
    function handleButton(btn) {
        if (!menuActive) return
        if (btn === "Up")        selectedOptionIndex = (selectedOptionIndex - 1 + 2) % 2
        else if (btn === "Down") selectedOptionIndex = (selectedOptionIndex + 1) % 2
        else if (btn === "Left") {
            if (selectedOptionIndex === 0) minPressure = Math.max(0, minPressure - 0.05)
            else                           maxPressure = Math.max(0, maxPressure - 0.05)
        } else if (btn === "Right") {
            if (selectedOptionIndex === 0) minPressure += 0.05
            else                           maxPressure += 0.05
        }
    }

    // Inline component for pressure readout
    component PressureBadge: Column {
        id: badge
        property real pressureValue: 0.0
        property bool hasValue: false
        property string wheelLabel: ""
        property color accentColor: "#555"
        property bool alignRight: false

        spacing: 0
        width: valText.implicitWidth

        Text {
            text: badge.wheelLabel
            color: "#666"
            font.pixelSize: Math.max(10, root.height * 0.03)
            font.bold: true
            font.letterSpacing: 1
            horizontalAlignment: badge.alignRight ? Text.AlignRight : Text.AlignLeft
            width: parent.width
        }

        Text {
            id: valText
            text: badge.hasValue ? badge.pressureValue.toFixed(2) : "—"
            color: badge.accentColor
            font.pixelSize: Math.max(24, root.height * 0.088)
            font.bold: true
            horizontalAlignment: badge.alignRight ? Text.AlignRight : Text.AlignLeft
        }

        Text {
            text: "bar"
            color: "#444"
            font.pixelSize: Math.max(9, root.height * 0.025)
            horizontalAlignment: badge.alignRight ? Text.AlignRight : Text.AlignLeft
            width: parent.width
        }
    }

    // === MAIN VIEW ===
    Item {
        id: mainContent
        anchors.fill: parent
        anchors.margins: 8
        visible: !menuActive

        // Car layout proportions
        property real carW: width * 0.28
        property real carH: height * 0.80
        property real carX: (width - carW) / 2
        property real carY: (height - carH) / 2
        property real frontCY: carY + carH * 0.185
        property real rearCY: carY + carH * 0.745

        Text {
            text: "TIRE PRESSURE"
            color: "#3a3a3a"
            font.pixelSize: Math.max(9, root.height * 0.025)
            font.bold: true
            font.letterSpacing: 2
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: parent.top
        }

        // Car silhouette
        Canvas {
            id: carCanvas
            anchors.fill: parent
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()

            onPaint: {
                var ctx = getContext("2d")
                ctx.clearRect(0, 0, width, height)

                var mc = mainContent
                var cx = mc.carX + mc.carW / 2
                var bw = mc.carW
                var bh = mc.carH
                var top_ = mc.carY
                var bot = top_ + bh

                var noseW = bw * 0.55
                var noseL = cx - noseW / 2
                var noseR = cx + noseW / 2
                var bodyL = cx - bw / 2
                var bodyR = cx + bw / 2

                // Car body
                ctx.beginPath()
                ctx.fillStyle = "#1e1e1e"
                ctx.strokeStyle = "#333"
                ctx.lineWidth = 1.5
                ctx.moveTo(bodyL + 3, bot)
                ctx.quadraticCurveTo(cx, bot + 6, bodyR - 3, bot)
                ctx.lineTo(bodyR, top_ + bh * 0.35)
                ctx.lineTo(noseR, top_ + bh * 0.1)
                ctx.quadraticCurveTo(cx, top_ - 3, noseL, top_ + bh * 0.1)
                ctx.lineTo(bodyL, top_ + bh * 0.35)
                ctx.closePath()
                ctx.fill()
                ctx.stroke()

                // Center line
                ctx.beginPath()
                ctx.strokeStyle = "#282828"
                ctx.lineWidth = 1
                ctx.moveTo(cx, top_ + bh * 0.15)
                ctx.lineTo(cx, top_ + bh * 0.88)
                ctx.stroke()

                // Cockpit
                var cpW = bw * 0.42
                var cpH = bh * 0.15
                var cpX = cx - cpW / 2
                var cpY = top_ + bh * 0.38
                ctx.fillStyle = "#171717"
                ctx.strokeStyle = "#282828"
                ctx.lineWidth = 1
                roundRect(ctx, cpX, cpY, cpW, cpH, 5)
                ctx.fill()
                ctx.stroke()

                // Rear wing
                var wingW = bw * 1.1
                var wingH = bh * 0.02
                var wingX = cx - wingW / 2
                var wingY = bot + 4
                ctx.fillStyle = "#222"
                ctx.strokeStyle = "#333"
                ctx.lineWidth = 1
                roundRect(ctx, wingX, wingY, wingW, wingH, 2)
                ctx.fill()
                ctx.stroke()

                // Front splitter
                var spW = noseW * 0.8
                var spH = bh * 0.015
                var spX = cx - spW / 2
                var spY = top_ - 2
                ctx.fillStyle = "#222"
                ctx.strokeStyle = "#333"
                roundRect(ctx, spX, spY, spW, spH, 1)
                ctx.fill()
                ctx.stroke()

                // Wheels
                var ww = bw * 0.18
                var wh = bh * 0.13
                var wGap = bw * 0.08
                drawWheel(ctx, bodyL - ww - wGap, top_ + bh * 0.12, ww, wh)
                drawWheel(ctx, bodyR + wGap, top_ + bh * 0.12, ww, wh)
                drawWheel(ctx, bodyL - ww - wGap, top_ + bh * 0.68, ww, wh)
                drawWheel(ctx, bodyR + wGap, top_ + bh * 0.68, ww, wh)
            }

            function roundRect(ctx, x, y, w, h, r) {
                ctx.beginPath()
                ctx.moveTo(x + r, y)
                ctx.lineTo(x + w - r, y)
                ctx.arcTo(x + w, y, x + w, y + r, r)
                ctx.lineTo(x + w, y + h - r)
                ctx.arcTo(x + w, y + h, x + w - r, y + h, r)
                ctx.lineTo(x + r, y + h)
                ctx.arcTo(x, y + h, x, y + h - r, r)
                ctx.lineTo(x, y + r)
                ctx.arcTo(x, y, x + r, y, r)
                ctx.closePath()
            }

            function drawWheel(ctx, x, y, w, h) {
                ctx.fillStyle = "#111"
                ctx.strokeStyle = "#3a3a3a"
                ctx.lineWidth = 1
                roundRect(ctx, x, y, w, h, 3)
                ctx.fill()
                ctx.stroke()
            }
        }

        // Pressure labels positioned outside the wheels
        PressureBadge {
            pressureValue: pFL; wheelLabel: "FL"; hasValue: aFL
            accentColor: aFL ? pressureColor(pFL) : "#555555"; alignRight: true
            anchors.right: parent.horizontalCenter
            anchors.rightMargin: mainContent.carW * 0.76 + 8
            y: mainContent.frontCY - height / 2
        }

        PressureBadge {
            pressureValue: pFR; wheelLabel: "FR"; hasValue: aFR
            accentColor: aFR ? pressureColor(pFR) : "#555555"
            anchors.left: parent.horizontalCenter
            anchors.leftMargin: mainContent.carW * 0.76 + 8
            y: mainContent.frontCY - height / 2
        }

        PressureBadge {
            pressureValue: pRL; wheelLabel: "RL"; hasValue: aRL
            accentColor: aRL ? pressureColor(pRL) : "#555555"; alignRight: true
            anchors.right: parent.horizontalCenter
            anchors.rightMargin: mainContent.carW * 0.76 + 8
            y: mainContent.rearCY - height / 2
        }

        PressureBadge {
            pressureValue: pRR; wheelLabel: "RR"; hasValue: aRR
            accentColor: aRR ? pressureColor(pRR) : "#555555"
            anchors.left: parent.horizontalCenter
            anchors.leftMargin: mainContent.carW * 0.76 + 8
            y: mainContent.rearCY - height / 2
        }
    }

    // The menu (ChannelPicker.qml) has no channel list here: its body is the
    // two threshold cards, MIN and MAX.
    ChannelPicker {
        active: root.menuActive
        title: root.adjusting ? "ADJUST PRESSURE" : "TIRE PRESSURE"
        hint: "\u25b2\u25bc  SELECT   \u00b7   \u25c0\u25b6  ADJUST   \u00b7   OK/CANCEL  CLOSE"
        extra: Component {
            Item {
                Column {
                    anchors.centerIn: parent
                    spacing: 14
                    Repeater {
                        model: [{ "label": "MIN", "value": root.minPressure }, { "label": "MAX", "value": root.maxPressure }]
                        delegate: Rectangle {
                            required property int index
                            required property var modelData
                            readonly property bool current: root.selectedOptionIndex === index
                            width: 260; height: 56; radius: 6
                            color: current ? "#16334a" : "#0f141b"
                            border.color: current ? "#29ABE2" : "#1e2a38"
                            border.width: current ? 2 : 1
                            scale: current ? 1.0 : 0.97
                            Behavior on scale { NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
                            Behavior on border.color { ColorAnimation { duration: 130 } }
                            Rectangle {
                                visible: parent.current
                                anchors.left: parent.left; anchors.top: parent.top; anchors.bottom: parent.bottom
                                width: 4; radius: 2; color: "#29ABE2"
                                SequentialAnimation on opacity {
                                    running: parent.visible; loops: Animation.Infinite
                                    NumberAnimation { to: 1.0; duration: 600 }
                                    NumberAnimation { to: 0.4; duration: 600 }
                                }
                            }
                            Text {
                                text: parent.modelData.label; color: "#29ABE2"; font.pixelSize: 13; font.bold: true; font.letterSpacing: 2
                                anchors.left: parent.left; anchors.leftMargin: 18; anchors.verticalCenter: parent.verticalCenter
                            }
                            Text {
                                text: parent.modelData.value.toFixed(2) + " bar"
                                color: parent.current ? "#FFFFFF" : "#566776"
                                font.pixelSize: 24; font.bold: true; font.family: "monospace"
                                anchors.right: parent.right; anchors.rightMargin: 18; anchors.verticalCenter: parent.verticalCenter
                            }
                        }
                    }
                }
            }
        }
    }

    // Physical/remote buttons reach modules via dash.buttonPressed. This
    // block was missing, so the pressure MIN/MAX menu never received input.
    Connections {
        target: dash
        function onButtonPressed(btn) {
            if (dash.selectedSection !== root.sectionIndex) return
            if (dash.dashboardLevel !== 3 || !menuActive) return
            handleButton(btn)
        }
    }
}
