import QtQuick 6.8
import console 1.0

// Jeden module, style 1 — segmented arc gauge (Canvas). See task-5-brief.md
// Interfaces + mockup fragment "7C digital": 48 segments over a 240° sweep
// starting at 150° (an open "mouth" at the bottom where the hero digit and
// TrendChip sit — see modules/Jeden.qml), radius = min(w,h)*0.4, 13px
// thick. A segment is "lit" (opacity 1, coloured by its own zone — bone /
// amber past `warning` / red past `alarm`) once the value has reached it;
// segments beyond the value sit dim — inside a threshold zone at opacity
// .28 in that zone's colour, elsewhere at the generic .10. Repaints only
// when the value rounded to 0.5%-of-range steps changes, or the threshold
// set changes — the same rule as Trace.qml's gate (module contract:
// "Canvas przemalowywany tylko przy zmianie wartości zaokrąglonej do 0,5%
// zakresu"), not the coarser 48-segment boundary: the 4px value marker is
// drawn from the continuous `frac` inside this same onPaint, so gating on
// `litCount` alone (~2.1%/segment) would leave the marker visibly stale
// for several ticks between segment boundaries (see task-5-report.md
// "Fix round 1").
Item {
    id: root
    property real value: NaN
    property var thr: null

    readonly property real cx: width / 2
    readonly property real cy: height / 2
    readonly property real radius: Math.min(width, height) * 0.4
    readonly property real thickness: 13
    readonly property int segCount: 48
    readonly property real startDeg: 150
    readonly property real sweepDeg: 240
    readonly property real segStepDeg: sweepDeg / segCount   // 5°/segment slot
    readonly property real segArcDeg: segStepDeg * 0.75      // 3.75° drawn, .25 gap

    readonly property real lo: (thr && thr.min !== null && thr.min !== undefined) ? thr.min : 0
    readonly property real hi: (thr && thr.max !== null && thr.max !== undefined) ? thr.max : 100
    readonly property real span: Math.max(hi - lo, 1e-9)
    readonly property real frac: isNaN(value) ? 0 : Math.max(0, Math.min(1, (value - lo) / span))
    // Trace.qml's exact gate ("Math.round(frac*200)" — 200 steps = 0.5%
    // each); litCount is derived from this rounded value (not the raw
    // frac) so the painted state and the repaint gate can never disagree.
    readonly property int roundedFrac: isNaN(value) ? -1 : Math.round(frac * 200)
    readonly property int litCount: roundedFrac < 0 ? 0 : Math.max(0, Math.min(segCount, Math.floor(roundedFrac / 200 * segCount)))

    // Zone test for an absolute value — mirrors Band.qml's own _state(),
    // duplicated rather than shared per this plan's module convention.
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

    // Point on the arc at a given value-fraction (0 = min/start, 1 = max/
    // end), offset outward by rOffset — used to place the Text labels
    // below (outside the Canvas, per the brief).
    function pt(frac, rOffset) {
        var ang = (root.startDeg + frac * root.sweepDeg) * Math.PI / 180
        var r = root.radius + rOffset
        return Qt.point(root.cx + r * Math.cos(ang), root.cy + r * Math.sin(ang))
    }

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
            ctx.lineCap = "butt"
            for (var i = 0; i < root.segCount; i++) {
                var segMidVal = root.lo + (i + 0.5) / root.segCount * root.span
                var zone = root.zoneAt(segMidVal)
                var lit = i < root.litCount
                var color = zone === "alarm" ? Theme.redline : zone === "warn" ? Theme.amber : Theme.bone
                var opacity = lit ? 1.0 : (zone === "calm" ? 0.10 : 0.28)
                var a0 = (root.startDeg + i * root.segStepDeg) * Math.PI / 180
                var a1 = a0 + root.segArcDeg * Math.PI / 180
                ctx.beginPath()
                ctx.arc(root.cx, root.cy, root.radius, a0, a1, false)
                ctx.lineWidth = root.thickness
                ctx.strokeStyle = Qt.rgba(color.r, color.g, color.b, opacity)
                ctx.stroke()
            }
            if (!isNaN(root.value)) {
                var mAng = (root.startDeg + root.frac * root.sweepDeg) * Math.PI / 180
                var r0 = root.radius + root.thickness / 2 + 4
                var r1 = r0 + 6
                var x0 = root.cx + r0 * Math.cos(mAng), y0 = root.cy + r0 * Math.sin(mAng)
                var x1 = root.cx + r1 * Math.cos(mAng), y1 = root.cy + r1 * Math.sin(mAng)
                ctx.lineCap = "round"
                ctx.lineWidth = 4
                ctx.strokeStyle = root.valueColor
                ctx.beginPath(); ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke()
            }
        }
    }

    // min/max at the arc ends, warning/alarm near their zone boundary —
    // via pt(frac), outside the Canvas. A channel without thresholds (thr
    // null, or warning/alarm absent) simply shows no zones/gates: `thr`
    // guards below make every one of these labels invisible/empty.
    Text {
        readonly property var p: root.pt(0, 32)
        visible: !!root.thr
        x: p.x - width / 2; y: p.y - height / 2
        text: root.thr ? Math.round(root.lo) : ""
        font.family: Theme.fontDigitsBold; font.pixelSize: 15
        color: Theme.slateHi
        horizontalAlignment: Text.AlignHCenter
    }
    Text {
        readonly property var p: root.pt(1, 32)
        visible: !!root.thr
        x: p.x - width / 2; y: p.y - height / 2
        text: root.thr ? Math.round(root.hi) : ""
        font.family: Theme.fontDigitsBold; font.pixelSize: 15
        color: Theme.slateHi
        horizontalAlignment: Text.AlignHCenter
    }
    Text {
        readonly property bool has: root.thr && root.thr.warning !== null && root.thr.warning !== undefined
        readonly property var p: has ? root.pt((root.thr.warning - root.lo) / root.span, 32) : Qt.point(0, 0)
        visible: has
        x: p.x - width / 2; y: p.y - height / 2
        text: has ? Math.round(root.thr.warning) : ""
        font.family: Theme.fontDigitsBold; font.pixelSize: 15
        color: Theme.amber
        horizontalAlignment: Text.AlignHCenter
    }
    Text {
        readonly property bool has: root.thr && root.thr.alarm !== null && root.thr.alarm !== undefined
        readonly property var p: has ? root.pt((root.thr.alarm - root.lo) / root.span, 32) : Qt.point(0, 0)
        visible: has
        x: p.x - width / 2; y: p.y - height / 2
        text: has ? Math.round(root.thr.alarm) : ""
        font.family: Theme.fontDigitsBold; font.pixelSize: 15
        color: Theme.redline
        horizontalAlignment: Text.AlignHCenter
    }
}
