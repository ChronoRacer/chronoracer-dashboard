import QtQuick 6.8
import console 1.0
import "../menuGlue.js" as MenuGlue

// Module 3 — Dwa kanały (configKind pair). Two independent sensor channels,
// styleCount 2. Style 1 ("8 two_slot"): two rows separated by a hairline —
// each row = 84px state-coloured digit left, name/margin-to-threshold/rate
// column right, full-width Band (with drift from stats(key,360)) underneath.
// Style 2 ("3b two_slot columns"): two columns split by a 1px rule — each
// column = name, 64px digit, and a full-column-width SegLadder (gate lines
// + threshold captions baked into the bar's own right edge, via
// SegLadder's `captionsInside`/`showEnds` — task-6-brief fix round 1).
// `DwaRow`/`DwaCol` below are inline components (task-6-brief fix round 1
// item 3 — same pattern as Wyscig.qml's `StatRow`): one channel's markup
// written once, instantiated twice (A/B), each instance owning its own
// per-channel computed state. See task-6-brief.md. Contract block below is
// intentionally duplicated (not inherited) per every console module in
// this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 2
    property string _keyA: "obd_coolant_temp"
    property string _keyB: "obd_long_fuel_trim"
    readonly property bool menuActive: dashboard.gaugeMenuActive.length > sectionIndex ? dashboard.gaugeMenuActive[sectionIndex] : false
    function applySlotConfig() {
        var cfgs = dashboard.slotConfigs
        if (!cfgs || cfgs.length <= sectionIndex) return
        var c = cfgs[sectionIndex].config || {}
        if (c.sensorKeyA) _keyA = c.sensorKeyA
        if (c.sensorKeyB) _keyB = c.sensorKeyB
        if (c.style) style = Math.max(1, Math.min(styleCount, c.style))
    }
    Component.onCompleted: applySlotConfig()
    // SlotHost sets `sectionIndex` in the loaded item's onLoaded — AFTER
    // this module's own Component.onCompleted already ran applySlotConfig()
    // against slotConfigs[0] (sectionIndex's own literal default), which is
    // the *wrong* slot's config whenever this module isn't in slot 0
    // (task-8-report.md, "Fix round 1" — SlotHost/menu cursor investigation).
    // Re-apply once sectionIndex is corrected to the real value.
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
        { name: "rzędy", value: "dwa rzędy, cyfra i pasmo na całą szerokość" },
        { name: "kolumny", value: "dwie kolumny, cyfra i pionowa drabina" }
    ]
    function _positionRows() {
        return [
            { key: root._keyA, name: "czujnik A", value: SensorFeed.label(root._keyA) },
            { key: root._keyB, name: "czujnik B", value: SensorFeed.label(root._keyB) }
        ]
    }
    function _assign(cell, key) { if (cell === 0) root._keyA = key; else root._keyB = key }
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
            label: MenuGlue.moduleLabel(dashboard, root.sectionIndex, "dwa"),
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

    // One channel's style-1 row: 84px digit + unit (left), name/do-progu/
    // tempo stat column (right, bottom-aligned with the digit), full-width
    // Band underneath. `height` is the Column's own natural stack height
    // (digit-or-statcol max height + spacing + Band's implicitHeight) — not
    // a guessed/half-split constant — so instances can be anchored top/
    // bottom directly and any leftover slot space becomes the inter-row
    // gap (task-6-brief fix round 1 item 2). (Inline component must be
    // declared as a child of the root object, not a file-level sibling —
    // see Wyscig.qml's StatRow for the same note.)
    component DwaRow: Item {
        id: dwaRow
        property string key: ""

        readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(dwaRow.key))
        readonly property bool stale: dwaRow.rawValue === undefined
        readonly property real numValue: dwaRow.stale ? NaN : dwaRow.rawValue
        readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(dwaRow.key))
        readonly property string st: dwaRow.stale ? "calm" : SensorFeed.state(dwaRow.key)
        readonly property string unit: SensorFeed.unit(dwaRow.key)
        readonly property real span: (dwaRow.thr && dwaRow.thr.min !== undefined && dwaRow.thr.min !== null
                                       && dwaRow.thr.max !== undefined && dwaRow.thr.max !== null)
                                      ? (dwaRow.thr.max - dwaRow.thr.min) : 0
        readonly property real warningThr: (dwaRow.thr && dwaRow.thr.warning !== undefined && dwaRow.thr.warning !== null) ? dwaRow.thr.warning : NaN
        readonly property real deltaToWarn: (!dwaRow.stale && !isNaN(dwaRow.warningThr)) ? Math.abs(dwaRow.warningThr - dwaRow.numValue) : NaN
        readonly property var chStats: (SensorFeed.tick, SensorFeed.stats(dwaRow.key, 360))
        readonly property real slope6: (dwaRow.chStats && dwaRow.chStats.slope_per_min !== undefined) ? dwaRow.chStats.slope_per_min : 0
        readonly property string rateArrow: (dwaRow.span > 0 && Math.abs(dwaRow.slope6) >= 0.02 * dwaRow.span)
                                             ? (dwaRow.slope6 > 0 ? "▲" : "▼") : "—"
        readonly property var driftVal: (dwaRow.chStats && dwaRow.chStats.first !== undefined)
            ? ({ from: dwaRow.chStats.first, to: dwaRow.chStats.last }) : null

        height: rowBody.height

        Column {
            id: rowBody
            width: dwaRow.width
            spacing: 9

            Item {
                id: hrow
                width: rowBody.width
                height: Math.max(digitWrap.height, statCol.height)

                Item {
                    id: digitWrap
                    anchors.left: parent.left
                    anchors.bottom: parent.bottom
                    width: rowDigit.implicitWidth + 6 + rowUnit.implicitWidth
                    height: rowDigit.implicitHeight
                    Text {
                        id: rowDigit
                        anchors.left: parent.left
                        anchors.bottom: parent.bottom
                        text: dwaRow.stale ? "—" : SensorFeed.fmt(dwaRow.rawValue, dwaRow.unit)
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 84
                        color: dwaRow.stale ? Theme.slate : Theme.stateColor(dwaRow.st)
                    }
                    Text {
                        id: rowUnit
                        anchors.left: rowDigit.right
                        anchors.leftMargin: 6
                        anchors.baseline: rowDigit.baseline
                        text: dwaRow.stale ? "" : dwaRow.unit
                        font.family: Theme.fontText
                        font.pixelSize: 84 * 0.3
                        color: Theme.slate
                    }
                }

                Item {
                    id: statCol
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    readonly property int statSpacing: 6
                    width: Math.max(nameText.implicitWidth, toRow.implicitWidth, tempoRow.implicitWidth)
                    height: nameText.implicitHeight + statSpacing + toRow.implicitHeight + statSpacing + tempoRow.implicitHeight

                    Text {
                        id: nameText
                        anchors.top: parent.top
                        anchors.right: parent.right
                        text: SensorFeed.label(dwaRow.key)
                        font.family: Theme.fontTextMedium
                        font.pixelSize: 21
                        color: Theme.bone
                    }
                    Row {
                        id: toRow
                        anchors.top: nameText.bottom
                        anchors.topMargin: statCol.statSpacing
                        anchors.right: parent.right
                        spacing: 6
                        Text { text: "do progu"; font.family: Theme.fontText; font.pixelSize: 13; color: Theme.slate }
                        Text {
                            text: isNaN(dwaRow.deltaToWarn) ? "—" : (Math.round(dwaRow.deltaToWarn) + " " + dwaRow.unit)
                            font.family: Theme.fontText; font.pixelSize: 17; color: Theme.slateHi
                        }
                    }
                    Row {
                        id: tempoRow
                        anchors.top: toRow.bottom
                        anchors.topMargin: statCol.statSpacing
                        anchors.right: parent.right
                        spacing: 6
                        Text { text: "tempo"; font.family: Theme.fontText; font.pixelSize: 13; color: Theme.slate }
                        Text {
                            text: dwaRow.rateArrow + " " + Math.abs(dwaRow.slope6).toFixed(1) + " / min"
                            font.family: Theme.fontText; font.pixelSize: 17
                            color: dwaRow.st === "calm" ? Theme.slateHi : Theme.stateColor(dwaRow.st)
                        }
                    }
                }
            }

            Band {
                id: band
                width: rowBody.width
                value: dwaRow.numValue
                thr: dwaRow.thr
                drift: dwaRow.driftVal
            }
        }
    }

    // One channel's style-2 column: name, 64px digit + unit, full-column-
    // width SegLadder with its threshold captions baked into the bar's own
    // right edge (`captionsInside: true`) and no min/max captions
    // (`showEnds: false`) — SegLadder.qml's Task 5 defaults are otherwise
    // preserved unchanged (task-6-brief fix round 1 item 1).
    component DwaCol: Item {
        id: dwaCol
        property string key: ""

        readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(dwaCol.key))
        readonly property bool stale: dwaCol.rawValue === undefined
        readonly property real numValue: dwaCol.stale ? NaN : dwaCol.rawValue
        readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(dwaCol.key))
        readonly property string st: dwaCol.stale ? "calm" : SensorFeed.state(dwaCol.key)
        readonly property string unit: SensorFeed.unit(dwaCol.key)

        Text {
            id: colName
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            text: SensorFeed.label(dwaCol.key)
            font.family: Theme.fontTextMedium
            font.pixelSize: 19
            color: Theme.bone
            elide: Text.ElideRight
        }

        Item {
            id: colDigitWrap
            anchors.top: colName.bottom
            anchors.topMargin: 6
            anchors.left: parent.left
            width: colDigit.implicitWidth + 4 + colUnit.implicitWidth
            height: colDigit.implicitHeight

            Text {
                id: colDigit
                anchors.left: parent.left
                anchors.bottom: parent.bottom
                text: dwaCol.stale ? "—" : SensorFeed.fmt(dwaCol.rawValue, dwaCol.unit)
                font.family: Theme.fontDigitsBold
                font.pixelSize: 64
                color: dwaCol.stale ? Theme.slate : Theme.stateColor(dwaCol.st)
            }
            Text {
                id: colUnit
                anchors.left: colDigit.right
                anchors.leftMargin: 4
                anchors.baseline: colDigit.baseline
                text: dwaCol.stale ? "" : dwaCol.unit
                font.family: Theme.fontText
                font.pixelSize: 64 * 0.3
                color: Theme.slate
            }
        }

        SegLadder {
            anchors.top: colDigitWrap.bottom
            anchors.topMargin: 10
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            captionsInside: true
            showEnds: false
            value: dwaCol.numValue
            thr: dwaCol.thr
        }
    }

    // Mockup `.slot` padding (docs/design/console-mockup.html:199-201) — see
    // Nadzor.qml/Jeden.qml for the same padded-content pattern. Dwa's two
    // mockup fragments ("8 two_slot", "3b two_slot columns") have no
    // module-level NameBar row of their own — each channel names itself
    // inline (hstats' "hn" / lcol's "cn") — so this module doesn't use
    // NameBar at all.
    Item {
        id: content
        anchors.fill: parent
        anchors.leftMargin: Theme.slotPadH
        anchors.rightMargin: Theme.slotPadH
        anchors.topMargin: Theme.slotPadV
        anchors.bottomMargin: Theme.slotPadV

        // ---------------- Style 1: two rows, content-derived heights ----------------
        Item {
            id: styleOne
            visible: root.style === 1
            anchors.fill: parent

            DwaRow {
                id: rowA
                key: root._keyA
                anchors.top: parent.top
                anchors.left: parent.left
                anchors.right: parent.right
            }

            // Centred in whatever space is left between the two rows' own
            // content-derived heights — never a fixed margin, so rowB's
            // Band always ends exactly at styleOne's (= content's, already
            // inset by Theme.slotPadV) bottom edge, never eating into the
            // slot padding (task-6-brief fix round 1 item 2).
            Rectangle {
                id: divider
                anchors.left: parent.left
                anchors.right: parent.right
                height: 1
                y: rowA.height + (styleOne.height - rowA.height - rowB.height) / 2 - 0.5
                color: Theme.rule
            }

            DwaRow {
                id: rowB
                key: root._keyB
                anchors.left: parent.left
                anchors.right: parent.right
                anchors.bottom: parent.bottom
            }
        }

        // ---------------- Style 2: two columns, full-width SegLadder ----------------
        Item {
            id: styleTwo
            visible: root.style === 2
            anchors.fill: parent

            readonly property real colGap: 14
            readonly property real colWidth: (styleTwo.width - 1 - colGap * 2) / 2

            DwaCol {
                id: colA
                key: root._keyA
                x: 0
                width: styleTwo.colWidth
                anchors.top: parent.top
                anchors.bottom: parent.bottom
            }

            Rectangle {
                id: vrule
                x: styleTwo.colWidth + styleTwo.colGap
                width: 1
                anchors.top: parent.top
                anchors.bottom: parent.bottom
                color: Theme.rule
            }

            DwaCol {
                id: colB
                key: root._keyB
                x: styleTwo.colWidth + styleTwo.colGap * 2 + 1
                width: styleTwo.colWidth
                anchors.top: parent.top
                anchors.bottom: parent.bottom
            }
        }
    } // content
}
