import QtQuick 6.8
import console 1.0
Item {
    id: band
    property real value: NaN; property var thr: null; property var drift: null; property real target: NaN
    property bool dense: false; property string stateOverride: ""
    readonly property real lo: thr && thr.min !== null ? thr.min : 0
    readonly property real hi: thr && thr.max !== null ? thr.max : 100
    readonly property real span: Math.max(hi - lo, 1e-9)
    function pct(v) { return Math.max(0, Math.min(1, (v - lo) / span)) }
    // Unclamped fraction, for the gate-visibility check below — pct() above
    // clamps to [0,1] for drawing position, which used to leave an
    // out-of-range gate parked (visibly wrong) at the track edge instead of
    // omitting it (design rule, carried from Task 8's pit-wall mirror,
    // which already omits).
    function rawPct(v) { return (v - lo) / span }
    readonly property string st: stateOverride !== "" ? stateOverride : (thr ? _state() : "calm")
    function _state() {
        if (isNaN(band.value) || !band.thr) return "calm"
        var t = band.thr, v = band.value
        var isLo = t.direction === "low"
        if (t.alarm !== null && t.alarm !== undefined && (isLo ? v <= t.alarm : v >= t.alarm)) return "alarm"
        if (t.alarmHi !== null && t.alarmHi !== undefined && v >= t.alarmHi) return "alarm"
        if (t.warning !== null && t.warning !== undefined && (isLo ? v <= t.warning : v >= t.warning)) return "warn"
        if (t.warningHi !== null && t.warningHi !== undefined && v >= t.warningHi) return "warn"
        return "calm"
    }
    implicitHeight: dense ? 12 : 19
    readonly property int barH: dense ? 9 : 10
    Rectangle { id: track; x: 0; width: parent.width; height: band.barH; anchors.bottom: parent.bottom; color: Theme.track }
    Rectangle { anchors.bottom: parent.bottom; height: band.barH; x: 0; width: isNaN(band.value) ? 0 : band.pct(band.value) * parent.width
        color: band.st === "alarm" ? Theme.redline : band.st === "warn" ? Theme.amber : Theme.fillCalm }
    Repeater { model: [["warning", Theme.amber], ["alarm", Theme.redline], ["warningHi", Theme.amber], ["alarmHi", Theme.redline]]
        delegate: Rectangle { required property var modelData
            readonly property bool defined: band.thr && band.thr[modelData[0]] !== null && band.thr[modelData[0]] !== undefined
            // Omit (not clamp-to-edge) a gate whose threshold sits outside
            // the track's [min,max] span — a gate parked at 0 or width
            // reads as a real threshold at the track's edge, which it
            // isn't.
            visible: defined && band.rawPct(band.thr[modelData[0]]) >= 0 && band.rawPct(band.thr[modelData[0]]) <= 1
            x: visible ? band.pct(band.thr[modelData[0]]) * band.width - 1 : 0; width: 2
            height: band.barH + 4; anchors.bottom: parent.bottom; anchors.bottomMargin: -2; color: modelData[1] } }
    Canvas { visible: !isNaN(band.target); width: 8; height: 5; x: band.pct(band.target) * band.width - 4; anchors.bottom: track.top; anchors.bottomMargin: 1
        onPaint: { var c = getContext("2d"); c.clearRect(0,0,8,5); c.fillStyle = Theme.bone; c.beginPath(); c.moveTo(0,0); c.lineTo(8,0); c.lineTo(4,5); c.closePath(); c.fill() } }
    Item { visible: !band.dense && band.drift && Math.abs(band.drift.to - band.drift.from) >= 0.04 * band.span
        // xa/xb are read even while the Item is invisible (a QML property
        // binding isn't gated by `visible`), so they must tolerate
        // `band.drift === null` on their own rather than relying on the
        // sibling `visible` binding to have short-circuited first.
        readonly property real xa: band.drift ? band.pct(Math.min(band.drift.from, band.drift.to)) * band.width : 0
        readonly property real xb: band.drift ? band.pct(Math.max(band.drift.from, band.drift.to)) * band.width : 0
        readonly property bool rose: band.drift && band.drift.to > band.drift.from
        readonly property color c: band.st === "alarm" ? Theme.redline : band.st === "warn" ? Theme.amber : Theme.driftCalm
        Rectangle { x: parent.xa; y: 5; width: parent.xb - parent.xa; height: 2; color: parent.c }
        Rectangle { x: parent.rose ? parent.xa : parent.xb - 2; y: 0; width: 2; height: 7; color: parent.c } }
}
