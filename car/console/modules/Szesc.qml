import QtQuick 6.8
import console 1.0
import "../menuGlue.js" as MenuGlue

// Module 5 — Sześć kanałów (configKind multi6), two styles: 1 = 2x3 tile
// grid (dense bands, digitPx 42), 2 = six full-width list rows (name left,
// value+unit right, dense band underneath). See task-3-brief.md. Contract
// block below is intentionally duplicated (not inherited) per every console
// module in this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 2
    property var selectedSensors: ["obd_coolant_temp", "obd_intake_temp", "obd_map",
                                    "obd_maf", "obd_lambda_o2", "obd_module_voltage"]
    readonly property bool menuActive: dashboard.gaugeMenuActive.length > sectionIndex ? dashboard.gaugeMenuActive[sectionIndex] : false
    function applySlotConfig() {
        var cfgs = dashboard.slotConfigs
        if (!cfgs || cfgs.length <= sectionIndex) return
        var c = cfgs[sectionIndex].config || {}
        if (c.sensors && c.sensors.length) selectedSensors = c.sensors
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
        { name: "kafle", value: "sześć kafli 2×3 z gęstym pasmem" },
        { name: "lista", value: "sześć wierszy na całą szerokość" }
    ]
    function _positionRows() {
        return root.selectedSensors.map(function (k, i) {
            return { key: k, name: "komórka " + (i + 1), value: SensorFeed.label(k) }
        })
    }
    function _assign(cell, key) {
        var ns = root.selectedSensors.slice()
        ns[cell] = key
        root.selectedSensors = ns
    }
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
            label: MenuGlue.moduleLabel(dashboard, root.sectionIndex, "szesc"),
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

    // Style 1 — kafle tapetują slot: 3px outer margin, 3px gutters, 2x3.
    Grid {
        id: grid
        visible: root.style === 1
        anchors.fill: parent
        anchors.margins: 3
        columns: 2
        rows: 3
        spacing: 3

        Repeater {
            model: root.selectedSensors
            delegate: Tile {
                required property var modelData
                width: (grid.width - grid.spacing) / 2
                height: (grid.height - grid.spacing * 2) / 3
                key: modelData
                digitPx: 42
                dense: true
            }
        }
    }

    // Style 2 — six full-width rows: name (left) + digit 32px + unit
    // (right), dense band underneath; row height (334-32)/6 per brief.
    Column {
        id: list
        visible: root.style === 2
        anchors.fill: parent
        anchors.topMargin: 16
        anchors.bottomMargin: 16
        anchors.leftMargin: 18
        anchors.rightMargin: 18
        spacing: 2

        Repeater {
            model: root.selectedSensors
            delegate: Item {
                id: row
                required property var modelData
                readonly property string key: modelData
                width: list.width
                // 6 rows + 5 * list.spacing must fill the 302px column
                // (334 - 2*16 margins) exactly, so the bottom row's margin
                // matches the top's — spacing subtracted here, not just
                // in the row height's own numerator (fix round 1).
                height: (Theme.slotH - 32 - 5 * list.spacing) / 6

                readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(row.key))
                readonly property bool stale: row.rawValue === undefined
                readonly property real numValue: row.stale ? NaN : row.rawValue
                readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(row.key))
                readonly property string st: row.stale ? "calm" : SensorFeed.state(row.key)

                Band {
                    id: rowBand
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: parent.bottom
                    dense: true
                    value: row.numValue
                    thr: row.thr
                }

                Item {
                    id: top
                    anchors.top: parent.top
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.bottom: rowBand.top
                    anchors.bottomMargin: 2

                    Text {
                        id: rowName
                        anchors.left: parent.left
                        anchors.right: valueWrap.left
                        anchors.rightMargin: 8
                        anchors.verticalCenter: parent.verticalCenter
                        text: SensorFeed.label(row.key)
                        font.family: Theme.fontTextMedium
                        font.pixelSize: 15
                        color: Theme.slateHi
                        elide: Text.ElideRight
                    }

                    Item {
                        id: valueWrap
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        width: rowDigit.implicitWidth + rowUnit.anchors.leftMargin + rowUnit.implicitWidth
                        height: rowDigit.implicitHeight

                        Text {
                            id: rowDigit
                            anchors.left: parent.left
                            anchors.verticalCenter: parent.verticalCenter
                            text: row.stale ? "—" : SensorFeed.fmt(row.rawValue, SensorFeed.unit(row.key))
                            font.family: Theme.fontDigitsBold
                            font.pixelSize: 32
                            color: row.stale ? Theme.slate : Theme.stateColor(row.st)
                        }
                        Text {
                            id: rowUnit
                            anchors.left: rowDigit.right
                            anchors.leftMargin: font.pixelSize * 0.2
                            anchors.baseline: rowDigit.baseline
                            text: row.stale ? "" : SensorFeed.unit(row.key)
                            font.family: Theme.fontText
                            font.pixelSize: 32 * 0.32
                            color: Theme.slate
                        }
                    }
                }
            }
        }
    }
}
