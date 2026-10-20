"""
route_extra_command — routing for the five pit-wall commands added in Task 9
(tire_targets, fuel_per_lap, pit_target, view, night). Kept separate from the
big if/elif chain of the old uplink so it's trivially unit
testable without a network client / Qt event loop.

Each command maps `(ctype, body)` -> `(bus_topic, payload)` for
TelemetryBus.publish, or None when the command/body isn't recognised (the
caller falls back to the "unhandled command type" log line).
"""

VIEWS = ("overview", "pit", "stint", "stop", "diag")

_TIRE_KEYS = ("fl", "fr", "rl", "rr")


# ── Module menu: the three-level state machine (style → pozycja → kanał) ──
# USER RULING 2026-09-08 (progress.md), task-8-followup-brief.md. The whole
# machine lives here, in plain Python, so every transition is unit testable
# without Qt/QML: the QML modules never decide anything themselves, they ask
# `DashViewModel.menu_action()` (which is this `menu_action`) what one button
# press means and then execute the answer. That also means there is exactly
# one copy of the rules — no JS mirror to drift out of sync.
MENU_LEVEL_STYLE = 1      # ◀ ▶ cycle style live, OK confirms
MENU_LEVEL_POSITION = 2   # ▲ ▼ over the module's positions, OK enters level 3
MENU_LEVEL_CHANNEL = 3    # ▲ ▼ over the sensor candidates, OK assigns

# Every answer `menu_action()` can give. The QML side switches on these
# strings; anything it doesn't recognise it must treat as "ignore".
MENU_ACTIONS = (
    "ignore",           # button does nothing at this level
    "style_prev",       # ◀ at level 1
    "style_next",       # ▶ at level 1
    "cursor_prev",      # ▲ at level 2/3
    "cursor_next",      # ▼ at level 2/3
    "enter_positions",  # OK at level 1 → level 2
    "enter_channel",    # OK at level 2 on a channel row → level 3
    "cycle_value",      # OK at level 2 on a value row (Nadzór's "okno")
    "apply_channel",    # OK at level 3 → assign + back to level 2
    "back_style",       # Cancel at level 2 → level 1
    "back_positions",   # Cancel at level 3 → level 2
    "close_save",       # Cancel at the first shown level, or OK when the
                        # module has nothing deeper (Opony/Wyścig)
)


def module_menu_available(style_count: int, has_positions: bool) -> bool:
    """Whether a module has a menu at all. A single style and no positions
    means there is nothing to configure, and opening a card that says so
    costs the driver the live reading underneath it (Opony's four pressures,
    Wyścig's race data) for no gain — so OK on such a slot opens nothing
    and the module stays on screen (ruling 2026-09-12). Only zero-vs-nonzero
    positions matters here, which no style change can alter (see
    backend.dash.modules.CONFIG_KIND_POSITIONS)."""
    return style_count > 1 or has_positions


def menu_first_level(style_count: int) -> int:
    """Which level the menu opens on. Level 1 (style) is skipped entirely
    for a module with a single style — there is nothing to choose — so such
    a module opens straight on level 2 (its positions)."""
    return MENU_LEVEL_STYLE if style_count > 1 else MENU_LEVEL_POSITION


def menu_action(level: int, button: str, style_count: int, position_count: int,
                cursor_cycles: bool = False) -> str:
    """What one button press means inside the module menu.

    `level` is the level currently on screen, `style_count`/`position_count`
    the active module's own counts (`position_count == 0` for Opony/Wyścig,
    which have no channels at all), `cursor_cycles` whether the level-2 row
    under the cursor is a value row that OK cycles in place instead of a
    channel row that OK opens level 3 for (Nadzór's "okno": 5/20/60 min).

    Cancel always steps back exactly one level, except on the first shown
    level (`menu_first_level`), where it closes the menu and saves.
    """
    first = menu_first_level(style_count)

    if level <= MENU_LEVEL_STYLE:
        if button == "Left":
            return "style_prev"
        if button == "Right":
            return "style_next"
        if button == "OK":
            # Style confirmed. A module with no positions has nothing
            # deeper to show, so this is where its menu ends.
            return "enter_positions" if position_count > 0 else "close_save"
        if button == "Cancel":
            return "close_save"
        return "ignore"

    if level == MENU_LEVEL_POSITION:
        if button == "Up":
            return "cursor_prev"
        if button == "Down":
            return "cursor_next"
        if button == "OK":
            if position_count == 0:
                return "close_save"
            return "cycle_value" if cursor_cycles else "enter_channel"
        if button == "Cancel":
            return "close_save" if level <= first else "back_style"
        return "ignore"

    if button == "Up":
        return "cursor_prev"
    if button == "Down":
        return "cursor_next"
    if button == "OK":
        return "apply_channel"
    if button == "Cancel":
        return "back_positions"
    return "ignore"


def gauge_menu_should_close(button: str, level: int, first_level: int,
                            has_positions: bool) -> bool:
    """LEVEL_GAUGE_MENU's OK/Cancel policy — whether *Python* takes the menu
    down on this press. Pulled out of main.handle_button so it is unit
    testable without Qt; `level` is the menu level as it was *before* the
    press was dispatched to QML (main.handle_button snapshots it, exactly
    the way it snapshots `dashboardLevel` itself, because the module changes
    its level synchronously inside the same `buttonPressed` emit).

    The module owns every other transition; the only two presses that end
    the whole flow are Cancel on the first shown level and OK on a module
    with nothing deeper than that level (Opony/Wyścig). Kept consistent with
    `menu_action()` above by construction — both derive "am I at the first
    level" from `menu_first_level()`."""
    if button == "Cancel":
        return level <= first_level
    if button == "OK":
        return not has_positions and level <= MENU_LEVEL_POSITION
    return False


def menu_payload(mode: str, title: str, items, index: int, style: int,
                 style_count: int, cell: int = -1, hint: str = "") -> dict:
    """Build one `report_ui("slot" + i, …)` module-menu payload — the fixed
    contract the pit-wall mirror renders (task-8-followup-brief.md
    "Kontrakt report_ui"). Kept in Python, and fed by
    `DashViewModel.report_menu()`, so the contract itself is covered by pytest
    rather than living only inside QML/JS.

    `mode` ∈ "style" | "positions" | "pick". `items` is a list of
    `{name, value}` (the caller resolves live values/labels — only QML can).

    Contract rulings the mirror is built against (2026-09-11/12), enforced
    here rather than trusted to each caller:

    * `index` is the cursor, on every level and in every mode, and it is
      0-based: it addresses a row of `items`, so that is the row to mark.
      Nothing else ever means the cursor.
    * `cell` is 0-based too, and means different things in the two modes
      that carry it. On "positions" it is *the same value as* `index` — the
      position the cursor is on — and is derived below rather than taken
      from the caller, so the two can never disagree. On "pick" it is the
      position the choice is *for*, which is deliberately not the cursor
      (that is `index`, somewhere in the candidate list); it is the
      caller's, and the title names the same position in words. `cell` is
      omitted entirely for "style".
    * on "style", `index` is the 0-based cursor over the styles while
      `style` stays the 1-based number of the style now live (it feeds the
      "n / N" counter), so `style == index + 1` holds at every moment —
      browsing with ◀ ▶ changes the style itself, live.
    * `hint` is the keymap line for the level on screen, generated by the
      card that shows it (ModuleMenu.hintText) and passed straight through.
      It is not derivable from the fields above — it depends on the row
      under the cursor and on whether this level is the first one shown —
      so it travels as text rather than being reconstructed anywhere.
    """
    if mode not in ("style", "positions", "pick"):
        raise ValueError(f"unknown module-menu mode: {mode!r}")
    rows = [{"name": str(it.get("name", "")), "value": str(it.get("value", ""))}
            for it in (items or [])]
    # Clamp here rather than trusting the caller: `index` addresses a row of
    # `items`, the mirror marks the row at `cell ?? index`, and on
    # "positions" `cell` is derived from `index` below — an out-of-range
    # index would put the mirror's marker nowhere and (worse) hand a
    # nonexistent position back as `cell`.
    index = min(max(int(index), 0), max(len(rows) - 1, 0))
    payload = {
        "kind": "list",
        "mode": mode,
        "title": title,
        "items": rows,
        "index": index,
        "style": int(style),
        "styleCount": int(style_count),
        "hint": str(hint),
    }
    assert not rows or 0 <= payload["index"] < len(rows)
    if mode == "positions":
        payload["cell"] = payload["index"]
    elif mode == "pick":
        payload["cell"] = int(cell)
    return payload


def takeover_ok_consumes(level: int, has_flag_overlay: bool, takeover_pending: bool,
                          blocking_levels) -> bool:
    """Whether OK/Cancel should be consumed by DashViewModel's
    "ack a still-pending takeover whose OverlayManager entry already
    auto-expired" fallback (task-9 fix round 2), pulled out of
    `AlertsViewModel.consume_button` (formerly `Dashboard.handle_button`) so it's unit testable without Qt.

    Only True when the takeover is actually the *visible top layer*: no
    flag overlay already up (that's handled by a separate branch before
    this one ever runs — belt-and-suspenders here), an inbox entry is
    actually `pending`, and `level` isn't one of `blocking_levels` — the
    caller passes every level where something else already owns the
    driver's attention and would otherwise have its first OK/Cancel
    silently swallowed: LEVEL_SECTION, LEVEL_GAUGE_MENU, and every legacy
    overlay level (Settings/sensor list/driver profile/driver messages/GPS
    map — those Loaders paint *above* Takeover as of fix round 1's z-order
    fix, so a driver in one of them can't even see why their press did
    nothing)."""
    if has_flag_overlay or not takeover_pending:
        return False
    return level not in blocking_levels


def next_view(current: str, button: str) -> str:
    """Console view navigation (archived UI): `Left`/`Right` step through `VIEWS` without
    wrapping at either end; every other button leaves `current` unchanged.
    An unrecognised `current` (shouldn't happen in practice) resets to the
    first view rather than raising."""
    if current not in VIEWS:
        return VIEWS[0]
    idx = VIEWS.index(current)
    if button == "Right":
        return VIEWS[min(idx + 1, len(VIEWS) - 1)]
    if button == "Left":
        return VIEWS[max(idx - 1, 0)]
    return current


_TRUE_STRINGS = {"1", "true", "on", "yes"}
_FALSE_STRINGS = {"0", "false", "off", "no"}


def _to_float(val):
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _to_bool(val):
    if isinstance(val, str):
        s = val.strip().lower()
        if s in _TRUE_STRINGS:
            return True
        if s in _FALSE_STRINGS:
            return False
        return None
    return bool(val)


def route_extra_command(ctype: str, body) -> "tuple[str, dict] | None":
    ctype = (ctype or "").lower()

    if ctype == "tire_targets":
        if not isinstance(body, dict):
            return None
        payload = {}
        for k in _TIRE_KEYS:
            if k in body:
                v = _to_float(body[k])
                if v is not None:
                    payload[k] = v
        if not payload:
            return None
        return ("event/tire_targets", payload)

    if ctype == "fuel_per_lap":
        if isinstance(body, dict):
            body = body.get("pct", body)
        pct = _to_float(body)
        if pct is None:
            return None
        return ("event/fuel_per_lap", {"pct": pct})

    if ctype == "pit_target":
        if isinstance(body, dict):
            body = body.get("seconds", body)
        secs = _to_float(body)
        if secs is None:
            return None
        return ("event/pit_target", {"seconds": secs})

    if ctype == "view":
        if isinstance(body, dict):
            body = body.get("view", body)
        view = str(body).strip().lower()
        if view not in VIEWS:
            return None
        return ("event/set_view", {"view": view})

    if ctype == "night":
        if isinstance(body, dict):
            body = body.get("night", body)
        night = _to_bool(body)
        if night is None:
            return None
        return ("event/night", {"night": night})

    return None
