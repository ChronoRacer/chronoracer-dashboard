.pragma library

// Shared ModuleMenu plumbing for the three-level module menu (style →
// pozycja → kanał; USER RULING 2026-09-08, task-8-followup-brief.md).
//
// Division of labour, deliberately:
//   * backend/commands.py owns every *decision* (which level a press moves
//     to — `menu_action`, reached from QML as `dashboard.menu_action()` —
//     and the report_ui payload's shape — `menu_payload`, reached as
//     `dashboard.report_menu()`). Both are pure Python, so every transition
//     and the pit-wall contract are covered by pytest without Qt.
//   * this file owns the *rendering* of a level: which rows, which title,
//     which cursor go onto the slot's ModuleMenu, plus telling Python where
//     the menu now is. It is byte-identical work for all seven modules.
//   * each module owns only what is genuinely its own: what its positions
//     are, what its styles are called, and what "assign this channel" means
//     for it.
//
// A row is `{key, name, unit}` for a real SensorFeed-backed channel (level
// 3, where the live reading is the useful thing), or `{name, value}` for a
// row that carries its own text: a style and its description (level 1), a
// position and the channel assigned to it (level 2), Nadzór's "okno" row
// (5 · 20 · 60 min). `value` present overrides the SensorFeed lookup.

function entryDead(sensorFeed, entry) {
    if (entry.value !== undefined) return false
    return sensorFeed.value(entry.key) === undefined
}

function entryValueText(sensorFeed, entry) {
    if (entry.value !== undefined) return entry.value
    var v = sensorFeed.value(entry.key)
    return v === undefined ? "brak czujnika" : (sensorFeed.fmt(v, entry.unit) + entry.unit)
}

function _items(sensorFeed, rows) {
    return rows.map(function (e) {
        return { name: e.name, value: entryValueText(sensorFeed, e) }
    })
}

// Render one level onto the slot's ModuleMenu and mirror it to the pit
// wall. `ctx` (built fresh by the module on every change):
//
//   dashboard, sensorFeed, sectionIndex — the usual glue
//   menu            — this slot's ModuleMenu instance
//   level           — 1 style | 2 pozycja | 3 kanał
//   firstLevel      — dashboard.menu_action's menu_first_level for this
//                     module (2 when it has a single style)
//   style, styleCount, label — the module's identity for titles/footer
//   styleRows       — [{name, value}] styles, level 1
//   positionRows    — [{key, name, value}] positions + assigned channel
//   candidateRows   — [{key, name, unit}] channel candidates, level 3
//   cursor          — the row to park on at this level
//   cell            — which position level 3 is picking a channel for
//   cursorCycles    — whether the level-2 row under the cursor is a value
//                     row OK cycles in place (Nadzór's "okno") rather than
//                     a channel row OK opens level 3 for. Both hints follow
//                     it, so it has to be re-sent on every cursor move too
//                     (syncCursor below), not just on a level change.
function showLevel(ctx) {
    var menu = ctx.menu
    if (!menu) return

    var rows, title, mode
    if (ctx.level === 1) {
        rows = ctx.styleRows
        title = "styl — " + ctx.label
        mode = "style"
    } else if (ctx.level === 2) {
        rows = ctx.positionRows
        // Opony/Wyścig have no positions at all — calling their one screen
        // "pozycje" would name something that isn't there.
        title = rows.length ? ("pozycje — " + ctx.label) : ctx.label
        mode = "positions"
    } else {
        rows = ctx.candidateRows
        // The title has to name the *position* being picked for — `cell` is
        // a bare number, so this is the mirror's only label for it.
        var pos = ctx.positionRows[ctx.cell]
        title = (pos ? pos.name : "kanał") + " — wybierz kanał"
        mode = "pick"
    }

    // Clamp first, then derive `cell` from the clamped cursor: at level 2
    // `cell` must carry exactly the same value as `index` (both 0-based),
    // which an unclamped cursor would break.
    var cursor = Math.max(0, Math.min(ctx.cursor, rows.length - 1))
    var cell = ctx.level === 1 ? -1 : (ctx.level === 2 ? cursor : ctx.cell)
    var cycles = ctx.level === 2 && !!ctx.cursorCycles
    menu.level = ctx.level
    menu.firstLevel = ctx.firstLevel
    menu.hasPositions = ctx.positionRows.length > 0
    menu.keys = rows
    menu.cursor = cursor
    menu.title = title
    menu.style = ctx.style
    menu.styleCount = ctx.styleCount
    menu.cursorCycles = cycles

    // Python still owns the one decision that ends the flow, and the rail
    // hint outside the slot has to say exactly what the card's own footer
    // says — neither has any other way to know the module's shape. See
    // backend.commands.gauge_menu_should_close / Console.qml's rail hint.
    ctx.dashboard.set_gauge_menu_level(ctx.level, ctx.firstLevel,
                                       ctx.positionRows.length > 0)
    // `menu.hintText` is read *after* the assignments above, so it is the
    // line the card is about to show — the rail and the mirror get that
    // exact string rather than recomputing it (ModuleMenu.hintText).
    ctx.dashboard.report_menu(ctx.sectionIndex, mode, title, _items(ctx.sensorFeed, rows),
                              cursor, ctx.style, ctx.styleCount, cell, menu.hintText)
}

// A ▲ ▼ move inside the level already on screen: the rows, the title and
// the level are unchanged, only the cursor moved, so this re-sends what
// depends on the cursor without rebuilding anything (level 3's cursor
// especially must survive — it is a browse, and only OK assigns).
// What *does* depend on the cursor, besides the mirror's `index`/`cell`:
// whether OK cycles a value row in place, which changes the hint line every
// consumer shows.
// `ctx`: dashboard, sensorFeed, sectionIndex, menu, cell, firstLevel,
// hasPositions, cursorCycles.
function syncCursor(ctx) {
    var menu = ctx.menu
    if (!menu) return
    var mode = menu.level === 1 ? "style" : (menu.level === 2 ? "positions" : "pick")
    var cell = menu.level === 1 ? -1 : (menu.level === 2 ? menu.cursor : ctx.cell)
    var cycles = menu.level === 2 && !!ctx.cursorCycles
    menu.cursorCycles = cycles
    ctx.dashboard.set_gauge_menu_level(menu.level, ctx.firstLevel, ctx.hasPositions)
    ctx.dashboard.report_menu(ctx.sectionIndex, mode, menu.title,
                              _items(ctx.sensorFeed, menu.keys), menu.cursor,
                              menu.style, menu.styleCount, cell, menu.hintText)
}

function closeReport(dashboard, sectionIndex) {
    dashboard.report_ui("slot" + sectionIndex, null)
}

// The candidate list every module offers at level 3: every configured
// sensor plus every OBD gauge profile, live ones first, dead/stale ones
// last (R11).
function candidates(dashboard, sensorFeed) {
    var src = dashboard.sensorList.concat(dashboard.obdGaugeProfiles())
    var entries = src.map(function (p) { return { key: p.key, name: p.displayName, unit: p.unit } })
    var live = [], dead = []
    for (var i = 0; i < entries.length; i++)
        (sensorFeed.value(entries[i].key) === undefined ? dead : live).push(entries[i])
    return live.concat(dead)
}

// Index of `key` in `rows`, 0 when it isn't there (a position whose
// assigned channel has since disappeared from the candidate list).
function indexOfKey(rows, key) {
    for (var i = 0; i < rows.length; i++) if (rows[i].key === key) return i
    return 0
}

// The module's display name, from the registry, by the module id this slot
// currently holds.
function moduleLabel(dashboard, sectionIndex, fallback) {
    var ids = dashboard.sectionModuleIds
    var mid = (ids && ids.length > sectionIndex) ? ids[sectionIndex] : 0
    var reg = dashboard.moduleRegistry
    for (var i = 0; i < reg.length; i++) if (reg[i].id === mid) return reg[i].label
    return fallback
}
