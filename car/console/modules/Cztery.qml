import QtQuick 6.8
import console 1.0
import "../menuGlue.js" as MenuGlue

// Module 4 — Cztery kanały (configKind multi4). Four sensors in a 2x2 tile
// grid, 3px gutters/margin, full-band tiles (digitPx 66). See
// task-3-brief.md. Contract block below is intentionally duplicated
// (not inherited) per every console module in this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 1
    property var selectedSensors: ["obd_coolant_temp", "obd_intake_temp", "obd_map", "obd_module_voltage"]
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

    // ── Module menu (configKind multi4 — two-level cell/pick, fix round 1) ──
    // Cell mode (default when the menu opens): Up/Down move the cell
    // cursor, title "komórka N", list = each cell's current sensor+value;
    // OK enters pick mode for the highlighted cell, Cancel closes the whole
    // menu (dashboard.close_gauge_menu() — Python defers entirely to this
    // module's OK/Cancel while its menu is open; see main.py's
    // LEVEL_GAUGE_MENU branch). Pick mode: title "komórka N — wybierz
    // kanał", Up/Down browse the full sensorList+obdGaugeProfiles()
    // candidate list (current sensor preselected), OK applies to that cell
    // and returns to cell mode, Cancel returns to cell mode unchanged.
    // ◀▶ (style) is unaffected by mode — Cztery's styleCount is 1 today
    // (no-op), kept for parity with every other module's contract block.
    property var menu: null
    property bool _menuPicking: false
    property int _menuCell: 0
    function _cellEntries() {
        return root.selectedSensors.map(function (k) { return { key: k, name: SensorFeed.label(k), unit: SensorFeed.unit(k) } })
    }
    function _pickEntries() {
        var src = dashboard.sensorList.concat(dashboard.obdGaugeProfiles())
        var entries = src.map(function (p) { return { key: p.key, name: p.displayName, unit: p.unit } })
        var live = [], dead = []
        for (var i = 0; i < entries.length; i++)
            (SensorFeed.value(entries[i].key) === undefined ? dead : live).push(entries[i])
        return live.concat(dead)
    }
    function _cellTitle(i) { return "komórka " + (i + 1) }
    function _reportMenu() {
        if (!root.menuActive) { MenuGlue.closeReport(dashboard, sectionIndex); return }
        MenuGlue.reportMenu(dashboard, SensorFeed, sectionIndex, root.menu, root.style,
                             { mode: root._menuPicking ? "pick" : "cells", cell: root._menuCell })
    }
    function _showCells() {
        if (!root.menu) return
        root._menuPicking = false
        var entries = root._cellEntries()
        root.menu.keys = entries
        root.menu.cursor = Math.min(root._menuCell, Math.max(0, entries.length - 1))
        root._menuCell = root.menu.cursor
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
        var curKey = root.selectedSensors[root._menuCell]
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
            // Cell mode: cursor move also changes which cell is highlighted
            // (tracked separately as `_menuCell` for the title/report).
            // Pick mode: cursor move is browse-only — OK (onButtonPressed)
            // is what actually applies it — but report_ui must still track
            // the browsing cursor (fix round 2: it was going stale while
            // picking, since only cell-mode moves used to re-report).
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
            // Fix round 2: Left/Right (style) is ignored in pick mode —
            // only cell mode's ◀▶ cycles style, per the two-level ruling.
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
                    var ns = root.selectedSensors.slice()
                    ns[root._menuCell] = picked.key
                    root.selectedSensors = ns
                    root._showCells()
                }
                if (btn === "Cancel") root._showCells()
            }
        }
    }

    // Kafle tapetują slot: 3px outer margin, 3px gutters between tiles.
    Grid {
        id: grid
        anchors.fill: parent
        anchors.margins: 3
        columns: 2
        rows: 2
        spacing: 3

        Repeater {
            model: root.selectedSensors
            delegate: Tile {
                required property var modelData
                width: (grid.width - grid.spacing) / 2
                height: (grid.height - grid.spacing) / 2
                key: modelData
                digitPx: 66
                dense: false
            }
        }
    }
}
