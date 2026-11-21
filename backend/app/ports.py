"""
Ports: the narrow contracts through which the menu screens reach the parts
of the app that predate them (the gauge dash and its driver profiles/layouts,
the channel limits, the pit-wall messages). Screens depend on these
Protocols only; backend/app/dashboard_ports.py adapts the existing
DashViewModel to them, and tests use small fakes.
"""
from dataclasses import dataclass
from typing import Optional, Protocol


class DashPort(Protocol):
    """The gauge dash as a mode or the layout editor needs it."""

    def send(self, action: str) -> None:
        """One dash action (layout switch "Up"/"Down"/"config:…", or a dash
        button) — exactly as a press on the plain dash."""

    def ack_pending(self) -> bool:
        """An alarm, flag or pit message is waiting for OK/Cancel, or an
        operator's message covers the gauges and OK/Cancel would hide it."""

    def set_editable(self, editable: bool) -> None:
        """Whether OK may start editing a slot (only in the layout editor)."""

    def level(self) -> str:
        """"rest" (plain layout), "section" (a slot selected) or "module" (a
        module's menu open)."""

    def open_layout(self, index: int) -> None: ...
    def save_layout(self) -> None: ...


class ProfilesPort(Protocol):
    def profiles(self) -> list[str]: ...
    def active(self) -> str: ...
    def activate(self, name: str) -> None: ...
    def create(self, name: str) -> Optional[str]:
        """Create a driver profile; error text for the driver, or None."""
    def delete(self, name: str) -> Optional[str]: ...


@dataclass(frozen=True)
class LayoutInfo:
    name: str
    modules: tuple[str, ...]           # module labels of the slots, left to right


class LayoutsPort(Protocol):
    """Layouts (configs) of the active driver profile."""

    def layouts(self) -> list[LayoutInfo]: ...
    def active_index(self) -> int: ...
    def add(self, name: str) -> Optional[str]:
        """New layout = copy of the active one; it becomes active."""
    def rename(self, index: int, name: str) -> Optional[str]: ...
    def delete(self, index: int) -> Optional[str]: ...


@dataclass(frozen=True)
class ChannelLimit:
    key: str
    label: str
    unit: str
    warning: Optional[float]
    alarm: Optional[float]
    min: float
    max: float
    direction: str                     # "high" | "low" — which way is dangerous


class LimitsPort(Protocol):
    def channels(self) -> list[ChannelLimit]: ...
    def apply(self, key: str, warning: Optional[float], alarm: Optional[float]) -> Optional[str]: ...


class MessagesPort(Protocol):
    def presets(self) -> list[str]: ...
    def send(self, text: str) -> None: ...


class NightPort(Protocol):
    """Night mode: the whole screen dimmed for driving in the dark."""
    def is_on(self) -> bool: ...
    def set(self, on: bool) -> None: ...


class StatusProvider(Protocol):
    def status(self) -> dict:
        """{"car": str, "gpsFix": bool, "gpsSats": int, "obd": bool, "alarm": str,
        "sources": {source type: delivering now}} — "obd": any of the car's own
        sources delivering; the GPS fields only while the GPS source delivers."""
