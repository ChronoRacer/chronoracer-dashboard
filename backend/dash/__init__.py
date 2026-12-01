"""
The gauge screen (frontend/dash/): what it shows and the rules behind it.

  sensor_alarms.py      SensorAlarms — the alarms raised from the readings
  driver_manager.py     DriverManager — driver profiles and their gauge layouts
  modules.py            the registry of modules a slot can hold
  operator_messages.py  MessageBoard — the rules of the operator's flags and messages
  ui_settings.py        night mode, kept between runs (ui_settings.json)
  fonts.py              loads the fonts in assets/fonts
  viewmodels/           the Qt objects QML reads: dash, alarms, gps, connectivity,
                        operatorMessages, timing

See docs/architecture.md.
"""
