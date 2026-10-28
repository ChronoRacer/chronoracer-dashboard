"""
Adapters from the menu's ports (backend/app/ports.py) to the parts of the
app that predate the menu: DashViewModel (the gauge dash, its driver
profiles and layouts), AlertsViewModel (alarms, the driver's messages), the
channel registry and the control center.

They are thin on purpose: every change still goes through the same code the
old screens used (DashViewModel slots, the "limit" control with its local/remote
policy), so the pit-wall mirror and the QML stay in sync.
"""
from typing import Optional

from backend.app.ports import ChannelLimit, LayoutInfo
from backend.dash.driver_manager import MAX_CONFIGS
from backend.dash.modules import module_by_id

# The pit-wall messages the driver can send.
MESSAGE_PRESETS = ("Fuel low box soon", "Box full", "Driver change", "Box for fuel", "Problem", "Update")


class DashboardDashPort:
    """DashPort over DashViewModel; whether an alarm is waiting for its OK
    is AlertsViewModel's."""

    def __init__(self, dash, alerts):
        self._d = dash
        self._a = alerts

    def send(self, action: str) -> None:
        self._d.input_action(action)

    def ack_pending(self) -> bool:
        return self._a.ack_pending()

    def set_editable(self, editable: bool) -> None:
        self._d.set_editable(editable)

    def level(self) -> str:
        return self._d.level_name()

    def open_layout(self, index: int) -> None:
        self._d.loadConfig(index)

    def save_layout(self) -> None:
        self._d.saveCurrentConfig()


class DriverProfilesPort:
    """ProfilesPort: driver profiles through the DashViewModel slots the old menu used."""

    def __init__(self, dash, driver_manager):
        self._d = dash
        self._dm = driver_manager

    def profiles(self) -> list[str]:
        return list(self._dm.get_profiles())

    def active(self) -> str:
        return self._dm.active_driver

    def activate(self, name: str) -> None:
        self._d.switch_profile(name)

    def create(self, name: str) -> Optional[str]:
        if name in self._dm.get_profiles():
            return "Profil o tej nazwie już istnieje"
        self._d.create_profile(name)
        return None if name in self._dm.get_profiles() else "Nie udało się utworzyć profilu"

    def delete(self, name: str) -> Optional[str]:
        if name == self._dm.active_driver:
            return "Nie można usunąć aktywnego profilu"
        if name == "Default":
            return "Profilu Default nie można usunąć"
        self._d.delete_profile(name)
        return "Nie udało się usunąć profilu" if name in self._dm.get_profiles() else None


def _module_label(slot: dict) -> str:
    try:
        return module_by_id(slot.get("module", 1))["label"]
    except (KeyError, TypeError, ValueError):
        return "?"


class DriverLayoutsPort:
    """LayoutsPort: the active driver's layouts (driver_profiles.json configs)."""

    def __init__(self, dash, driver_manager):
        self._d = dash
        self._dm = driver_manager

    def layouts(self) -> list[LayoutInfo]:
        return [LayoutInfo(c.get("name") or f"Układ {i + 1}",
                           tuple(_module_label(s) for s in c.get("slots", [])[:3]))
                for i, c in enumerate(self._dm.get_configs())]

    def active_index(self) -> int:
        return self._dm.get_active_config_idx()

    def _name_taken(self, name: str, skip: int = -1) -> bool:
        return any(i != skip and (c.get("name") or "").casefold() == name.casefold()
                   for i, c in enumerate(self._dm.get_configs()))

    def add(self, name: str) -> Optional[str]:
        if len(self._dm.get_configs()) >= MAX_CONFIGS:
            return f"Najwyżej {MAX_CONFIGS} układów"
        if self._name_taken(name):
            return "Układ o tej nazwie już istnieje"
        if not self._dm.add_config(None, name, self._dm.get_slot_configs()):
            return "Nie udało się dodać układu"
        self._d.loadConfig(len(self._dm.get_configs()) - 1)
        return None

    def rename(self, index: int, name: str) -> Optional[str]:
        if self._name_taken(name, skip=index):
            return "Układ o tej nazwie już istnieje"
        if not self._dm.rename_config(None, index, name):
            return "Nie udało się zmienić nazwy"
        self._d.configsChanged.emit()
        return None

    def delete(self, index: int) -> Optional[str]:
        if len(self._dm.get_configs()) <= 1:
            return "To jedyny układ — nie można go usunąć"
        if not self._dm.delete_config(None, index):
            return "Nie udało się usunąć układu"
        self._d.loadConfig(self._dm.get_active_config_idx())
        return None


class RegistryLimitsPort:
    """LimitsPort: thresholds of this car's channels; changes go through the
    "limit" control, so the controls policy (local/remote) still applies."""

    def __init__(self, registry, controls):
        self._registry = registry
        self._controls = controls

    def channels(self) -> list[ChannelLimit]:
        out = []
        for e in self._registry.entries():
            lo = e.get("min") if e.get("min") is not None else 0.0
            hi = e.get("max") if e.get("max") is not None else max(100.0, lo + 100.0)
            out.append(ChannelLimit(e["key"], e.get("label") or e["key"], e.get("unit") or "",
                                    e.get("warning"), e.get("alarm"), float(lo), float(hi),
                                    e.get("alarmDirection") or "high"))
        return out

    def apply(self, key: str, warning: Optional[float], alarm: Optional[float]) -> Optional[str]:
        entry = self._registry.entry(key)
        if entry is None:
            return "Nieznany kanał"
        if warning is not None and alarm is not None:
            high = (entry.get("alarmDirection") or "high") == "high"
            if (high and warning >= alarm) or (not high and warning <= alarm):
                return ("Ostrzeżenie musi być niżej niż alarm" if high
                        else "Ostrzeżenie musi być wyżej niż alarm")
        result = self._controls.apply("limit", {"key": key, "warning": warning, "alarm": alarm},
                                      source="local")
        if not result.ok:
            return {"not_allowed": "Zmiana progów jest zablokowana w ustawieniach sterowania"
                    }.get(result.reason, f"Nie zapisano ({result.reason})")
        return None


class DashboardNightPort:
    """NightPort over DashViewModel.nightMode (persisted in ui_settings.json)."""

    def __init__(self, dash):
        self._d = dash

    def is_on(self) -> bool:
        return bool(self._d.nightMode)

    def set(self, on: bool) -> None:
        self._d.set_night(bool(on))


class DashboardMessagesPort:
    """MessagesPort: driver → pit-wall messages."""

    def __init__(self, alerts, presets=MESSAGE_PRESETS):
        self._a = alerts
        self._presets = list(presets)

    def presets(self) -> list[str]:
        return list(self._presets)

    def send(self, text: str) -> None:
        self._a.post_driver_message(text)
