"""
The app shell: a stack of screens written in plain Python (state + key
handling), drawn by QML from each screen's view() dict (frontend/shell/).

  screen.py     Screen, the Nav contract screens use to move around
  navigator.py  Navigator — the stack, input routing, the snapshot QML draws
  router.py     route() — which input actions a screen gets (text vs. keys)
  widgets.py    generic screens: menu, list, text entry, dialogs, value editor
  fmt.py        Polish formatting of times, distances, dates
  bridge.py     ShellBridge — the only Qt file: exposes the navigator to QML

See docs/superpowers/specs/2026-10-07-menu-glowne-design.md §5.
"""
