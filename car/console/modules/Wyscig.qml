import QtQuick 6.8
import console 1.0

// Module 7 — Wyścig (configKind none, fixed channels, pit-wall data). Six
// sections separated by a hairline: countdown to the flag, target/best lap
// with the delta spelled out and an on-target badge, position in class with
// a freshness bar, gap to the car ahead, stint clock, fuel-laps-left band.
// This is a driving-view module (spec R3.6 colour rule): no decorative
// state colour anywhere — only the ✓ badge outline and the overtime
// red/blink are allowed; the freshness bar is bone/slate only. See
// task-7-brief.md Interfaces / spec R26. Contract block below is
// intentionally duplicated (not inherited) per every console module in
// this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 1
    readonly property bool menuActive: dashboard.gaugeMenuActive.length > sectionIndex ? dashboard.gaugeMenuActive[sectionIndex] : false
    // configKind "none" — no sensors/style config to read besides `style`
    // itself (styleCount is 1, so this is a no-op today, kept for parity
    // with every other module's contract block).
    function applySlotConfig() {
        var cfgs = dashboard.slotConfigs
        if (!cfgs || cfgs.length <= sectionIndex) return
        var c = cfgs[sectionIndex].config || {}
        if (c.style) style = Math.max(1, Math.min(styleCount, c.style))
    }
    Component.onCompleted: applySlotConfig()
    Connections {
        target: dashboard
        function onSlotConfigsChanged() { applySlotConfig() }
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== sectionIndex || !menuActive) return
            if (btn === "Left") style = style > 1 ? style - 1 : styleCount
            if (btn === "Right") style = style < styleCount ? style + 1 : 1
        }
    }

    function hasAdmin() { return typeof admin !== "undefined" && admin !== null }

    // ── Time formatters (H:MM:SS / M:SS.mmm — no leading zero on hours, per
    // the mockup: raceRemaining 13267 -> "3:41:07", stintElapsedWall 2480
    // -> "0:41:20") ──────────────────────────────────────────────────────
    function fmtRace(secs) {
        if (secs === undefined || secs === null || isNaN(secs)) return "—:—:—"
        var s = Math.max(0, Math.floor(secs))
        var h = Math.floor(s / 3600)
        var m = Math.floor((s % 3600) / 60)
        var ss = s % 60
        return h + ":" + (m < 10 ? "0" : "") + m + ":" + (ss < 10 ? "0" : "") + ss
    }
    function fmtLap3(secs) {
        if (secs === undefined || secs === null || !(secs > 0)) return "—:—.———"
        var m = Math.floor(secs / 60)
        var s = Math.floor(secs % 60)
        var ms = Math.round((secs - Math.floor(secs)) * 1000)
        if (ms >= 1000) { ms -= 1000; s += 1; if (s >= 60) { s -= 60; m += 1 } }
        var mss = (ms < 100 ? "0" : "") + (ms < 10 ? "0" : "") + ms
        return m + ":" + (s < 10 ? "0" : "") + s + "." + mss
    }
    // Minus sign is U+2212 (matches docs/design/console-mockup.html's
    // "najlepsze · −0.19 s"), not a plain hyphen.
    function deltaStr(best, target) {
        if (!(target > 0) || !(best > 0)) return ""
        var d = best - target
        var sign = d < 0 ? "−" : "+"
        return sign + Math.abs(d).toFixed(2) + " s"
    }
    function gapLabel(pos) {
        return (pos !== undefined && pos !== null && pos > 1) ? ("strata do P" + (pos - 1)) : "strata do lidera"
    }
    function gapValue(g) {
        return (g !== undefined && g !== null && g > 0) ? ("+" + Math.round(g) + " s") : "—"
    }

    readonly property bool overtime: root.hasAdmin() && admin.raceCountdownStarted && admin.raceRemaining <= 0
    readonly property bool onTarget: root.hasAdmin() && admin.targetLapTime > 0 && admin.bestLapTime > 0
                                      && Math.abs(admin.bestLapTime - admin.targetLapTime) <= 0.3

    // Freshness: 1.0 right after a pit-wall update, decaying to 0 over
    // admin.positionDecayDuration — "(SensorFeed.tick, …)" forces this to
    // re-evaluate every tick since it depends on wall-clock `admin.now`,
    // per task-7-brief.md carried item 5.
    readonly property real freshness: (SensorFeed.tick, root._freshness())
    function _freshness() {
        if (!root.hasAdmin() || !admin.lastPositionUpdateTs || admin.positionDecayDuration <= 0) return 0.0
        var elapsed = admin.now - admin.lastPositionUpdateTs
        return Math.max(0.0, Math.min(1.0, 1.0 - elapsed / admin.positionDecayDuration))
    }

    readonly property bool fuelKnown: root.hasAdmin() && admin.fuelPerLapPct !== undefined
                                       && admin.fuelPerLapPct !== null && admin.fuelPerLapPct !== 0
    readonly property string fuelLabel: root.fuelKnown
        ? ("paliwo · " + Math.round(admin.fuelLapsLeft) + " z " + Math.round(admin.lapsToFlag) + " okr. do mety")
        : "paliwo — brak danych o zużyciu"
    readonly property var fuelThr: root.hasAdmin() ? ({min: 0, max: 50, warning: admin.lapsToFlag,
                                                         alarm: admin.lapsToFlag * 0.8, direction: "low"}) : null

    // Row heights are fixed (content-sized). Each row is an Item, not a
    // Column-of-Text: Saira's line-metrics box is much taller than its
    // visible ink (measured: pixelSize 30 -> implicitHeight ~48, but
    // cap-height ~21 — see task-7-report.md), so stacking label-then-value
    // via a Column (positioning the value at label.implicitHeight +
    // spacing) overflowed rows into their neighbours (fix round 1). Anchoring
    // the label to the row's own top and the value to its own bottom
    // instead keeps each row's *ink* near its edges regardless of that
    // slack, letting rows sit closer together than the raw metrics suggest
    // — matching the mockup's own compressed `line-height:.86`. `gapPx`
    // absorbs whatever's left of the content column so the six sections +
    // five hairlines fill it exactly (mirrors the mockup's
    // `justify-content:space-between`).
    Item {
        id: content
        anchors.fill: parent
        anchors.leftMargin: Theme.slotPadH
        anchors.rightMargin: Theme.slotPadH
        // Vertical padding is tighter than Theme.slotPadV (16): this is the
        // one module where six dense sections must fit 334px, and the
        // mockup itself overrides its `.slot` padding to a slimmer value
        // for exactly this module (console-mockup.html's `<!-- 5
        // race_info -->` slot has an inline `padding:calc(8 * var(--u))
        // calc(6 * var(--u))` — 8px vertical at this render size — on top
        // of `.ri`'s own 2px). Horizontal still matches Theme.slotPadH.
        anchors.topMargin: 8
        anchors.bottomMargin: 8

        readonly property int bigH: 63
        readonly property int rowH: 52
        readonly property int fuelH: 37
        readonly property int hrH: 1
        readonly property real fixedSum: bigH + rowH * 4 + fuelH + hrH * 5
        readonly property real gapPx: Math.max(0, (content.height - fixedSum) / 10)

        Column {
            anchors.fill: parent
            spacing: content.gapPx

            // ---- do mety ----
            Item {
                width: parent.width
                height: content.bigH
                Text { anchors.top: parent.top; text: "do mety"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slateHi }
                Text {
                    anchors.bottom: parent.bottom
                    text: root.hasAdmin() ? root.fmtRace(admin.raceRemaining) : "—:—:—"
                    font.family: Theme.fontDigitsBold
                    font.pixelSize: 40
                    color: root.overtime ? Theme.redline : Theme.bone
                    SequentialAnimation on opacity {
                        running: root.overtime
                        loops: Animation.Infinite
                        NumberAnimation { to: 0.35; duration: 600; easing.type: Easing.InOutSine }
                        NumberAnimation { to: 1.0; duration: 600; easing.type: Easing.InOutSine }
                    }
                }
            }

            Rectangle { width: parent.width; height: content.hrH; color: Theme.rule }

            // ---- cel | najlepsze ----
            Row {
                id: twoRow
                width: parent.width
                height: content.rowH
                spacing: 10

                Item {
                    width: (twoRow.width - 1 - 2 * twoRow.spacing) / 2
                    height: twoRow.height
                    Text { anchors.top: parent.top; text: "cel"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slateHi }
                    Text {
                        anchors.bottom: parent.bottom
                        text: root.hasAdmin() ? root.fmtLap3(admin.targetLapTime) : "—:—.———"
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 30
                        color: Theme.slateHi
                    }
                }

                Rectangle { width: 1; height: twoRow.height; color: Theme.rule }

                Item {
                    id: bestCol
                    width: (twoRow.width - 1 - 2 * twoRow.spacing) / 2
                    height: twoRow.height
                    Text {
                        anchors.top: parent.top
                        anchors.left: parent.left
                        anchors.right: parent.right
                        text: "najlepsze" + (root.hasAdmin() && root.deltaStr(admin.bestLapTime, admin.targetLapTime) !== ""
                                              ? (" · " + root.deltaStr(admin.bestLapTime, admin.targetLapTime)) : "")
                        font.family: Theme.fontText
                        font.pixelSize: 14
                        color: Theme.slateHi
                        elide: Text.ElideRight
                    }
                    Text {
                        id: bestDigit
                        anchors.bottom: parent.bottom
                        anchors.left: parent.left
                        text: root.hasAdmin() ? root.fmtLap3(admin.bestLapTime) : "—:—.———"
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 30
                        color: Theme.bone
                    }
                    Rectangle {
                        visible: root.onTarget
                        anchors.left: bestDigit.right
                        anchors.leftMargin: 9
                        anchors.verticalCenter: bestDigit.verticalCenter
                        width: 26; height: 26; radius: 13
                        color: "transparent"
                        border.width: 2
                        border.color: Theme.slateHi
                        Text { anchors.centerIn: parent; text: "✓"; color: Theme.bone; font.family: Theme.fontText; font.pixelSize: 15 }
                    }
                }
            }

            Rectangle { width: parent.width; height: content.hrH; color: Theme.rule }

            // ---- pozycja w klasie ----
            Item {
                width: parent.width
                height: content.rowH
                Text { anchors.top: parent.top; text: "pozycja w klasie"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slateHi }
                Text {
                    id: posDigit
                    anchors.bottom: parent.bottom
                    anchors.left: parent.left
                    text: (root.hasAdmin() && admin.positionInClass > 0) ? ("P" + admin.positionInClass) : "—"
                    font.family: Theme.fontDigitsBold
                    font.pixelSize: 30
                    color: Theme.bone
                }
                Rectangle {
                    anchors.left: posDigit.right
                    anchors.leftMargin: 12
                    anchors.right: parent.right
                    anchors.verticalCenter: posDigit.verticalCenter
                    height: 9
                    // Closest Theme token to the mockup's own freshness-
                    // track colour (a plain dark box, not a translucent
                    // Theme.track overlay).
                    color: Theme.panel2
                    Rectangle {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.bottom: parent.bottom
                        width: parent.width * root.freshness
                        color: Qt.rgba(Theme.bone.r, Theme.bone.g, Theme.bone.b, 0.45)
                    }
                }
            }

            Rectangle { width: parent.width; height: content.hrH; color: Theme.rule }

            // ---- strata do P(n-1) ----
            Item {
                width: parent.width
                height: content.rowH
                Text {
                    anchors.top: parent.top
                    text: root.hasAdmin() ? root.gapLabel(admin.positionInClass) : "strata do lidera"
                    font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slateHi
                }
                Text {
                    anchors.bottom: parent.bottom
                    text: root.hasAdmin() ? root.gapValue(admin.gapAhead) : "—"
                    font.family: Theme.fontDigitsBold
                    font.pixelSize: 30
                    color: Theme.bone
                }
            }

            Rectangle { width: parent.width; height: content.hrH; color: Theme.rule }

            // ---- stint ----
            Item {
                width: parent.width
                height: content.rowH
                Text { anchors.top: parent.top; text: "stint"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slateHi }
                Text {
                    anchors.bottom: parent.bottom
                    text: (root.hasAdmin() && admin.stintStarted) ? root.fmtRace(admin.stintElapsedWall) : "0:00:00"
                    font.family: Theme.fontDigitsBold
                    font.pixelSize: 30
                    color: Theme.bone
                }
            }

            Rectangle { width: parent.width; height: content.hrH; color: Theme.rule }

            // ---- paliwo ----
            Item {
                width: parent.width
                height: content.fuelH
                Text {
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    text: root.fuelLabel
                    font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slateHi
                    elide: Text.ElideRight
                }
                Band {
                    visible: root.fuelKnown
                    anchors.bottom: parent.bottom
                    width: parent.width
                    dense: true
                    value: root.hasAdmin() ? admin.fuelLapsLeft : NaN
                    thr: root.fuelThr
                }
            }
        }
    }
}
