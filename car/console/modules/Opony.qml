import QtQuick 6.8
import console 1.0

// Module 6 — Opony (configKind none, fixed channels). Four tire pressures
// laid out around an MX-5 NC top-view silhouette (assets/console/
// mx5_top.svg — wheels removed from the SVG, drawn here as Rectangle so
// each can be coloured by SensorFeed.state()). Each corner is a two-sided
// Band (alarmLo/warningLo below, warningHi/alarmHi above) with a target
// triangle from admin.tireTargets. See task-7-brief.md Interfaces / spec
// R25. Contract block below is intentionally duplicated (not inherited)
// per every console module in this plan.
Item {
    id: root
    width: Theme.moduleW
    height: Theme.slotH

    property int sectionIndex: 0
    property int style: 1
    readonly property int styleCount: 1
    readonly property bool menuActive: dashboard.gaugeMenuActive.length > sectionIndex ? dashboard.gaugeMenuActive[sectionIndex] : false
    // configKind "none" — no sensors/style config to read besides `style`
    // itself (styleCount is 1, so this is a no-op today, kept for parity
    // with every other module's contract block).
    function applySlotConfig() {
        var cfgs = dashboard.slotConfigs
        if (!cfgs || cfgs.length <= sectionIndex) return
        var c = cfgs[sectionIndex].config || {}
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

    // ── Module menu (configKind none — Task 8) ─────────────────────────────
    // No sensors/cells to pick — the menu just says so; still reports
    // open/close so the pit-wall mirror matches every other module.
    property var menu: null
    function _openMenu() {
        if (!root.menu) return
        root.menu.keys = []
        root.menu.cursor = 0
        root.menu.title = "brak ustawień"
        root.menu.style = root.style
        root.menu.styleCount = root.styleCount
        dashboard.report_ui("slot" + sectionIndex, { kind: "list", title: root.menu.title, items: [], index: 0, style: root.style })
    }
    function _syncMenu() {
        if (root.menuActive) root._openMenu()
        else if (root.menu) dashboard.report_ui("slot" + sectionIndex, null)
    }
    onMenuActiveChanged: root._syncMenu()
    onMenuChanged: root._syncMenu()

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

    // Plan-mandated exception to "Theme tokens only" (task-7-brief.md
    // Interfaces / carried item 4): the calm-state wheel fill is a
    // specific dark tone distinct from Theme.stateColor("calm")==bone,
    // matching the mockup's wheel <rect fill="#05070A">.
    readonly property color calmWheelFill: "#05070A"

    // Fixed channel set (R25) — cx/cy are wheel *centres* in the SVG's own
    // viewBox units (viewBox="-4 -2 108 236"), per task-7-brief.md
    // Interfaces: fl (6,48) fr (94,48) rl (6,183) rr (94,183).
    readonly property var corners: [
        {key: "tire_pressure_fl", label: "przód L", cx: 6,  cy: 48,  corner: "fl"},
        {key: "tire_pressure_fr", label: "przód P", cx: 94, cy: 48,  corner: "fr"},
        {key: "tire_pressure_rl", label: "tył L",   cx: 6,  cy: 183, corner: "rl"},
        {key: "tire_pressure_rr", label: "tył P",   cx: 94, cy: 183, corner: "rr"},
    ]

    // Not a full-bleed tile grid — padded like Nadzor.qml (task-7-brief.md
    // carried item 2).
    Item {
        id: content
        anchors.fill: parent
        anchors.leftMargin: Theme.slotPadH
        anchors.rightMargin: Theme.slotPadH
        anchors.topMargin: Theme.slotPadV
        anchors.bottomMargin: Theme.slotPadV

        // 3 columns (1fr | 118px | 1fr) x 2 rows, per Interfaces.
        readonly property int colGap: 10
        readonly property int rowGap: 6
        readonly property int carW: 118
        readonly property real sideW: (content.width - content.carW - 2 * content.colGap) / 2
        readonly property real rowH: (content.height - content.rowGap) / 2

        // ---------------- Car silhouette (centre column, spans both rows) ----------------
        Item {
            id: carCell
            x: content.sideW + content.colGap
            y: 0
            width: content.carW
            height: content.height

            Image {
                id: carImg
                anchors.fill: parent
                fillMode: Image.PreserveAspectFit
                source: "../../../assets/console/mx5_top.svg"
                sourceSize.width: width
                sourceSize.height: height
                smooth: true
            }

            // Wheel rects were removed from the SVG (Interfaces) — drawn
            // here instead so each can carry SensorFeed.state() colour.
            // Scale/offset map the SVG's own viewBox ("-4 -2 108 236") onto
            // Image.paintedWidth/paintedHeight (letterboxed by
            // PreserveAspectFit inside this cell).
            readonly property real svgScale: carImg.paintedWidth / 108
            readonly property real imgLeft: carImg.x + (carImg.width - carImg.paintedWidth) / 2
            readonly property real imgTop: carImg.y + (carImg.height - carImg.paintedHeight) / 2

            Repeater {
                model: root.corners
                delegate: Rectangle {
                    id: wheel
                    required property var modelData
                    readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(wheel.modelData.key))
                    readonly property bool stale: wheel.rawValue === undefined
                    readonly property string st: wheel.stale ? "calm" : SensorFeed.state(wheel.modelData.key)
                    width: 13 * carCell.svgScale
                    height: 28 * carCell.svgScale
                    radius: 2.5 * carCell.svgScale
                    x: carCell.imgLeft + (wheel.modelData.cx + 4 - 6.5) * carCell.svgScale
                    y: carCell.imgTop + (wheel.modelData.cy + 2 - 14) * carCell.svgScale
                    color: wheel.stale ? Theme.slate
                           : (wheel.st === "calm" ? root.calmWheelFill : Theme.stateColor(wheel.st))
                }
            }
        }

        // ---------------- Four corner readouts ----------------
        Repeater {
            model: root.corners
            delegate: Item {
                id: corner
                required property var modelData
                required property int index
                readonly property bool isRight: corner.index === 1 || corner.index === 3
                readonly property bool isBottom: corner.index >= 2
                x: corner.isRight ? content.sideW + content.carW + 2 * content.colGap : 0
                y: corner.isBottom ? content.rowH + content.rowGap : 0
                width: content.sideW
                height: content.rowH

                readonly property var rawValue: (SensorFeed.tick, SensorFeed.value(corner.modelData.key))
                readonly property bool stale: corner.rawValue === undefined
                readonly property var thr: (SensorFeed.tick, SensorFeed.threshold(corner.modelData.key))
                readonly property string st: corner.stale ? "calm" : SensorFeed.state(corner.modelData.key)
                // admin.tireTargets is a QVariantMap {fl,fr,rl,rr} (see
                // main.py AdminBackend.tireTargets), not an array — fix
                // round 1.
                readonly property real target: (typeof admin !== "undefined" && admin && admin.tireTargets
                                                 && admin.tireTargets[corner.modelData.corner] !== undefined
                                                 && admin.tireTargets[corner.modelData.corner] !== null)
                                                ? admin.tireTargets[corner.modelData.corner] : NaN

                Column {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 5

                    Text {
                        text: corner.modelData.label
                        font.family: Theme.fontText
                        font.pixelSize: 14
                        color: Theme.slate
                    }

                    Item {
                        width: parent.width
                        height: cornerDigit.implicitHeight
                        Text {
                            id: cornerDigit
                            anchors.left: parent.left
                            text: corner.stale ? "—" : SensorFeed.fmt(corner.rawValue, "bar")
                            font.family: Theme.fontDigitsBold
                            font.pixelSize: 50
                            color: corner.stale ? Theme.slate : Theme.stateColor(corner.st)
                        }
                        Text {
                            anchors.left: cornerDigit.right
                            anchors.leftMargin: cornerDigit.font.pixelSize * 0.2
                            anchors.baseline: cornerDigit.baseline
                            text: corner.stale ? "" : "bar"
                            font.family: Theme.fontText
                            font.pixelSize: 50 * 0.3
                            color: Theme.slate
                        }
                    }

                    Band {
                        width: parent.width
                        dense: true
                        value: corner.stale ? NaN : corner.rawValue
                        thr: corner.thr
                        target: corner.target
                    }
                }
            }
        }
    }
}
