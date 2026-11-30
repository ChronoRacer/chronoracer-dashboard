"""
The app menu: a stack of screens written in plain Python (state + key
handling), drawn by QML from each screen's view() dict (frontend/menu/).

  screen.py     Screen, the Nav contract screens use to move around
  navigator.py  Navigator — the stack, input routing, the snapshot QML draws
  router.py     route() — which input actions a screen gets (text vs. keys)
  widgets.py    generic screens: menu, list, text entry, dialogs, value editor
  formatting.py Polish formatting of times, distances, dates
  viewmodel.py  MenuViewModel — the only Qt file: exposes the navigator to QML
  screens/      the app's own screens, built from the generic ones

See docs/architecture.md ("Menu").
"""
