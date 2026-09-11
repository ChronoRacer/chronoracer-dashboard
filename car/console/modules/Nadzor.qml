import QtQuick 6.8
import console 1.0
import "../menuGlue.js" as MenuGlue

// Module 1 — Nadzór (configKind single). Style 1: hero digit + projection
// stat column + compact 20-min trace with dotted projection to threshold.
// Style 2: full-slot trace (former LiveChart), window 5/20/60 min. See
// task-4-brief.md. Contract block below is intentionally duplicated (not
// inherited) per every console module in this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 2
    property string selectedSensorKey: "obd_coolant_temp"
    property int windowSecs: 1200
    readonly property bool menuActive: dashboard.gaugeMenuActive.length > sectionIndex ? dashboard.gaugeMenuActive[sectionIndex] : false
    function applySlotConfig() {
        var cfgs = dashboard.slotConfigs
        if (!cfgs || cfgs.length <= sectionIndex) return
        var c = cfgs[sectionIndex].config || {}
        if (c.sensorKey) selectedSensorKey = c.sensorKey
        if (c.style) style = Math.max(1, Math.min(styleCount, c.style))
        if (c.window) windowSecs = c.window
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
        { name: "przegląd", value: "duża cyfra, prognoza i ślad 20 min" },
        { name: "wykres", value: "ślad kanału na cały slot, okno 5/20/60 min" }
    ]
    // Style 2 adds one position that is not a channel at all: the trace
    // window. It carries its own `value` (no SensorFeed key), and OK on it
    // cycles 5/20/60 min in place instead of opening level 3 — the one
    // exception in the whole menu, and the reason menu_action() takes a
    // `cursor_cycles` argument at all.
    readonly property string _windowKey: "__nadzor_window__"
    function _windowRowText() {
        var wm = Math.round(root.windowSecs / 60)
        var opt = function (m) { return wm === m ? ("[" + m + "]") : String(m) }
        return opt(5) + " · " + opt(20) + " · " + opt(60) + " min"
    }
    function _positionRows() {
        var rows = [{ key: root.selectedSensorKey, name: "kanał",
                      value: SensorFeed.label(root.selectedSensorKey) }]
        if (root.style === 2)
            rows.push({ key: root._windowKey, name: "okno", value: root._windowRowText() })
        return rows
    }
    function _assign(cell, key) { root.selectedSensorKey = key }
    function _candidateRows() { return MenuGlue.candidates(dashboard, SensorFeed) }
    function _firstLevel() { return root.styleCount > 1 ? 1 : 2 }
    function _cursorCycles() {
        var rows = root._positionRows()
        return root.menuLevel === 2 && root.menuCell < rows.length
               && rows[root.menuCell].key === root._windowKey
    }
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
            label: MenuGlue.moduleLabel(dashboard, root.sectionIndex, "nadzor"),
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
            else if (act === "cycle_value") {
                root.windowSecs = root.windowSecs === 300 ? 1200 : (root.windowSecs === 1200 ? 3600 : 300)
                // Re-render level 2 in place: the row's own 5/20/60 text
                // changes, and the cursor must stay on it so a second OK
                // cycles again (task-8 fix round 3 — the old code re-derived
                // the cursor from selectedSensorKey and bounced off the row).
                // _defaultCursor(2) returns menuCell, which is exactly where
                // the cursor already is, so it survives by construction.
                root._renderLevel()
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
    readonly property real span: (root.thr && root.thr.min !== undefined && root.thr.min !== null
                                   && root.thr.max !== undefined && root.thr.max !== null)
                                  ? (root.thr.max - root.thr.min) : 0
    readonly property real warningThr: (root.thr && root.thr.warning !== undefined && root.thr.warning !== null) ? root.thr.warning : NaN

    // "tempo zmiany" is read off a short (6 min) window so it reacts to the
    // current trend, not the whole 20-min projection window — see the
    // mockup's "0 single_gauge" caption ("z dryfu z ostatnich 6 min").
    readonly property var stats6: (SensorFeed.tick, SensorFeed.stats(root.key, 360))
    readonly property real slope6: (root.stats6 && root.stats6.slope_per_min !== undefined) ? root.stats6.slope_per_min : 0
    readonly property string rateArrow: (root.span > 0 && Math.abs(root.slope6) >= 0.02 * root.span)
                                         ? (root.slope6 > 0 ? "▲" : "▼") : "—"
    readonly property string rateWord: root.slope6 > 0 ? "rośnie" : (root.slope6 < 0 ? "spada" : "stabilnie")

    // ETA to the warning threshold, via the dedicated slot (backend.
    // projection.eta_for_channel, added this task) — -1 means "no ETA".
    readonly property real etaRaw: (SensorFeed.tick, (typeof dashboard !== "undefined" && dashboard
                                     && typeof dashboard.etaMinutes === "function") ? dashboard.etaMinutes(root.key) : -1)
    readonly property bool hasEta: root.etaRaw >= 0
    readonly property real deltaToWarn: (!root.stale && !isNaN(root.warningThr)) ? Math.abs(root.warningThr - root.numValue) : NaN

    // Colour = state (controller ruling, fix round 1): every state-coloured
    // element uses the plain, instantaneous SensorFeed.state()-derived
    // `st` — no anticipatory/projection-based override. The trace line
    // still specifically dims to Theme.fillCalm (not full Theme.bone) when
    // calm — same "should not catch the eye" muting Band uses for its calm
    // fill — while the hero digit/stat text stay at full
    // Theme.stateColor("calm")==bone (see mockup fragment "0b ... calm").
    readonly property color traceColor: (root.stale || root.st === "calm") ? Theme.fillCalm : Theme.stateColor(root.st)

    readonly property int windowMin: Math.round(root.windowSecs / 60)
    readonly property var otherWindowMins: [5, 20, 60].filter(function (m) { return m !== root.windowMin })
    // Guard on `.min`/`.max` themselves, not just object truthiness — a key
    // with no stats history yet (e.g. right after Component.onCompleted's
    // applySlotConfig() switches `selectedSensorKey` away from its literal
    // QML default, whose *own* first binding pass ran a tick earlier still
    // pointed at the default key) gets back `{}` from channelStats(), which
    // is truthy but has no `.min`/`.max` — assigning that `undefined` to
    // this `real` property is a hard QML warning (fails --strict), not a
    // silent no-op (task-8-report.md, menu_nadzor.json).
    readonly property var _statsNow: (SensorFeed.tick, SensorFeed.stats(root.key, root.windowSecs))
    readonly property real dataMin: (root._statsNow && root._statsNow.min !== undefined) ? root._statsNow.min : root.numValue
    readonly property real dataMax: (root._statsNow && root._statsNow.max !== undefined) ? root._statsNow.max : root.numValue
    readonly property real traceYMin: root.span > 0 ? root.thr.min : (isNaN(root.dataMin) ? 0 : root.dataMin)
    readonly property real traceYMax: root.span > 0 ? root.thr.max : (isNaN(root.dataMax) ? 100 : root.dataMax)
    readonly property var traceSeries: (SensorFeed.tick, (typeof dashboard !== "undefined" && dashboard
                                         && typeof dashboard.getChartDataWindowed === "function")
                                         ? dashboard.getChartDataWindowed(root.key, root.windowSecs, 60) : [])

    // Nadzór is not a full-bleed tile grid (that's only Cztery/Szesc style
    // 1) — the mockup's `.slot` has 16/18px padding (docs/design/console-
    // mockup.html:199-201), so every child anchors to this padded
    // container, not `parent` (=root, unpadded).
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
        rightText: root.unit + " · " + root.rateWord
    }

    // ---------------- Style 1: hero digit + stat column + compact trace ----------------
    Item {
        id: styleOne
        visible: root.style === 1
        anchors.top: nameBar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        Item {
            id: hero
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right
            height: 140

            Text {
                id: heroDigit
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: root.stale ? "—" : SensorFeed.fmt(root.rawValue, root.unit)
                font.family: Theme.fontDigitsBold
                font.pixelSize: 118
                color: root.stale ? Theme.slate : Theme.stateColor(root.st)
            }
            Text {
                id: heroUnit
                anchors.left: heroDigit.right
                anchors.leftMargin: 4
                anchors.baseline: heroDigit.baseline
                text: root.stale ? "" : root.unit
                font.family: Theme.fontText
                font.pixelSize: 118 * 0.26
                color: Theme.slate
            }

            Column {
                id: statsCol
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                spacing: 14

                Column {
                    spacing: 2
                    Text { text: "tempo zmiany"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                    // A plain Item (not a Row) — anchors.left/right/
                    // horizontalCenter are unsupported on children of a
                    // Row/Column positioner (see Szesc.qml's valueWrap for
                    // the same digit+unit baseline pairing).
                    Item {
                        width: rateValueText.implicitWidth + rateUnitText.anchors.leftMargin + rateUnitText.implicitWidth
                        height: rateValueText.implicitHeight
                        Text {
                            id: rateValueText
                            anchors.left: parent.left
                            text: root.rateArrow + " " + Math.abs(root.slope6).toFixed(1)
                            font.family: Theme.fontDigitsBold
                            font.pixelSize: 28
                            color: root.stale ? Theme.slate : Theme.stateColor(root.st)
                        }
                        Text {
                            id: rateUnitText
                            anchors.left: rateValueText.right
                            anchors.leftMargin: 5
                            anchors.baseline: rateValueText.baseline
                            text: root.unit + " / min"
                            font.family: Theme.fontText
                            font.pixelSize: 28 * 0.32
                            color: Theme.slate
                        }
                    }
                }
                Column {
                    spacing: 2
                    Text { text: "do progu"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                    Text {
                        text: isNaN(root.deltaToWarn) ? "—"
                              : (Math.round(root.deltaToWarn) + root.unit + " · "
                                 + (root.hasEta ? "≈" + Math.round(root.etaRaw) + " min" : "stabilnie"))
                        font.family: Theme.fontDigitsBold
                        font.pixelSize: 22
                        color: root.stale ? Theme.slate : Theme.stateColor(root.st)
                    }
                }
            }
        }

        Trace {
            id: trace1
            anchors.top: hero.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: axisRow.top
            series: root.traceSeries
            windowSecs: root.windowSecs
            futureSecs: 480
            yMin: root.traceYMin
            yMax: root.traceYMax
            // Nadzór only ever tracks the warning threshold (R20: "linia
            // progu ostrzegawczego przerywana" — singular); Trace itself
            // supports an optional alarm line too, just unused here.
            warning: root.warningThr
            projectionMinutes: root.hasEta ? root.etaRaw : NaN
            lineColor: root.traceColor
            showFloor: false
        }

        Item {
            id: axisRow
            height: 20
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: root.windowMin + " min temu"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
            Text {
                id: nowLabel
                x: Math.max(0, Math.min(axisRow.width - width, axisRow.width * (root.windowSecs / (root.windowSecs + 480)) - width / 2))
                anchors.verticalCenter: parent.verticalCenter
                text: "teraz"
                font.family: Theme.fontTextMedium
                font.pixelSize: 12
                color: Theme.slateHi
            }
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: "+" + Math.round(480 / 60) + " min"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
        }
    }

    // ---------------- Style 2: full-slot trace, selectable window ----------------
    Item {
        id: styleTwo
        visible: root.style === 2
        anchors.top: nameBar.bottom
        anchors.left: parent.left
        anchors.right: parent.right
        anchors.bottom: parent.bottom

        Item {
            id: chartHeader
            height: 30
            anchors.top: parent.top
            anchors.left: parent.left
            anchors.right: parent.right

            Row {
                id: windowRow
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                spacing: 4
                Text { text: "okno"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                Text { text: root.windowMin + " min"; font.family: Theme.fontTextMedium; font.pixelSize: 14; color: Theme.bone }
                Repeater {
                    model: root.otherWindowMins
                    delegate: Row {
                        id: otherWinDelegate
                        required property int modelData
                        spacing: 4
                        Text { text: "·"; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                        Text { text: otherWinDelegate.modelData; font.family: Theme.fontText; font.pixelSize: 14; color: Theme.slate }
                    }
                }
            }

            Item {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                width: chartValueDigit.implicitWidth + 4 + chartValueUnit.implicitWidth
                height: chartValueDigit.implicitHeight
                Text {
                    id: chartValueDigit
                    text: root.stale ? "—" : SensorFeed.fmt(root.rawValue, root.unit)
                    font.family: Theme.fontDigitsBold
                    font.pixelSize: 40
                    color: root.stale ? Theme.slate : Theme.stateColor(root.st)
                }
                Text {
                    id: chartValueUnit
                    anchors.left: chartValueDigit.right
                    anchors.leftMargin: 4
                    anchors.baseline: chartValueDigit.baseline
                    text: root.stale ? "" : root.unit
                    font.family: Theme.fontText
                    font.pixelSize: 40 * 0.32
                    color: Theme.slate
                }
            }
        }

        Trace {
            id: trace2
            anchors.top: chartHeader.bottom
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: footer2.top
            series: root.traceSeries
            windowSecs: root.windowSecs
            futureSecs: 0
            yMin: root.traceYMin
            yMax: root.traceYMax
            warning: root.warningThr
            projectionMinutes: NaN
            lineColor: root.traceColor
            showFloor: true
        }

        Item {
            id: footer2
            height: 18
            anchors.left: parent.left
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            Text {
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                text: root.windowMin + " min temu"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.verticalCenter: parent.verticalCenter
                text: "przerywana = próg"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
            Text {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                text: "teraz"
                font.family: Theme.fontText
                font.pixelSize: 12
                color: Theme.slate
            }
        }
    }
    } // content
}
