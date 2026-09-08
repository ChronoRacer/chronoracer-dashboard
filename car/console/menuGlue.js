.pragma library

// Shared ModuleMenu report_ui plumbing (task-8-brief.md fix round 1). Every
// module still owns its own configKind-specific entry-building/mode logic
// (single: full sensor-candidate browse; multi4/multi6/pair: two-level
// cell/pick; none: empty) — this factors out the one piece that's
// byte-identical everywhere: turning a `menu.keys` entry into report_ui's
// display text, and building/sending the report_ui payload itself.
//
// A `menu.keys` entry is `{key, name, unit}` for a real SensorFeed-backed
// channel, or `{key, name, value}` for a synthetic row with no sensor key at
// all (Nadzor's "okno" window-picker row) — `value` present overrides the
// SensorFeed lookup entirely.

function entryDead(sensorFeed, entry) {
    if (entry.value !== undefined) return false
    return sensorFeed.value(entry.key) === undefined
}

function entryValueText(sensorFeed, entry) {
    if (entry.value !== undefined) return entry.value
    var v = sensorFeed.value(entry.key)
    return v === undefined ? "brak czujnika" : (sensorFeed.fmt(v, entry.unit) + entry.unit)
}

// `extra` (optional): additional report_ui fields — multi/pair modules pass
// `{mode: "cells"|"pick", cell: N}` so the pit-wall mirror can render both
// menu levels; single/none modules pass nothing.
function reportMenu(dashboard, sensorFeed, sectionIndex, menu, style, extra) {
    if (!menu) { dashboard.report_ui("slot" + sectionIndex, null); return }
    var items = menu.keys.map(function (e) {
        return { name: e.name, value: entryValueText(sensorFeed, e) }
    })
    var payload = { kind: "list", title: menu.title, items: items, index: menu.cursor, style: style }
    if (extra) for (var k in extra) payload[k] = extra[k]
    dashboard.report_ui("slot" + sectionIndex, payload)
}

function closeReport(dashboard, sectionIndex) {
    dashboard.report_ui("slot" + sectionIndex, null)
}
