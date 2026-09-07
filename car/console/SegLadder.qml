import QtQuick 6.8
import console 1.0

// Jeden module, style 2 — segmented vertical ladder (Canvas). See
// task-5-brief.md Interfaces + mockup fragment "7D ladder": 30 segments
// stacked bottom (min) to top (max), filling `width` × `height` — `width`
// is a plain Item property (54px for Task 5's style 2; Task 6 sets a
// different column width, nothing here is hardcoded to 54). Same lit/zone
// colouring rule as SegArc. Gates (warning/alarm) draw as horizontal ticks
// extending 20px to the right of `width`, with a threshold caption; the
// value marker is a short tick 4px to the left; min/max sit at the bottom/
// top ends.
//
// `captionsInside`/`showEnds` (Task 6 fix round 1, controller ruling): both
// default to Task 5's original rendering (ticks+captions 20px right of
// `width`, min/max captions, left value marker) so Jeden's style 2 is
// pixel-unchanged. Dwa's style 2 ("3b two_slot columns" — full-column-width
// ladder, threshold value baked into the bar's own right edge, no min/max)
// sets `captionsInside: true, showEnds: false` and hands `width` the full
// column width instead of reserving side margins for these decorations.
Item {
    id: root
    property real value: NaN
    property var thr: null
    property bool captionsInside: false
    property bool showEnds: true

    readonly property int segCount: 30
    readonly property real gateThickness: 2

    readonly property real lo: (thr && thr.min !== null && thr.min !== undefined) ? thr.min : 0
    readonly property real hi: (thr && thr.max !== null && thr.max !== undefined) ? thr.max : 100
    readonly property real span: Math.max(hi - lo, 1e-9)
    readonly property real frac: isNaN(value) ? 0 : Math.max(0, Math.min(1, (value - lo) / span))
    // Trace.qml's exact gate ("Math.round(frac*200)" — 200 steps = 0.5%
    // each); litCount is derived from this rounded value (not the raw
    // frac) so the painted state and the repaint gate can never disagree
    // — see SegArc.qml / task-5-report.md "Fix round 1".
    readonly property int roundedFrac: isNaN(value) ? -1 : Math.round(frac * 200)
    readonly property int litCount: roundedFrac < 0 ? 0 : Math.max(0, Math.min(segCount, Math.floor(roundedFrac / 200 * segCount)))

    function zoneAt(v) {
        if (!thr) return "calm"
        var isLo = thr.direction === "low"
        if (thr.alarm !== null && thr.alarm !== undefined && (isLo ? v <= thr.alarm : v >= thr.alarm)) return "alarm"
        if (thr.alarmHi !== null && thr.alarmHi !== undefined && v >= thr.alarmHi) return "alarm"
        if (thr.warning !== null && thr.warning !== undefined && (isLo ? v <= thr.warning : v >= thr.warning)) return "warn"
        if (thr.warningHi !== null && thr.warningHi !== undefined && v >= thr.warningHi) return "warn"
        return "calm"
    }
    readonly property string valueZone: isNaN(value) ? "calm" : zoneAt(value)
    readonly property color valueColor: valueZone === "alarm" ? Theme.redline : valueZone === "warn" ? Theme.amber : Theme.bone
    function yForFrac(f) { return root.height - f * root.height }

    property int _paintedFrac: -999
    property string _paintedZoneKey: ""
    function _repaintIfNeeded() {
        var zk = root.thr ? [root.thr.warning, root.thr.alarm, root.thr.warningHi, root.thr.alarmHi].join("|") : ""
        if (root.roundedFrac !== root._paintedFrac || zk !== root._paintedZoneKey) {
            root._paintedFrac = root.roundedFrac
            root._paintedZoneKey = zk
            canvas.requestPaint()
        }
    }
    onRoundedFracChanged: root._repaintIfNeeded()
    onThrChanged: root._repaintIfNeeded()
    onWidthChanged: canvas.requestPaint()
    onHeightChanged: canvas.requestPaint()
    Component.onCompleted: canvas.requestPaint()

    Canvas {
        id: canvas
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            var stepPx = root.height / root.segCount
            var segPx = stepPx * 0.75
            for (var i = 0; i < root.segCount; i++) {
                var segMidVal = root.lo + (i + 0.5) / root.segCount * root.span
                var zone = root.zoneAt(segMidVal)
                var lit = i < root.litCount
                var color = zone === "alarm" ? Theme.redline : zone === "warn" ? Theme.amber : Theme.bone
                var opacity = lit ? 1.0 : (zone === "calm" ? 0.10 : 0.28)
                var yBottom = root.height - i * stepPx
                var yTop = yBottom - segPx
                ctx.fillStyle = Qt.rgba(color.r, color.g, color.b, opacity)
                ctx.fillRect(0, yTop, width, segPx)
            }
        }
    }

    // Value marker, 4px to the left of the column — a plain Rectangle, not
    // drawn inside the Canvas: a Canvas's backing store is exactly
    // width×height starting at its own (0,0), so anything painted at a
    // negative x (as this marker needs) is simply never in the buffer and
    // never shows, unlike a sibling Item which isn't clipped to the
    // column's bounds (see task-5-report.md "Fix round 1").
    Rectangle {
        // Mockup's `.vstack` (Dwa style 2) has no equivalent left marker —
        // dropped whenever captionsInside (the value is already legible
        // via the lit/unlit segment boundary itself, "battery" style).
        visible: !isNaN(root.value) && !root.captionsInside
        x: -12
        y: root.yForFrac(root.frac) - height / 2
        width: 8; height: 4
        radius: 2
        color: root.valueColor
    }

    // Gate ticks + threshold captions. Default: 20px right of the column,
    // caption further right (Jeden style 2, unchanged). `captionsInside`:
    // the gate line spans the full ladder width and the caption sits
    // right-aligned just inside the bar's own right edge, 6px from it and
    // 4px above the line (mockup "3b two_slot columns" `.vstack .gw/.ga i`
    // — `right: 6px`, offset above its own 2px-tall line). A channel
    // without warning/alarm shows neither (visible: has), in both modes.
    Repeater {
        model: ["warning", "alarm"]
        delegate: Item {
            id: gateDelegate
            required property string modelData
            readonly property bool has: root.thr && root.thr[modelData] !== null && root.thr[modelData] !== undefined
            readonly property color gateColor: modelData === "alarm" ? Theme.redline : Theme.amber
            readonly property real gy: has ? root.yForFrac((root.thr[modelData] - root.lo) / root.span) : 0
            visible: has
            Rectangle {
                x: root.captionsInside ? 0 : root.width + 4
                y: gateDelegate.gy - height / 2
                width: root.captionsInside ? root.width : 20
                height: root.gateThickness
                color: gateDelegate.gateColor
            }
            Text {
                x: root.captionsInside ? (root.width - 6 - implicitWidth) : (root.width + 4 + 20 + 6)
                y: root.captionsInside ? (gateDelegate.gy - 4 - implicitHeight) : (gateDelegate.gy - height / 2)
                text: gateDelegate.has ? Math.round(root.thr[gateDelegate.modelData]) : ""
                font.family: Theme.fontDigitsBold
                font.pixelSize: root.captionsInside ? 15 : 16
                color: gateDelegate.gateColor
            }
        }
    }

    Text {
        visible: !!root.thr && root.showEnds
        text: root.thr ? Math.round(root.lo) : ""
        x: -4 - implicitWidth
        y: root.height - implicitHeight / 2
        font.family: Theme.fontDigitsBold; font.pixelSize: 14
        color: Theme.slateHi
    }
    Text {
        visible: !!root.thr && root.showEnds
        text: root.thr ? Math.round(root.hi) : ""
        x: -4 - implicitWidth
        y: -implicitHeight / 2
        font.family: Theme.fontDigitsBold; font.pixelSize: 14
        color: Theme.slateHi
    }
}
