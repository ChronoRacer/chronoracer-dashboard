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
    Connections {
        target: dashboard
        function onSlotConfigsChanged() { applySlotConfig() }
        function onButtonPressed(btn) {
            if (dashboard.selectedSection !== sectionIndex || !menuActive) return
            if (btn === "Left") style = style > 1 ? style - 1 : styleCount
            if (btn === "Right") style = style < styleCount ? style + 1 : 1
            /* Up/Down: menu.moveCursor(±1) (ModuleMenu, Task 8) */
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
