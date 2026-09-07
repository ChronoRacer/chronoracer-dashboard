import QtQuick 6.8
import console 1.0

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

    // ── Module menu (configKind multi4 — Task 8) ───────────────────────────
    // Review-only this task: Up/Down highlights which of the 4 cells is
    // shown (title "komórka N"); it does not reassign the sensor for that
    // cell — `selectedSensors` stays whatever the active slotConfig/profile
    // set. A full per-cell picker needs a 3rd input axis that Left/Right
    // (now style-only) no longer frees up; see task-8-report.md.
    property var menu: null
    property int _menuCell: 0
    function _menuEntries() {
        return root.selectedSensors.map(function (k) { return { key: k, name: SensorFeed.label(k), unit: SensorFeed.unit(k) } })
    }
    function _reportMenu() {
        if (!root.menuActive || !root.menu) { dashboard.report_ui("slot" + sectionIndex, null); return }
        var items = root.menu.keys.map(function (e) {
            var v = SensorFeed.value(e.key)
            return { name: e.name, value: v === undefined ? "brak czujnika" : (SensorFeed.fmt(v, e.unit) + e.unit) }
        })
        dashboard.report_ui("slot" + sectionIndex, { kind: "list", title: root.menu.title, items: items, index: root.menu.cursor, style: root.style })
    }
    function _openMenu() {
        if (!root.menu) return
        var entries = root._menuEntries()
        root.menu.keys = entries
        root.menu.cursor = Math.min(root._menuCell, Math.max(0, entries.length - 1))
        root.menu.title = "komórka " + (root.menu.cursor + 1)
        root.menu.style = root.style
        root.menu.styleCount = root.styleCount
        root._reportMenu()
    }
    function _syncMenu() { if (root.menuActive) { root._menuCell = 0; root._openMenu() } else if (root.menu) dashboard.report_ui("slot" + sectionIndex, null) }
    onMenuActiveChanged: root._syncMenu()
    onMenuChanged: root._syncMenu()
    onStyleChanged: if (root.menuActive && root.menu) { root.menu.style = root.style; root._reportMenu() }
    Connections {
        target: root.menu
        function onPicked(key) { root._menuCell = root.menu.cursor; root.menu.title = "komórka " + (root._menuCell + 1); root._reportMenu() }
    }

    Connections {
        target: dashboard
        function onSlotConfigsChanged() { applySlotConfig() }
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== sectionIndex || !menuActive) return
            if (btn === "Left") style = style > 1 ? style - 1 : styleCount
            if (btn === "Right") style = style < styleCount ? style + 1 : 1
            if (btn === "Up" && root.menu) root.menu.moveCursor(-1)
            if (btn === "Down" && root.menu) root.menu.moveCursor(1)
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
