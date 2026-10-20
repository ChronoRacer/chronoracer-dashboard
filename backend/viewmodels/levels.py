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
