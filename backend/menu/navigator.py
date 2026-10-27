"""
Navigator — the stack of screens: which one gets the keys, what QML draws.

The bottom screen (the main menu) never leaves. Input goes to the screen on
top through route(). After anything that may have changed what is on screen
— a key, a tick, a push from outside — the navigator compares the new
snapshot with the last one and tells its listeners only when it differs, so
screens never have to announce their own changes.

A screen that throws on a key is logged and the driver gets an error toast;
the app keeps running.
"""
import time
import traceback
from contextlib import contextmanager
from typing import Callable, Optional

from backend.menu.router import route
from backend.menu.screen import Screen
import logging

log = logging.getLogger(__name__)

TOAST_SECS = 2.5


class Navigator:
    def __init__(self, root: Screen, clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._stack: list[Screen] = []
        self._listeners: list[Callable[[dict], None]] = []
        self._toast: Optional[tuple[str, str, float]] = None
        self._depth = 0
        self._last: Optional[dict] = None
        with self._op():
            self._enter(root)

    # ── the stack (Nav) ─────────────────────────────────────────────────────
    @property
    def top(self) -> Screen:
        return self._stack[-1]

    @property
    def screens(self) -> tuple[Screen, ...]:
        return tuple(self._stack)

    def push(self, screen: Screen) -> None:
        with self._op():
            self._enter(screen)

    def pop(self) -> None:
        with self._op():
            if len(self._stack) > 1:
                self._leave(self._stack.pop())
                self._call(self.top, "on_resume")

    def replace(self, screen: Screen) -> None:
        with self._op():
            self._leave(self._stack.pop())
            self._enter(screen)

    def pop_to_root(self) -> None:
        with self._op():
            if len(self._stack) > 1:
                while len(self._stack) > 1:
                    self._leave(self._stack.pop())
                self._call(self.top, "on_resume")

    def remove(self, screen: Screen) -> None:
        """Take `screen` off the stack wherever it is (a dialog closing itself)."""
        with self._op():
            if screen is self.top:
                self.pop()
            elif screen in self._stack[1:]:
                self._stack.remove(screen)
                self._leave(screen)

    def toast(self, text: str, level: str = "info") -> None:
        with self._op():
            self._toast = (text, level, self._clock() + TOAST_SECS)

    # ── input and time ──────────────────────────────────────────────────────
    def handle(self, action: str) -> None:
        if not self._stack:                      # after close(): the app is shutting down
            return
        with self._op():
            top = self.top
            routed = route(action, top.accepts_text)
            if routed is not None:
                self._call(top, "handle", routed)

    def tick(self, now: Optional[float] = None) -> None:
        """Time passing: the screen on top may update itself. Only a live
        screen (or a toast about to expire) is re-rendered — a static page
        isn't rebuilt four times a second for nothing."""
        if not self._stack:
            return
        now = self._clock() if now is None else now
        if not self.top.live and self._toast is None:
            self._call(self.top, "tick", now)
            return
        with self._op():
            self._call(self.top, "tick", now)
            if self._toast is not None and now >= self._toast[2]:
                self._toast = None

    def close(self) -> None:
        """App shutdown: every screen leaves, top first (a running mode ends
        its session here)."""
        with self._op():
            while self._stack:
                self._leave(self._stack.pop())

    # ── what QML draws ──────────────────────────────────────────────────────
    def snapshot(self) -> dict:
        if not self._stack:
            return {"base": None, "overlay": None, "toast": None, "depth": 0, "crumbs": []}
        base_i = len(self._stack) - 1
        while base_i > 0 and self._stack[base_i].overlay:
            base_i -= 1
        top = self.top
        toast = None
        if self._toast and self._clock() < self._toast[2]:
            toast = {"text": self._toast[0], "level": self._toast[1]}
        return {
            "base": self._render(self._stack[base_i]),
            "overlay": self._render(top) if top.overlay and top is not self._stack[base_i] else None,
            "toast": toast,
            "depth": len(self._stack),
            "crumbs": [s.title for s in self._stack[:base_i + 1] if s.title and not s.overlay],
        }

    def add_listener(self, fn: Callable[[dict], None]) -> None:
        self._listeners.append(fn)

    # ── internals ───────────────────────────────────────────────────────────
    def _enter(self, screen: Screen) -> None:
        screen.nav = self
        self._stack.append(screen)
        self._call(screen, "on_enter")

    def _leave(self, screen: Screen) -> None:
        self._call(screen, "on_leave")
        screen.nav = None

    def _call(self, screen: Screen, method: str, *args):
        try:
            return getattr(screen, method)(*args)
        except Exception as e:
            log.warning(f"[menu] {type(screen).__name__}.{method}{args!r} failed: {e}")
            traceback.print_exc()
            self._toast = ("Coś poszło nie tak — szczegóły w app.log", "error",
                           self._clock() + TOAST_SECS)
            return None

    def _render(self, screen: Screen) -> dict:
        try:
            return screen.render()
        except Exception as e:
            log.warning(f"[menu] {type(screen).__name__}.render failed: {e}")
            traceback.print_exc()
            return {"kind": "message", "title": screen.title, "hint": "ESC wróć",
                    "message": "Nie da się pokazać tego ekranu", "level": "error"}

    @contextmanager
    def _op(self):
        """Group nested stack operations (a key that pushes a screen that
        shows a toast…) into one change notification at the outermost call."""
        self._depth += 1
        try:
            yield
        finally:
            self._depth -= 1
            if self._depth == 0:
                self._notify_if_changed()

    def _notify_if_changed(self) -> None:
        snap = self.snapshot()
        if snap == self._last:
            return
        self._last = snap
        for fn in list(self._listeners):
            try:
                fn(snap)
            except Exception as e:
                log.warning(f"[menu] listener failed: {e}")
