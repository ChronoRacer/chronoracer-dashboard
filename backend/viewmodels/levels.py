"""The driver dash's navigation levels (the dash's button handling)."""

# Dashboard navigation levels (single source of truth — used by handle_button
# and the open_*/close_* overlay helpers). Kept in sync with the QML modules,
# which still compare against these numeric values.
LEVEL_NORMAL          = 1   # live dashboard, no menu
LEVEL_SECTION         = 2   # choosing a section / cycling its sensor
LEVEL_GAUGE_MENU      = 3   # a slot's module menu is open
