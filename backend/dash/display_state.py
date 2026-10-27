"""display_state.py — assembles the full driver-dash snapshot published on
event/display_state (for a pit-wall mirror). Pulled out of
DashViewModel._build_display_state so it can be unit tested without a QML engine.

The legacy keys (driver/configIndex/.../availableConfigs) are the original
pit-wall-mirror contract, unchanged. The Konsola fields (mode/view/verdict/
takeover/night/cycleOrder/moduleRegistry) were added for the console UI,
now retired (in git history: commit f5b3be8, archive/console/); a mirror
of it would render from them
without a second round-trip.
"""

from backend.dash.modules import module_by_id


def build_display_state(*, driver, config_index, config_name, level, selected_section, seq, ts, gauge_menu, ui,
                         slots, available_profiles, available_configs, view, verdict, takeover, night,
                         module_registry, cycle_order) -> dict:
    """Full snapshot of what the driver dash is currently showing, so the
    server can reconstruct the layout exactly: active driver, active config,
    navigation level, and each slot's module + sensor selection."""
    out_slots = []
    panels = []        # module index per panel, [left, middle, right]
    panel_names = []   # module basename per panel
    panel_sensors = [] # selected sensor(s) per panel (str | list | None)
    for i, s in enumerate(slots):
        midx = s.get("module", 1)
        try:
            mname = module_by_id(midx)["name"]
        except KeyError:
            mname = str(midx)
        cfg = s.get("config", {}) or {}
        # Single-sensor modules expose sensorKey; multi-sensor modules
        # (SixData, FourGauges) expose a sensors[] list; others have none.
        if cfg.get("sensorKey"):
            sensor = cfg["sensorKey"]
        elif cfg.get("sensors"):
            sensor = cfg["sensors"]
        elif cfg.get("sensorKeyA") or cfg.get("sensorKeyB"):
            sensor = [cfg.get("sensorKeyA") or None, cfg.get("sensorKeyB") or None]
        else:
            sensor = None
        out_slots.append({
            "slot": i,
            "module": midx,
            "moduleName": mname,
            "config": cfg,
        })
        panels.append(midx)
        panel_names.append(mname)
        panel_sensors.append(sensor)
    return {
        "driver":          driver,
        "configIndex":     config_index,
        "configName":      config_name,
        "level":           level,
        "selectedSection": selected_section,
        "seq":             seq,   # monotonic; lets the pit wall tell "changed" from "same"
        "ts":              ts,
        "gaugeMenu":       list(gauge_menu),   # per-slot module-menu open flags
        "ui":              ui,                 # overlay / module-menu cursors (what the driver sees)
        "panels":          panels,         # [left, middle, right] module indices
        "panelNames":      panel_names,    # [left, middle, right] module names
        "panelSensors":    panel_sensors,  # [left, middle, right] sensor key(s)/None
        "slots":           out_slots,      # full per-slot detail
        "availableProfiles": list(available_profiles),  # valid profile names the server may switch to
        "availableConfigs":  list(available_configs),   # active driver's layout config names
        # ── Konsola fields ───────────────────────────────────────────────
        "mode":            "console",
        "view":            view,
        "verdict":         {"level": verdict.get("level"), "text": verdict.get("text")},
        "takeover":        takeover,   # None, or {id, kind, text, state}
        "night":           night,
        "cycleOrder":       list(cycle_order),
        "moduleRegistry":   list(module_registry),
    }
