"""
Ports: the narrow contracts through which the menu screens reach the parts
of the app that predate them (the gauge dash and its driver profiles/layouts,
the channel limits). Screens depend on these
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
        """An alarm is waiting for OK/Cancel, or an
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


class NightPort(Protocol):
    """Night mode: the whole screen dimmed for driving in the dark."""
    def is_on(self) -> bool: ...
    def set(self, on: bool) -> None: ...


@dataclass(frozen=True)
class AppOption:
    """One launch option as Ustawienia › Opcje aplikacji shows it
    (backend/app/options.py)."""
    key: str                                  # the environment variable, e.g. "KAFKA_ENABLED"
    label: str
    choices: tuple[tuple[str, str], ...]      # (value, text); ("0", "1") is a switch
    value: str                                # what the next start uses
    value_text: str
    pending: bool                             # differs from what this run uses
    locked: bool = False                      # the environment sets it (.env, a launcher flag): it wins

    @property
    def is_switch(self) -> bool:
        return [v for v, _ in self.choices] == ["0", "1"]


class OptionsPort(Protocol):
    def options(self) -> list[AppOption]: ...

    def set(self, key: str, value: str) -> None:
        """Save a value for the next start. OSError when it can't be saved."""

    def restart(self) -> None:
        """Restart the app; it starts with the saved values."""


class StatusProvider(Protocol):
    def status(self) -> dict:
        """{"car": str, "gpsFix": bool, "gpsSats": int, "obd": bool, "alarm": str,
        "sources": {source type: delivering now}} — "obd": any of the car's own
        sources delivering; the GPS fields only while the GPS source delivers."""


@dataclass(frozen=True)
class ServerRaceState:
    """The race on Chronoracer as the car last heard of it from Relay."""
    busy: str = ""                     # "" | "status" | "start": a request is on its way
    known: bool = False                # Relay has answered at least once
    race_id: str = ""                  # the active race; "" = none
    phase: str = ""                    # Relay's phase of it: starting, failed, applied, stopping, exporting, destroying
    ready: bool = False                # applied and Core answers: the car's data has somewhere to go
    error: str = ""                    # why the last status request failed, for the driver; "" = it did not
    start_error: str = ""              # why the last start was not accepted; "" = it was, or none was asked
    detail: str = ""                   # Relay's last error for the race


class ServerRacePort(Protocol):
    """Starting the race on Chronoracer from the car. Requests run in the
    background; state() is how a screen learns what came of them."""

    def state(self) -> ServerRaceState: ...
    def refresh(self) -> None:
        """Ask Relay for the status (nothing happens while a request is on its way)."""
    def plan(self) -> tuple[str, str]:
        """(race id, driver id) a start would send now."""
    def start(self, race_id: str, driver_id: str) -> None:
        """Ask Relay to start that race (nothing happens while a request is on its way)."""
