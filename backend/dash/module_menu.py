"""
The three-level module menu (style → position → channel) as pure rules,
shared by every slot module: DashViewModel exposes menu_action() to QML and
decides with gauge_menu_should_close() whether a press ends the flow. Unit
tested without Qt in tests/test_navigation.py.
"""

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

