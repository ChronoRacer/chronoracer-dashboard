import QtQuick 6.8
import console 1.0
import "../menuGlue.js" as MenuGlue

// Module 2 — Jeden kanał (configKind single). Three styles: segmented arc
// (mockup "7C digital"), segmented vertical ladder ("7D ladder"), full-width
// typographic digit with a glow substitute and a single scale rail
// ("7E typo"). See task-5-brief.md. Contract block below is intentionally
// duplicated (not inherited) per every console module in this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 3
    property string selectedSensorKey: "obd_coolant_temp"
    readonly property bool menuActive: dashboard.gaugeMenuActive.length > sectionIndex ? dashboard.gaugeMenuActive[sectionIndex] : false
    function applySlotConfig() {
        var cfgs = dashboard.slotConfigs
        if (!cfgs || cfgs.length <= sectionIndex) return
        var c = cfgs[sectionIndex].config || {}
        if (c.sensorKey) selectedSensorKey = c.sensorKey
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
        { name: "łuk", value: "segmentowy łuk wokół cyfry" },
        { name: "drabina", value: "pionowa drabina segmentów" },
        { name: "typografia", value: "cyfra na całą szerokość, jedna szyna skali" }
    ]
    function _positionRows() {
        return [{ key: root.selectedSensorKey, name: "kanał",
                  value: SensorFeed.label(root.selectedSensorKey) }]
    }
    function _assign(cell, key) { root.selectedSensorKey = key }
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
            label: MenuGlue.moduleLabel(dashboard, root.sectionIndex, "jeden"),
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

    readonly property string key: root.selectedSensorKey
    readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(root.key))
    readonly property bool stale: root.rawValue === undefined
    readonly property real numValue: root.stale ? NaN : root.rawValue
    readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(root.key))
    readonly property string st: root.stale ? "calm" : SensorFeed.state(root.key)
    readonly property string unit: SensorFeed.unit(root.key)

    // "Tempo zmiany" pill — same 6-min short window Nadzór uses (reacts to
    // the current trend, not a long projection window).
    readonly property var stats6: (SensorFeed.tick, SensorFeed.stats(root.key, 360))
    readonly property real slope6: (root.stats6 && root.stats6.slope_per_min !== undefined) ? root.stats6.slope_per_min : 0
    readonly property real span: (root.thr && root.thr.min !== undefined && root.thr.min !== null
                                   && root.thr.max !== undefined && root.thr.max !== null)
                                  ? (root.thr.max - root.thr.min) : 0
    readonly property string trendArrow: (root.span > 0 && Math.abs(root.slope6) >= 0.02 * root.span)
                                          ? (root.slope6 > 0 ? "▲" : "▼") : "—"
    readonly property string trendText: root.trendArrow + " " + Math.abs(root.slope6).toFixed(1) + " " + root.unit + " / min"

    // Mockup `.slot` padding (docs/design/console-mockup.html:199-201) — see
    // Nadzor.qml for the same padded-content pattern. The Interfaces'
    // "x 34–88" / "środek 255/400" / "viewBox 400×270" positions below are
    // all in this padded inner space (389px wide), expressed as fractions
    // of it rather than hardcoded slot-absolute pixels.
    Item {
        id: content
        anchors.fill: parent
        anchors.leftMargin: Theme.slotPadH
        anchors.rightMargin: Theme.slotPadH
        anchors.topMargin: Theme.slotPadV
        anchors.bottomMargin: Theme.slotPadV

        NameBar {
            id: nameBar
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            name: SensorFeed.label(root.key)
            rightText: root.unit
        }

        // ---------------- Style 1: segmented arc ----------------
        Item {
            id: styleOne
            visible: root.style === 1
            anchors.top: nameBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom

            // The arc's open "mouth" at the bottom (see SegArc.qml) is
            // where the hero digit and TrendChip sit — both are overlaid
            // on the full arc area, not stacked below it (mockup "7C
            // digital" keeps arc+digit+chip in one 400×270 box).
            SegArc {
                id: arc
                anchors.fill: parent
                value: root.numValue
                thr: root.thr
            }
            Text {
                anchors.centerIn: arc
                text: root.stale ? "—" : SensorFeed.fmt(root.rawValue, root.unit)
                font.family: Theme.fontDigitsBold
                font.pixelSize: 86
                color: root.stale ? Theme.slate : Theme.stateColor(root.st)
            }
            TrendChip {
                anchors.horizontalCenter: arc.horizontalCenter
                anchors.bottom: arc.bottom
                anchors.bottomMargin: arc.height * (51 / 270)
                state: root.st
                text: root.trendText
            }
        }

        // ---------------- Style 2: segmented ladder ----------------
        Item {
            id: styleTwo
            visible: root.style === 2
            anchors.top: nameBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom

            SegLadder {
                id: ladder
                x: styleTwo.width * (34 / 400)
                width: styleTwo.width * (54 / 400)
                anchors.top: parent.top
                anchors.topMargin: 14
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 14
                value: root.numValue
                thr: root.thr
            }
            Text {
                x: styleTwo.width * (255 / 400) - width / 2
                anchors.verticalCenter: ladder.verticalCenter
                text: root.stale ? "—" : SensorFeed.fmt(root.rawValue, root.unit)
                font.family: Theme.fontDigitsBold
                font.pixelSize: 136
                color: root.stale ? Theme.slate : Theme.stateColor(root.st)
            }
            TrendChip {
                x: styleTwo.width * (255 / 400) - width / 2
                anchors.bottom: parent.bottom
                anchors.bottomMargin: styleTwo.height * (61 / 270)
                state: root.st
                text: root.trendText
            }
        }

        // ---------------- Style 3: typographic ----------------
        Item {
            id: styleThree
            visible: root.style === 3
            anchors.top: nameBar.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom

            // "Poświata" (glow) substitute — no MultiEffect/ShaderEffect
            // allowed, so this is a second, dimmed, offset copy of the same
            // Text underneath rather than a blur.
            Text {
                id: glowDigit
                x: mainDigit.x + 2
                y: mainDigit.y + 2
                text: mainDigit.text
                font: mainDigit.font
                color: mainDigit.color
                opacity: 0.18
            }
            Text {
                id: mainDigit
                anchors.top: parent.top
                anchors.topMargin: 6
                anchors.horizontalCenter: parent.horizontalCenter
                text: root.stale ? "—" : SensorFeed.fmt(root.rawValue, root.unit)
                font.family: Theme.fontDigitsBold
                font.pixelSize: 158
                color: root.stale ? Theme.slate : Theme.stateColor(root.st)
            }

            // Anchored to the digit's own *baseline* (mainDigit.y +
            // baselineOffset), not to mainDigit.bottom/implicitHeight and
            // not to a fixed pixel constant — "Saira Condensed SemiBold"
            // at 158px carries far more ascent/descent padding in its Text
            // bounding box (implicitHeight ~249) than the mockup's SVG
            // glyph metrics assume, but its digits (no descenders) sit
            // exactly ON the baseline, so `baselineOffset` tracks the
            // visible ink bottom precisely regardless of that padding —
            // verified empirically: baselineOffset ≈179 lines up with the
            // pixel-measured ink bottom (≈185, incl. the 6px topMargin) to
            // within a few px (see task-5-report.md "Fix round 1"/"Fix
            // round 2"). This makes the rail follow the digit the way
            // styles 1/2 already follow their own arc/ladder height,
            // instead of a constant tied to one font build. gateRowSpace
            // (33px) is the gate-tick + threshold-caption row's own
            // measured footprint, reserved between the digit and the rail.
            readonly property real gateRowSpace: 33

            // Dim warn/alarm zone bands behind the rail (mockup "7E"'s own
            // dim bands drawn under its fill) — Band itself only draws one
            // value-coloured fill + gate ticks, no zone colouring, so these
            // two Rectangles reproduce the effect directly rather than
            // teaching Band a new concept only this one style needs.
            // Declared *before* `rail` so it paints underneath: rail's own
            // opaque fill (0..value) then naturally covers the
            // already-reached part of a zone, leaving only the
            // not-yet-reached part tinted — the same "strefy czekają
            // wygaszone" rule SegArc/SegLadder already apply, reproduced
            // here via z-order instead of per-segment opacity.
            Item {
                id: zoneBands
                anchors.top: rail.top
                anchors.left: rail.left
                anchors.right: rail.right
                height: rail.height
                readonly property bool lowDir: root.thr && root.thr.direction === "low"
                readonly property bool hasWarn: root.thr && root.thr.warning !== null && root.thr.warning !== undefined
                readonly property bool hasAlarm: root.thr && root.thr.alarm !== null && root.thr.alarm !== undefined
                // Fallback to the far/near end (1/0) when only one of the
                // two thresholds is set, so a single-threshold zone still
                // spans out to the dangerous end instead of collapsing.
                readonly property real warnFrac: hasWarn ? rail.pct(root.thr.warning) : (lowDir ? 1 : 0)
                readonly property real alarmFrac: hasAlarm ? rail.pct(root.thr.alarm) : (lowDir ? 0 : 1)
                Rectangle {
                    visible: zoneBands.hasWarn
                    x: (zoneBands.lowDir ? zoneBands.alarmFrac : zoneBands.warnFrac) * zoneBands.width
                    width: Math.abs(zoneBands.warnFrac - zoneBands.alarmFrac) * zoneBands.width
                    height: parent.height
                    color: Theme.amber
                    opacity: 0.28
                }
                Rectangle {
                    visible: zoneBands.hasAlarm
                    x: (zoneBands.lowDir ? 0 : zoneBands.alarmFrac) * zoneBands.width
                    width: (zoneBands.lowDir ? zoneBands.alarmFrac : (1 - zoneBands.alarmFrac)) * zoneBands.width
                    height: parent.height
                    color: Theme.redline
                    opacity: 0.28
                }
            }
            Band {
                id: rail
                anchors.top: parent.top
                anchors.topMargin: mainDigit.y + mainDigit.baselineOffset + styleThree.gateRowSpace
                anchors.left: parent.left
                anchors.right: parent.right
                dense: true
                value: root.numValue
                thr: root.thr
            }
            // Gate ticks above the rail, with the threshold caption above
            // them — Band's own gate marks sit through the rail; this adds
            // the caption the brief asks for (a channel without warning/
            // alarm shows neither: visible: has).
            Repeater {
                model: ["warning", "alarm"]
                delegate: Item {
                    id: gateDelegate
                    required property string modelData
                    readonly property bool has: root.thr && root.thr[modelData] !== null && root.thr[modelData] !== undefined
                    readonly property color gateColor: modelData === "alarm" ? Theme.redline : Theme.amber
                    readonly property real gx: has ? rail.x + rail.pct(root.thr[modelData]) * rail.width : 0
                    visible: has
                    Rectangle {
                        x: gateDelegate.gx - width / 2
                        y: rail.y - 8
                        width: 2; height: 20
                        color: gateDelegate.gateColor
                    }
                    Text {
                        x: gateDelegate.gx - width / 2
                        y: rail.y - 10 - height
                        text: gateDelegate.has ? Math.round(root.thr[gateDelegate.modelData]) : ""
                        font.family: Theme.fontDigitsBold; font.pixelSize: 15
                        color: gateDelegate.gateColor
                    }
                }
            }

            Text {
                visible: !!root.thr
                anchors.top: rail.bottom
                anchors.topMargin: 4
                anchors.left: rail.left
                text: root.thr ? Math.round(root.thr.min) : ""
                font.family: Theme.fontDigitsBold; font.pixelSize: 14
                color: Theme.slateHi
            }
            Text {
                visible: !!root.thr
                anchors.top: rail.bottom
                anchors.topMargin: 4
                anchors.right: rail.right
                text: root.thr ? Math.round(root.thr.max) : ""
                font.family: Theme.fontDigitsBold; font.pixelSize: 14
                color: Theme.slateHi
            }
            TrendChip {
                anchors.top: rail.bottom
                anchors.topMargin: 4
                anchors.horizontalCenter: parent.horizontalCenter
                state: root.st
                text: root.trendText
            }
        }
    } // content
}
