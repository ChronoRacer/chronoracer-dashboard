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

    // ── Module menu (configKind single — Task 8, "okno" row: fix round 1) ──
    // Set by SlotHost.onLoaded to *this* slot's ModuleMenu instance; driven
    // entirely by plain property assignment + moveCursor()/picked (see
    // ModuleMenu.qml). Style 2 gets one extra synthetic row at the end of
    // the candidate list, "okno" — not a real sensor key, so `onPicked`
    // guards it out of `selectedSensorKey`; OK on it (handled in
    // onButtonPressed below) cycles windowSecs 300→1200→3600 instead
    // (product ruling, fix round 1 — supersedes the plan's earlier "Up/Down
    // toggles the okno row" idea: Up/Down here is *only* ever cursor
    // movement, exactly like any other row).
    readonly property string _windowKey: "__nadzor_window__"
    property var menu: null
    function _moduleLabel() {
        var mid = (dashboard.sectionModuleIds && dashboard.sectionModuleIds.length > sectionIndex) ? dashboard.sectionModuleIds[sectionIndex] : 0
        var reg = dashboard.moduleRegistry
        for (var i = 0; i < reg.length; i++) if (reg[i].id === mid) return reg[i].label
        return "nadzor"
    }
    function _windowRowText() {
        var wm = Math.round(root.windowSecs / 60)
        var opt = function (m) { return wm === m ? ("[" + m + "]") : String(m) }
        return opt(5) + " · " + opt(20) + " · " + opt(60) + " min"
    }
    function _menuEntries() {
        var src = dashboard.sensorList.concat(dashboard.obdGaugeProfiles())
        var entries = src.map(function (p) { return { key: p.key, name: p.displayName, unit: p.unit } })
        var live = [], dead = []
        for (var i = 0; i < entries.length; i++)
            (SensorFeed.value(entries[i].key) === undefined ? dead : live).push(entries[i])
        var out = live.concat(dead)
        if (root.style === 2) out.push({ key: root._windowKey, name: "okno", value: root._windowRowText() })
        return out
    }
    function _reportMenu() {
        if (!root.menuActive) { MenuGlue.closeReport(dashboard, sectionIndex); return }
        MenuGlue.reportMenu(dashboard, SensorFeed, sectionIndex, root.menu, root.style)
    }
    function _openMenu() {
        // Fresh open: seed the cursor from `selectedSensorKey` (the live
        // channel), same as every other module's contract. Only ever
        // called from `_syncMenu()` — anything that touches an *already
        // open* menu (windowSecs cycling, a style change) must go through
        // `_refreshMenu()` instead, or it clobbers wherever the cursor
        // actually is (fix round 3, see there).
        if (!root.menu) return
        var entries = root._menuEntries()
        root.menu.keys = entries
        var idx = 0
        for (var i = 0; i < entries.length; i++) if (entries[i].key === root.selectedSensorKey) { idx = i; break }
        root.menu.cursor = idx
        root.menu.title = "kanał dla modułu " + root._moduleLabel()
        root.menu.style = root.style
        root.menu.styleCount = root.styleCount
        root.menu.mode = "channel"
        root._reportMenu()
    }
    // Rebuilds `menu.keys` (value text — e.g. the "okno" row's 5/20/60
    // display after windowSecs changes — and, on a style change, whether
    // the row exists at all) while keeping the cursor on whatever *key* it
    // was already on, found by key identity rather than re-deriving the
    // index from `selectedSensorKey` the way `_openMenu()` does. Fix round
    // 3: `_openMenu()` always jumps the cursor back to the real channel
    // (selectedSensorKey never equals the synthetic "okno" key), so OK
    // cycling windowSecs on the okno row used to bounce the cursor off it
    // after one press — a second OK then landed on a different row (or
    // main.py just closed the menu, since Nadzor's onButtonPressed no
    // longer saw cursor-on-okno-row and skipped keep_gauge_menu_open()).
    // If the previously-current key isn't in the rebuilt list at all (e.g.
    // a style change just removed the okno row while it was selected),
    // falls back to row 0 — there's no better answer.
    function _refreshMenu() {
        if (!root.menu) return
        var curKey = (root.menu.keys.length && root.menu.cursor < root.menu.keys.length)
                     ? root.menu.keys[root.menu.cursor].key : root.selectedSensorKey
        var entries = root._menuEntries()
        root.menu.keys = entries
        var idx = 0
        for (var i = 0; i < entries.length; i++) if (entries[i].key === curKey) { idx = i; break }
        root.menu.cursor = idx
        root.menu.title = "kanał dla modułu " + root._moduleLabel()
        root.menu.style = root.style
        root.menu.styleCount = root.styleCount
        root.menu.mode = "channel"
        root._reportMenu()
    }
    function _syncMenu() { if (root.menuActive) root._openMenu(); else if (root.menu) MenuGlue.closeReport(dashboard, sectionIndex) }
    onMenuActiveChanged: root._syncMenu()
    onMenuChanged: root._syncMenu()
    // Refresh (not just re-report) on a style change while the menu is open
    // — the "okno" row itself only exists in style 2, so the candidate list
    // must be rebuilt, not just its report_ui mirror — but keep the cursor
    // in place (fix round 3: was `_openMenu()`, which reset it).
    onStyleChanged: if (root.menuActive && root.menu) root._refreshMenu()
    Connections {
        target: root.menu
        function onPicked(key) {
            if (key !== root._windowKey) root.selectedSensorKey = key
            root._reportMenu()
        }
    }

    Connections {
        target: dashboard
        function onSlotConfigsChanged() { applySlotConfig() }
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== sectionIndex || !menuActive) return
            if (btn === "Left") style = style > 1 ? style - 1 : styleCount
            if (btn === "Right") style = style < styleCount ? style + 1 : 1
            if (!root.menu) return
            if (btn === "Up") root.menu.moveCursor(-1)
            if (btn === "Down") root.menu.moveCursor(1)
            if (btn === "OK" && root.menu.keys.length && root.menu.keys[root.menu.cursor].key === root._windowKey) {
                root.windowSecs = root.windowSecs === 300 ? 1200 : (root.windowSecs === 1200 ? 3600 : 300)
                // _refreshMenu(), not _openMenu() (fix round 3) — keeps the
                // cursor on the okno row so a second OK still lands here.
                root._refreshMenu()
                // Fix round 2: OK on the "okno" row must not also close
                // LEVEL_GAUGE_MENU the way every other OK press in a
                // single-configKind module does (main.py's
                // gauge_menu_should_close() checks this per-press flag).
                dashboard.keep_gauge_menu_open()
            }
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
    // silent no-op (task-8-report.md, overview_picker.json).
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
