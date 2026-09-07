pragma Singleton
import QtQuick 6.8
QtObject {
    // NOTE on the guards below: on this Qt6.8/PySide6 build, a QML-singleton
    // JS function calling straight into the `dashboard` context property
    // during the document's first binding pass can hit a transient window
    // where `dashboard` reads back as null, or as an object whose slots
    // aren't callable yet (`TypeError: ... is not a function`) — the same
    // family of startup race documented in tools/render_console.py's module
    // docstring, but reachable here (unlike plain per-file objects) because
    // singleton property bindings are evaluated very early. It is transient
    // and self-heals within the first couple of ticks, so every access below
    // is guarded (never throws) and nothing is cached on a failed attempt —
    // the next `tick`-driven re-evaluation retries. See task-1-report.md.
    id: feed
    property var valuesByKey: ({}); property var values: []; property var avail: []; property int tick: 0
    property var _thr: ({}); property var _stats: ({}); property var _statsTs: ({})
    property Timer timer: Timer { interval: 100; running: true; repeat: true
        onTriggered: {
            if (dashboard) {
                if (typeof dashboard.sensorValuesByKey === "function") feed.valuesByKey = dashboard.sensorValuesByKey()
                if (typeof dashboard.getSensorValues === "function") feed.values = dashboard.getSensorValues()
                if (typeof dashboard.getSensorAvailable === "function") feed.avail = dashboard.getSensorAvailable()
            }
            feed.tick++
        } }
    property Connections conn: Connections { target: dashboard; function onSensorListChanged() { feed._thr = ({}) } }
    function value(key) { var v = valuesByKey[key]; return (v === undefined || v === null) ? undefined : Number(v) }
    function threshold(key) {
        if (_thr[key] === undefined) {
            if (!dashboard || typeof dashboard.thresholdFor !== "function") return null
            var t = dashboard.thresholdFor(key); _thr[key] = (t && t.label !== undefined) ? t : null
        }
        return _thr[key]
    }
    function stats(key, secs) {
        var now = Date.now()
        if (!_statsTs[key] || now - _statsTs[key] > 1000) {
            if (!dashboard || typeof dashboard.channelStats !== "function") return _stats[key]
            _stats[key] = dashboard.channelStats(key, secs); _statsTs[key] = now
        }
        return _stats[key]
    }
    function state(key) { var v = value(key), t = threshold(key); if (v === undefined || !t) return "calm"
        var lo = t.direction === "low"
        if (t.alarm !== null && t.alarm !== undefined && (lo ? v <= t.alarm : v >= t.alarm)) return "alarm"
        if (t.alarmHi !== null && t.alarmHi !== undefined && v >= t.alarmHi) return "alarm"
        if (t.warning !== null && t.warning !== undefined && (lo ? v <= t.warning : v >= t.warning)) return "warn"
        if (t.warningHi !== null && t.warningHi !== undefined && v >= t.warningHi) return "warn"
        return "calm" }
    function label(key) { var t = threshold(key); return t ? t.label : key }
    function unit(key) { var t = threshold(key); return t ? t.unit : "" }
    function fmt(v, unit) { if (v === undefined) return "—"
        // Per-unit precision (task-4-brief.md carried item 1 — kept in sync
        // with backend/verdict.py::format_value): V/bar/λ always render at a
        // fixed decimal count regardless of magnitude (a 13.9V reading must
        // never round to "14 V"); % is signed with 0 decimals; everything
        // else gets 1 decimal below 10, 0 at/above 10.
        if (unit === "V") return v.toFixed(1)
        if (unit === "bar") return v.toFixed(2)
        if (unit === "λ") return v.toFixed(2)
        if (unit === "%") return (v >= 0 ? "+" : "") + v.toFixed(0)
        if (Math.abs(v) < 10) return v.toFixed(1)
        return v.toFixed(0) }
}
