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

    // ── Module menu (configKind pair — two-level cell/pick, task-8 fix
    // round 1) ── Cell mode (default when the menu opens): Up/Down move the
    // channel cursor over A/B, title "czujnik A"/"czujnik B", list shows
    // each channel's current sensor+value; OK enters pick mode for the
    // highlighted channel, Cancel closes the whole menu
    // (dashboard.close_gauge_menu() — Python defers entirely to this
    // module's OK/Cancel while its menu is open; see main.py's
    // LEVEL_GAUGE_MENU branch). Pick mode: title "czujnik A/B — wybierz
    // kanał", Up/Down browse the full sensorList+obdGaugeProfiles()
    // candidate list (current sensor preselected), OK applies to that
    // channel and returns to cell mode, Cancel returns to cell mode
    // unchanged. See Cztery.qml for the identical (intentionally
    // duplicated) pattern — this is the same two-cell case, just A/B
    // instead of 0..3.
    property var menu: null
    property bool _menuPicking: false
    property int _menuCell: 0   // 0 = A, 1 = B
    function _cellKey(i) { return i === 0 ? root._keyA : root._keyB }
    function _cellEntries() {
        return [0, 1].map(function (i) {
            var k = root._cellKey(i)
            return { key: k, name: SensorFeed.label(k), unit: SensorFeed.unit(k) }
        })
    }
    function _pickEntries() {
        var src = dashboard.sensorList.concat(dashboard.obdGaugeProfiles())
        var entries = src.map(function (p) { return { key: p.key, name: p.displayName, unit: p.unit } })
        var live = [], dead = []
        for (var i = 0; i < entries.length; i++)
            (SensorFeed.value(entries[i].key) === undefined ? dead : live).push(entries[i])
        return live.concat(dead)
    }
    function _cellTitle(i) { return i === 0 ? "czujnik A" : "czujnik B" }
    function _reportMenu() {
        if (!root.menuActive) { MenuGlue.closeReport(dashboard, sectionIndex); return }
        MenuGlue.reportMenu(dashboard, SensorFeed, sectionIndex, root.menu, root.style,
                             { mode: root._menuPicking ? "pick" : "cells", cell: root._menuCell })
    }
    function _showCells() {
        if (!root.menu) return
        root._menuPicking = false
        root.menu.keys = root._cellEntries()
        root.menu.cursor = root._menuCell
        root.menu.title = root._cellTitle(root._menuCell)
        root.menu.style = root.style
        root.menu.styleCount = root.styleCount
        root.menu.mode = "cells"
        root._reportMenu()
    }
    function _showPick() {
        if (!root.menu) return
        root._menuPicking = true
        var entries = root._pickEntries()
        root.menu.keys = entries
        var curKey = root._cellKey(root._menuCell)
        var idx = 0
        for (var i = 0; i < entries.length; i++) if (entries[i].key === curKey) { idx = i; break }
        root.menu.cursor = idx
        root.menu.title = root._cellTitle(root._menuCell) + " — wybierz kanał"
        root.menu.mode = "pick"
        root._reportMenu()
    }
    function _syncMenu() { if (root.menuActive) { root._menuCell = 0; root._showCells() } else if (root.menu) MenuGlue.closeReport(dashboard, sectionIndex) }
    onMenuActiveChanged: root._syncMenu()
    onMenuChanged: root._syncMenu()
    onStyleChanged: if (root.menuActive && root.menu) { root.menu.style = root.style; root._reportMenu() }
    Connections {
        target: root.menu
        function onPicked(key) {
            // See Cztery.qml for the identical (intentionally duplicated)
            // pattern — report_ui must track the pick-mode browsing cursor
            // too (fix round 2), not just cell-mode moves.
            if (!root._menuPicking) {
                root._menuCell = root.menu.cursor
                root.menu.title = root._cellTitle(root._menuCell)
            }
            root._reportMenu()
        }
    }

    Connections {
        target: dashboard
        function onSlotConfigsChanged() { applySlotConfig() }
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== sectionIndex || !menuActive) return
            // Fix round 2: Left/Right (style) is ignored in pick mode.
            if (!root._menuPicking) {
                if (btn === "Left") style = style > 1 ? style - 1 : styleCount
                if (btn === "Right") style = style < styleCount ? style + 1 : 1
            }
            if (!root.menu) return
            if (btn === "Up") root.menu.moveCursor(-1)
            if (btn === "Down") root.menu.moveCursor(1)
            if (!root._menuPicking) {
                if (btn === "OK") root._showPick()
                if (btn === "Cancel") dashboard.close_gauge_menu()
            } else {
                if (btn === "OK") {
                    var picked = root.menu.keys[root.menu.cursor]
                    if (root._menuCell === 0) root._keyA = picked.key
                    else root._keyB = picked.key
                    root._showCells()
                }
                if (btn === "Cancel") root._showCells()
            }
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
