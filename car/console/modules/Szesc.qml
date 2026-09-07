import QtQuick 6.8
import console 1.0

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

    // ── Module menu (configKind multi6 — Task 8) ───────────────────────────
    // Review-only this task — see Cztery.qml for the identical
    // (intentionally duplicated) pattern and rationale.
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
