"""The driver dash's navigation levels, shared by the dash (button handling)
and the alerts (whether a pending takeover is the visible top layer)."""

# Dashboard navigation levels (single source of truth — used by handle_button
# and the open_*/close_* overlay helpers). Kept in sync with the QML modules,
# which still compare against these numeric values.
LEVEL_NORMAL          = 1   # live dashboard, no menu
LEVEL_SECTION         = 2   # choosing a section / cycling its sensor
LEVEL_GAUGE_MENU      = 3   # a slot's module menu is open

# Levels where a still-pending takeover is NOT the visible top layer: the
# driver is actively navigating a slot. Only outside these does
# takeover_ok_consumes() let OK/Cancel fall to _ack_expired_takeover()
# instead of whatever's actually focused.
_TAKEOVER_BLOCKING_LEVELS = (LEVEL_SECTION, LEVEL_GAUGE_MENU)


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
