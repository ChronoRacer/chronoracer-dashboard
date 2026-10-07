"""
Screen — one page of the app shell (or a dialog drawn over one), owning its
state and its key handling.

Screens are plain Python, no Qt: QML only draws the dict a screen returns from
view(), so every screen is testable with pytest and the pit-wall mirror can
show exactly what the driver sees. A screen moves around through the Nav it is
given when pushed (push a sub-screen, pop itself, show a toast) and gets its
data from the narrow contracts handed to its constructor.
"""
from abc import ABC, abstractmethod
from typing import ClassVar, Optional, Protocol


class Nav(Protocol):
    """What a screen may do with the screen stack."""

    def push(self, screen: "Screen") -> None: ...
    def pop(self) -> None: ...
    def replace(self, screen: "Screen") -> None: ...
    def pop_to_root(self) -> None: ...
    def remove(self, screen: "Screen") -> None: ...
    def toast(self, text: str, level: str = "info") -> None: ...


class Screen(ABC):
    kind: ClassVar[str] = ""              # which QML page draws it
    overlay: ClassVar[bool] = False       # drawn above the screen below (dialogs)
    accepts_text: ClassVar[bool] = False  # gets text:* actions (a text field is active)
    live: ClassVar[bool] = False          # its view changes by itself (re-rendered on every tick)

    def __init__(self, title: str = ""):
        self.title = title
        self.nav: Optional[Nav] = None    # set by the Navigator while the screen is on the stack

    @abstractmethod
    def view(self) -> dict:
        """The page's fields for QML: only str/int/float/bool/None/list/dict."""

    def hint(self) -> str:
        """The key-hint line under the page."""
        return ""

    def handle(self, action: str) -> bool:
        """One input action (already routed); True when it did something."""
        return False

    def on_enter(self) -> None:
        """Pushed onto the stack."""

    def on_resume(self) -> None:
        """On top again after the screen above it went away."""

    def on_leave(self) -> None:
        """Taken off the stack for good."""

    def tick(self, now: float) -> None:
        """Called a few times a second while on top (live pages)."""

    def render(self) -> dict:
        """view() plus the fields every page has (kind, title, hint)."""
        page = dict(self.view())
        page.setdefault("kind", self.kind)
        page.setdefault("title", self.title)
        page.setdefault("hint", self.hint())
        return page
