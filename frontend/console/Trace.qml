import QtQuick 6.8
import console 1.0

// Shared trace/chart primitive for module 1 (Nadzór), both styles — see
// task-4-brief.md Interfaces. Plots `series` ([[xOffSecs, v], ...],
// chronological) against a fixed [yMin, yMax] vertical range. The "past"
// portion of the canvas gets width*(windowSecs/(windowSecs+futureSecs)),
// the remainder is reserved for the dotted projection (futureSecs: 0 hides
// it entirely — style 2's full-chart use).
//
// x-position convention: every point's pixel x is derived from its offset
// *relative to the series' own last (newest) sample* — `p[0] - lastX` —
// never from an assumed absolute zero. This deliberately makes Trace
// agnostic to which x convention the caller's `series` uses: the real
// ChartDataService.get_chart_data_windowed() returns x in [0 (oldest),
// windowSecs] (≈"now" at windowSecs), while this task's fake-backend
// scenarios (docs/design/scenarios/mod_nadzor_*.json) were written with x
// in [-windowSecs (oldest), 0] ("now" at 0) per the brief's own scenario
// spec — both self-heal here because only inter-point spacing and "last
// sample = now" are used, never the raw offset's absolute value. See
// task-4-report.md for this mismatch and why it wasn't "fixed" upstream
// (out of this task's scope — backend/services/chart_service.py is Plan 1
// code, and Global Constraints restrict Python changes to navigation/
// registry/Zjazd for this plan).
Item {
    id: root
    property var series: []
    property real windowSecs: 1200
    property real futureSecs: 0
    property real yMin: 0
    property real yMax: 100
    property real warning: NaN
    property real alarm: NaN
    property real projectionMinutes: NaN
    // Style 2 (full-chart) shows a floor (yMin) label on the left in
    // addition to the threshold label; style 1's compact hero trace does
    // not (see mockup fragments 0/0b vs 0c).
    property bool showFloor: false
    property color lineColor: Theme.bone

    readonly property real ySpan: Math.max(root.yMax - root.yMin, 1e-9)
    readonly property real pastFrac: root.windowSecs / Math.max(root.windowSecs + root.futureSecs, 1e-6)
    readonly property real pastW: root.width * root.pastFrac

    function xForOffset(offsetSecs) {
        // offsetSecs: seconds relative to "now" — <= 0 for past (mapped
        // into the pastW-wide portion), > 0 for the projected future.
        if (offsetSecs <= 0)
            return root.pastW * (1 + offsetSecs / Math.max(root.windowSecs, 1e-6))
        return root.pastW + (offsetSecs / Math.max(root.futureSecs, 1e-6)) * (root.width - root.pastW)
    }
    function yForValue(v) {
        var f = (v - root.yMin) / root.ySpan
        return root.height - Math.max(0, Math.min(1, f)) * root.height
    }
    function _lastPoint() {
        return (root.series && root.series.length) ? root.series[root.series.length - 1] : null
    }
    // Repaint gate (module contract: "Canvas przemalowywany tylko przy
    // zmianie wartości zaokrąglonej do 0,5% zakresu") — `series` gets a
    // brand-new array reference from dashboard.getChartDataWindowed() on
    // every SensorFeed tick regardless of whether the data actually moved,
    // so gating on the *reference* would repaint at 10 Hz for nothing;
    // gate on the newest sample's value rounded to 0.5%-of-span steps
    // instead (mirrors "tick zaokrąglone" from the brief).
    property real _paintedRoundedV: NaN
    function _roundedV() {
        var p = root._lastPoint()
        if (!p) return NaN
        return Math.round(((p[1] - root.yMin) / root.ySpan) * 200)
    }
    onSeriesChanged: {
        var r = root._roundedV()
        if (r !== root._paintedRoundedV || (isNaN(r) !== isNaN(root._paintedRoundedV))) {
            root._paintedRoundedV = r
            canvas.requestPaint()
        }
    }
    onWarningChanged: canvas.requestPaint()
    onAlarmChanged: canvas.requestPaint()
    onProjectionMinutesChanged: canvas.requestPaint()
    onWindowSecsChanged: canvas.requestPaint()
    onFutureSecsChanged: canvas.requestPaint()
    // yMin/yMax get the same "only repaint on a meaningful change" gate as
    // series (above): for a threshold-less channel, Nadzor.qml derives
    // these from SensorFeed.stats(...).min/max, which can wobble by
    // insignificant amounts as the ring-buffer window rolls — repainting
    // on every such wobble would defeat the whole gating exercise.
    property real _paintedYMin: NaN
    property real _paintedYMax: NaN
    function _maybeRepaintForRange() {
        var tol = Math.max(root.ySpan * 0.005, 1e-9)
        if (isNaN(root._paintedYMin) || isNaN(root._paintedYMax)
            || Math.abs(root.yMin - root._paintedYMin) >= tol
            || Math.abs(root.yMax - root._paintedYMax) >= tol) {
            root._paintedYMin = root.yMin
            root._paintedYMax = root.yMax
            canvas.requestPaint()
        }
    }
    onYMinChanged: root._maybeRepaintForRange()
    onYMaxChanged: root._maybeRepaintForRange()
    onLineColorChanged: canvas.requestPaint()
    onWidthChanged: canvas.requestPaint()
    onHeightChanged: canvas.requestPaint()
    Component.onCompleted: {
        root._paintedYMin = root.yMin
        root._paintedYMax = root.yMax
        canvas.requestPaint()
    }

    Canvas {
        id: canvas
        anchors.fill: parent
        onPaint: {
            var ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            if (!root.series || root.series.length < 1) return
            var last = root.series[root.series.length - 1]
            var pts = []
            for (var i = 0; i < root.series.length; i++) {
                var p = root.series[i]
                pts.push([root.xForOffset(p[0] - last[0]), root.yForValue(p[1])])
            }
            // threshold lines — dashed, slateHi, drawn first (under the fill/line)
            ctx.setLineDash([4, 5])
            ctx.strokeStyle = Theme.slateHi
            ctx.lineWidth = 1.5
            var thresholds = [root.warning, root.alarm]
            for (i = 0; i < thresholds.length; i++) {
                var t = thresholds[i]
                // Skip NaN and out-of-[yMin,yMax] thresholds — matches the
                // label Text items' own `visible` guard below, so a
                // threshold outside the plotted range never shows as a
                // stray line pinned to an edge with no label.
                if (isNaN(t) || t < root.yMin || t > root.yMax) continue
                var ty = root.yForValue(t)
                ctx.beginPath(); ctx.moveTo(0, ty); ctx.lineTo(root.width, ty); ctx.stroke()
            }
            ctx.setLineDash([])
            // fill under the curve
            ctx.beginPath()
            ctx.moveTo(pts[0][0], root.height)
            for (i = 0; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1])
            ctx.lineTo(pts[pts.length - 1][0], root.height)
            ctx.closePath()
            ctx.fillStyle = Qt.rgba(root.lineColor.r, root.lineColor.g, root.lineColor.b, 0.10)
            ctx.fill()
            // the trace itself
            ctx.beginPath()
            ctx.moveTo(pts[0][0], pts[0][1])
            for (i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1])
            ctx.strokeStyle = root.lineColor
            ctx.lineWidth = 2.5
            ctx.lineJoin = "round"
            ctx.stroke()
            // last-sample ("now") marker — inset by the marker radius so
            // it isn't clipped at a canvas edge. With futureSecs: 0 (style
            // 2), xForOffset(0) === width exactly, so the un-inset dot
            // would render half off-canvas and read as missing.
            var lastPx = pts[pts.length - 1]
            var markerR = 1.7
            var mx = Math.max(markerR, Math.min(root.width - markerR, lastPx[0]))
            var my = Math.max(markerR, Math.min(root.height - markerR, lastPx[1]))
            ctx.beginPath(); ctx.arc(mx, my, markerR, 0, Math.PI * 2); ctx.fillStyle = root.lineColor; ctx.fill()
            // dotted projection to the threshold crossing, only when it
            // actually lands inside the reserved future area
            if (!isNaN(root.projectionMinutes) && root.futureSecs > 0) {
                var etaSecs = root.projectionMinutes * 60
                if (etaSecs >= 0 && etaSecs <= root.futureSecs) {
                    var targetY = !isNaN(root.warning) ? root.warning : root.alarm
                    var tx = root.xForOffset(etaSecs)
                    var ty2 = root.yForValue(targetY)
                    ctx.setLineDash([2, 5])
                    ctx.beginPath(); ctx.moveTo(lastPx[0], lastPx[1]); ctx.lineTo(tx, ty2); ctx.stroke()
                    ctx.setLineDash([])
                    ctx.beginPath(); ctx.moveTo(tx, ty2 - 6); ctx.lineTo(tx, ty2 + 6)
                    ctx.lineWidth = 3; ctx.strokeStyle = root.lineColor; ctx.stroke()
                    ctx.beginPath(); ctx.arc(tx, ty2, 2, 0, Math.PI * 2); ctx.fillStyle = root.lineColor; ctx.fill()
                }
            }
        }
    }

    // Threshold/floor value labels — outside the Canvas, per the brief
    // ("Etykiety osi/wartości progów — poza Canvas, Textami").
    // Sit just above the dashed line (baseline ~2px clear of it), not
    // straddling it — centering the label on the line's y (the previous
    // behaviour) let the dashes strike through the digits (fix round 2;
    // compare mockup fragments "0"/"0c", where the label sits clear above
    // the line, left-aligned).
    Text {
        visible: !isNaN(root.warning) && root.warning >= root.yMin && root.warning <= root.yMax
        text: Math.round(root.warning)
        x: 4
        y: Math.max(0, Math.min(root.height - height, root.yForValue(root.warning) - height - 2))
        font.family: Theme.fontDigitsBold
        font.pixelSize: 13
        color: Theme.slateHi
    }
    Text {
        visible: !isNaN(root.alarm) && root.alarm >= root.yMin && root.alarm <= root.yMax
        text: Math.round(root.alarm)
        x: 4
        y: Math.max(0, Math.min(root.height - height, root.yForValue(root.alarm) - height - 2))
        font.family: Theme.fontDigitsBold
        font.pixelSize: 13
        color: Theme.slateHi
    }
    Text {
        visible: root.showFloor
        text: Math.round(root.yMin)
        x: 4
        y: Math.max(0, root.height - height)
        font.family: Theme.fontDigitsBold
        font.pixelSize: 13
        color: Theme.slateHi
    }
    // "próg za ≈N min" caption next to the projected threshold crossing
    Text {
        readonly property real etaSecs: root.projectionMinutes * 60
        visible: !isNaN(root.projectionMinutes) && root.futureSecs > 0 && etaSecs >= 0 && etaSecs <= root.futureSecs
        text: "próg za ≈" + Math.round(root.projectionMinutes) + " min"
        readonly property real targetY: !isNaN(root.warning) ? root.warning : root.alarm
        x: Math.max(0, Math.min(root.width - width, root.xForOffset(etaSecs) - width))
        y: Math.max(0, root.yForValue(targetY) - height - 4)
        font.family: Theme.fontText
        font.pixelSize: 12
        color: root.lineColor
    }
}
