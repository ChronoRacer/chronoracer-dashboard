import QtQuick 6.8
import console 1.0
import "../menuGlue.js" as MenuGlue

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

    // One label(top)+digit(bottom) pair, sized and positioned from *live*
    // TextMetrics.tightBoundingRect (the real glyph-ink extents of the
    // actual strings), not the font's implicitHeight/line-metrics box —
    // Saira's declared ascent/descent is much taller than its visible ink
    // (measured: pixelSize 30 -> implicitHeight ~48px, tight ink ~21px), so
    // stacking label-then-digit by implicitHeight overflowed rows into
    // their neighbours (fix round 1 — see task-7-report.md). `height` here
    // is therefore itself computed from the current `label`/`value` text,
    // not a guessed pixel constant, and reacts if either string changes
    // length. (Inline component must be declared as a child of the root
    // object, not a file-level sibling before it — qmllint/the QML engine
    // reject the latter as a syntax error.)
    component StatRow: Item {
        id: statRow
        property string label: ""
        property string value: ""
        property int digitPx: 30
        property color digitColor: Theme.bone
        property color labelColor: Theme.slateHi
        property alias labelItem: lblText
        property alias digitItem: digText
        // Visual gap between the label's ink-bottom and the digit's
        // ink-top — matches the mockup's `.ri .sec{gap:calc(3 *
        // var(--u))}` (~3px at this render size).
        readonly property int gapPx: 3

        TextMetrics { id: lblM; font.family: Theme.fontText; font.pixelSize: 14; text: statRow.label !== "" ? statRow.label : " " }
        TextMetrics { id: digM; font.family: Theme.fontDigitsBold; font.pixelSize: statRow.digitPx; text: statRow.value !== "" ? statRow.value : " " }

        readonly property real labelBaseline: -lblM.tightBoundingRect.y
        readonly property real labelInkBottom: lblM.tightBoundingRect.y + lblM.tightBoundingRect.height + statRow.labelBaseline
        readonly property real digitBaseline: statRow.labelInkBottom + statRow.gapPx - digM.tightBoundingRect.y
        readonly property real digitInkBottom: digM.tightBoundingRect.y + digM.tightBoundingRect.height + statRow.digitBaseline

        implicitHeight: statRow.digitInkBottom
        height: statRow.implicitHeight

        Text {
            id: lblText
            anchors.left: parent.left
            anchors.right: parent.right
            y: statRow.labelBaseline - baselineOffset
            text: statRow.label
            font.family: Theme.fontText
            font.pixelSize: 14
            color: statRow.labelColor
            elide: Text.ElideRight
        }
        Text {
            id: digText
            anchors.left: parent.left
            y: statRow.digitBaseline - baselineOffset
            text: statRow.value
            font.family: Theme.fontDigitsBold
            font.pixelSize: statRow.digitPx
            color: statRow.digitColor
        }
    }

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
    // SlotHost sets `sectionIndex` in the loaded item's onLoaded — AFTER
    // this module's own Component.onCompleted already ran applySlotConfig()
    // against slotConfigs[0] (sectionIndex's own literal default), which is
    // the *wrong* slot's config whenever this module isn't in slot 0 (task-8
    // report — SlotHost/menu cursor investigation). Re-apply once sectionIndex
    // is corrected to the real value.
    onSectionIndexChanged: applySlotConfig()

    // ── Module menu (three levels: styl → pozycja → kanał) ───────────────
    // `menu` is set by SlotHost.onLoaded to *this* slot's ModuleMenu.
    // Navigation is NOT decided here: every press is handed to
    // dashboard.menu_action() (backend/commands.py — the single copy of the
    // level rules, unit tested without Qt) and this module only executes
    // the action that comes back, so no button is ever handled twice.
    // Rendering a level is menuGlue.js's showLevel(); what belongs to this
    // module alone is only its styles, its positions, and what assigning a
    // channel to a position means for it.
    property var menu: null
    property int menuLevel: 2
    property int menuCell: 0
    readonly property var styleRows: [
        { name: "wyścig", value: "sześć pól danych z pit-wallu" }
    ]
    // configKind "none": the channels are fixed, so there are no positions
    // — and with a single style there is no style level either. The menu
    // opens on level 2, says it has nothing to change, and OK or Cancel
    // closes it (backend.commands.menu_action → "close_save").
    function _positionRows() { return [] }
    function _assign(cell, key) { }
    function _candidateRows() { return MenuGlue.candidates(dashboard, SensorFeed) }
    function _firstLevel() { return root.styleCount > 1 ? 1 : 2 }
    function _cursorCycles() { return false }
    function _defaultCursor(lvl) {
        if (lvl === 1) return root.style - 1
        if (lvl === 2) return root.menuCell
        var rows = root._positionRows()
        return MenuGlue.indexOfKey(root._candidateRows(),
                                   root.menuCell < rows.length ? rows[root.menuCell].key : "")
    }
    function _renderLevel() {
        if (!root.menuActive || !root.menu) return
        // A module whose position count can change under the cursor
        // (Nadzór's "okno" row exists only in style 2) must not keep a
        // stale cell index — it is what level 3 would assign to.
        var _rows = root._positionRows()
        if (root.menuCell > _rows.length - 1) root.menuCell = Math.max(0, _rows.length - 1)
        MenuGlue.showLevel({
            dashboard: dashboard, sensorFeed: SensorFeed, sectionIndex: root.sectionIndex,
            menu: root.menu, level: root.menuLevel, firstLevel: root._firstLevel(),
            style: root.style, styleCount: root.styleCount,
            label: MenuGlue.moduleLabel(dashboard, root.sectionIndex, "wyscig"),
            styleRows: root.styleRows, positionRows: root._positionRows(),
            candidateRows: root._candidateRows(),
            cursor: root._defaultCursor(root.menuLevel), cell: root.menuCell,
            cursorCycles: root._cursorCycles()
        })
    }
    function _goLevel(lvl) { if (root.menuLevel === lvl) root._renderLevel(); else root.menuLevel = lvl }
    // Rendering hangs off the level property, so the render harness can
    // park the menu on any level (--item-set module<Slot>:menuLevel=3,
    // tools/render_console.py) and get exactly what a real press produces.
    onMenuLevelChanged: root._renderLevel()
    function _syncMenu() {
        if (!root.menuActive) { if (root.menu) MenuGlue.closeReport(dashboard, root.sectionIndex); return }
        root.menuCell = 0
        root._goLevel(root._firstLevel())
    }
    onMenuActiveChanged: root._syncMenu()
    onMenuChanged: root._syncMenu()
    // A live style change is the whole point of level 1: the module under
    // the band redraws itself in the candidate style, the band's chips and
    // the pit-wall mirror follow.
    onStyleChanged: if (root.menuActive) root._renderLevel()

    Connections {
        target: dashboard
        function onSlotConfigsChanged() { applySlotConfig() }
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== root.sectionIndex || !root.menuActive || !root.menu) return
            var act = dashboard.menu_action(root.menuLevel, btn, root.styleCount,
                                             root._positionRows().length, root._cursorCycles())
            if (act === "style_prev") root.style = root.style > 1 ? root.style - 1 : root.styleCount
            else if (act === "style_next") root.style = root.style < root.styleCount ? root.style + 1 : 1
            else if (act === "cursor_prev" || act === "cursor_next") {
                root.menu.moveCursor(act === "cursor_prev" ? -1 : 1)
                if (root.menuLevel === 2) root.menuCell = root.menu.cursor
                MenuGlue.syncCursor({ dashboard: dashboard, sensorFeed: SensorFeed,
                                      sectionIndex: root.sectionIndex, menu: root.menu,
                                      cell: root.menuCell, firstLevel: root._firstLevel(),
                                      hasPositions: root._positionRows().length > 0,
                                      cursorCycles: root._cursorCycles() })
            }
            else if (act === "enter_positions") root._goLevel(2)
            else if (act === "enter_channel") root._goLevel(3)
            else if (act === "back_style") root._goLevel(1)
            else if (act === "back_positions") root._goLevel(2)
            else if (act === "apply_channel") {
                // An empty candidate list (no sensors configured yet) would
                // otherwise throw here and strand the menu on level 3 with
                // OK looking dead.
                if (root.menu.keys.length)
                    root._assign(root.menuCell, root.menu.keys[root.menu.cursor].key)
                root._goLevel(2)
            }
            // "close_save" needs nothing here: Python takes the menu down
            // (backend.commands.gauge_menu_should_close, from the level as
            // it was when the button went down). "ignore" likewise.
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

    // `gapPx` absorbs whatever's left of the content column so the six
    // sections + five hairlines fill it exactly (mirrors the mockup's
    // `justify-content:space-between`) — computed from the rows' own
    // (metric-derived, see StatRow above) heights, not a guessed constant.
    Item {
        id: content
        anchors.fill: parent
        // Matches the mockup's own override for this module: `<!-- 5
        // race_info -->`'s `.slot` has an inline `padding:calc(8 *
        // var(--u)) calc(6 * var(--u))` (8px vertical / 6px horizontal at
        // this render size) in place of the shared `.slot` rule's 16/18 —
        // fix round 1.
        anchors.leftMargin: 6
        anchors.rightMargin: 6
        anchors.topMargin: 8
        anchors.bottomMargin: 8

        readonly property int hrH: 1
        readonly property real fixedSum: bigRow.height + twoRow.height + posRow.height
                                          + gapRow.height + stintRow.height + fuelRow.height
                                          + hrH * 5
        readonly property real gapPx: Math.max(0, (content.height - fixedSum) / 10)

        Column {
            anchors.fill: parent
            spacing: content.gapPx

            // ---- do mety ----
            StatRow {
                id: bigRow
                width: parent.width
                digitPx: 40
                label: "do mety"
                value: root.hasAdmin() ? root.fmtRace(admin.raceRemaining) : "—:—:—"
                digitColor: root.overtime ? Theme.redline : Theme.bone
                SequentialAnimation on opacity {
                    running: root.overtime
                    loops: Animation.Infinite
                    NumberAnimation { to: 0.35; duration: 600; easing.type: Easing.InOutSine }
                    NumberAnimation { to: 1.0; duration: 600; easing.type: Easing.InOutSine }
                }
            }

            Rectangle { width: parent.width; height: content.hrH; color: Theme.rule }

            // ---- cel | najlepsze ----
            Row {
                id: twoRow
                width: parent.width
                height: Math.max(celRow.height, bestRow.height)
                spacing: 10

                StatRow {
                    id: celRow
                    width: (twoRow.width - 1 - 2 * twoRow.spacing) / 2
                    label: "cel"
                    value: root.hasAdmin() ? root.fmtLap3(admin.targetLapTime) : "—:—.———"
                    digitColor: Theme.slateHi
                }

                Rectangle { width: 1; height: twoRow.height; color: Theme.rule }

                StatRow {
                    id: bestRow
                    width: (twoRow.width - 1 - 2 * twoRow.spacing) / 2
                    label: "najlepsze" + (root.hasAdmin() && root.deltaStr(admin.bestLapTime, admin.targetLapTime) !== ""
                                           ? (" · " + root.deltaStr(admin.bestLapTime, admin.targetLapTime)) : "")
                    value: root.hasAdmin() ? root.fmtLap3(admin.bestLapTime) : "—:—.———"
                    digitColor: Theme.bone

                    Rectangle {
                        visible: root.onTarget
                        anchors.left: bestRow.digitItem.right
                        anchors.leftMargin: 9
                        anchors.verticalCenter: bestRow.digitItem.verticalCenter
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
            StatRow {
                id: posRow
                width: parent.width
                label: "pozycja w klasie"
                value: (root.hasAdmin() && admin.positionInClass > 0) ? ("P" + admin.positionInClass) : "—"

                Rectangle {
                    anchors.left: posRow.digitItem.right
                    anchors.leftMargin: 12
                    anchors.right: parent.right
                    anchors.verticalCenter: posRow.digitItem.verticalCenter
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
            StatRow {
                id: gapRow
                width: parent.width
                label: root.hasAdmin() ? root.gapLabel(admin.positionInClass) : "strata do lidera"
                value: root.hasAdmin() ? root.gapValue(admin.gapAhead) : "—"
            }

            Rectangle { width: parent.width; height: content.hrH; color: Theme.rule }

            // ---- stint ----
            StatRow {
                id: stintRow
                width: parent.width
                label: "stint"
                value: (root.hasAdmin() && admin.stintStarted) ? root.fmtRace(admin.stintElapsedWall) : "0:00:00"
            }

            Rectangle { width: parent.width; height: content.hrH; color: Theme.rule }

            // ---- paliwo ---- (label + Band, not a digit — Band has no
            // font-metric ambiguity, so its own `dense` implicitHeight is
            // exact and this row is a plain Column).
            Column {
                id: fuelRow
                width: parent.width
                spacing: 3
                Text {
                    width: parent.width
                    text: root.fuelLabel
                    font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slateHi
                    elide: Text.ElideRight
                }
                Band {
                    visible: root.fuelKnown
                    width: parent.width
                    dense: true
                    value: root.hasAdmin() ? admin.fuelLapsLeft : NaN
                    thr: root.fuelThr
                }
            }
        }
    }
}
