"""
Making a track by driving it.

  TrackRecordScreen  start → drive one lap → stop (the trace grows on the map)
  GateEditorScreen   place the start/finish and up to four sector gates on the
                     trace with the arrows; the same editor re-places the
                     gates of a saved track on its centre line

The editor never builds the track itself: `finish(nav, start_s, offsets)`
does (a new track asks for a name first; a saved one keeps its name), and
returns an error for the driver or None.
"""
from typing import Callable, Optional

from backend.app.ports import StatusProvider
from backend.menu.screens import maps
from backend.menu import formatting
from backend.menu.screen import Nav, Screen
from backend.menu.widgets import ConfirmDialog, InfoDialog
from backend.tracks.contracts import TraceRecorder
from backend.tracks.geo import LocalProjection, cumulative_lengths, direction_at, gate_across, point_at
from backend.tracks.model import MAX_SECTOR_GATES, RecordedTrace
from backend.tracks.recorder import DEFAULT_GATE_LENGTH_M, MIN_SECTOR_SPACING_M, MIN_TRACE_M, loop_xy, trace_xy

STEPS_M = (1.0, 5.0, 25.0, 100.0)
NEXT_GATE_M = 100.0          # where the marker starts after a gate is set


class TrackRecordScreen(Screen):
    kind = "track_record"
    live = True                          # the trace grows, GPS state changes

    def __init__(self, recorder: TraceRecorder, status: StatusProvider,
                 make_editor: Callable[[RecordedTrace], Screen]):
        super().__init__("Nagraj tor")
        self._rec = recorder
        self._status = status
        self._make_editor = make_editor
        self.state = "ready"

    def view(self) -> dict:
        st = self._status.status()
        points = self._rec.snapshot(400) if self.state == "recording" else []
        if points:
            proj = LocalProjection(points[0])
            line = [proj.to_xy(p) for p in points]
            live = maps.polyline_map(line, closed=False, car=line[-1])
        else:
            live = maps.polyline_map([], closed=False)
        return {"state": self.state, "gpsFix": bool(st.get("gpsFix")), "gpsSats": int(st.get("gpsSats", 0)),
                "points": self._rec.point_count if self.state == "recording" else 0,
                "distance": formatting.distance(self._rec.distance_m if self.state == "recording" else 0.0),
                "elapsed": formatting.duration(self._rec.elapsed_s if self.state == "recording" else 0.0),
                "map": live}

    def hint(self) -> str:
        return "OK zatrzymaj · ESC przerwij" if self.state == "recording" else "OK start · ESC wróć"

    def handle(self, action: str) -> bool:
        if action == "OK":
            if self.state == "ready":
                self._rec.start()
                self.state = "recording"
            else:
                self._stop()
        elif action == "Cancel":
            if self.state == "ready":
                self.nav.pop()
            else:
                self.nav.push(ConfirmDialog("Przerwać nagrywanie?", "Nagrany ślad zostanie odrzucony.",
                                            self._abandon))
        else:
            return False
        return True

    def _stop(self) -> None:
        trace = self._rec.stop()
        self.state = "ready"
        length = trace.length_m()
        if length < MIN_TRACE_M:
            self.nav.push(InfoDialog("Za krótki przejazd",
                                     f"Nagrano {formatting.distance(length)}. Nagraj całe okrążenie "
                                     f"(co najmniej {int(MIN_TRACE_M)} m).", "error"))
            return
        self.nav.replace(self._make_editor(trace))

    def _abandon(self) -> None:
        self._rec.stop()
        self.state = "ready"
        self.nav.pop()

    def on_leave(self) -> None:
        if self._rec.recording:
            self._rec.stop()


Finish = Callable[[Nav, float, list], Optional[str]]


class GateEditorScreen(Screen):
    kind = "gate_editor"

    def __init__(self, trace: RecordedTrace, finish: Finish, gate_length_m: float = DEFAULT_GATE_LENGTH_M,
                 title: str = "Ustaw linie", discard: str = "Porzucić nagrany tor?",
                 start_at: float = 0.0):
        super().__init__(title)
        self._trace = trace
        self._finish = finish
        self._gl = gate_length_m
        self._discard = discard
        self._xy, self._proj = trace_xy(trace)
        self._cum = cumulative_lengths(self._xy)
        # What is drawn: simplified once here, not on every key press — a
        # 6000-point recording took ~0.4 s per Douglas–Peucker run on the Pi.
        self._xy_drawn = maps.thin(self._xy)
        self._loop_drawn: list = []
        self.start_s: Optional[float] = None          # the start/finish, metres along the trace
        self._loop: list = []
        self._loop_cum: list = []
        self.offsets: list[float] = []                # sector gates, metres past the start/finish
        self.pos = max(0.0, min(start_at, self._cum[-1]))
        self.step_i = 2
        self.error = ""

    # ── where the marker may be ──────────────────────────────────────────────
    @property
    def placing_start(self) -> bool:
        return self.start_s is None

    def _limits(self) -> tuple[float, float]:
        if self.placing_start:
            return 0.0, self._cum[-1]
        low = (self.offsets[-1] if self.offsets else 0.0) + MIN_SECTOR_SPACING_M
        return low, self._loop_cum[-1] - MIN_SECTOR_SPACING_M

    def _clamp(self, value: float) -> float:
        low, high = self._limits()
        return max(low, min(value, high)) if low <= high else low

    def _gate_at(self, pts, cum, s, label, role) -> dict:
        a, b = gate_across(point_at(pts, cum, s), direction_at(pts, cum, s), self._gl)
        return maps.gate_dict(a, b, label, role)

    # ── view ─────────────────────────────────────────────────────────────────
    def view(self) -> dict:
        if self.placing_start:
            marker = self._gate_at(self._xy, self._cum, self.pos, "S/M", "start")
            the_map = maps.polyline_map(self._xy_drawn, closed=False, marker=marker)
            step, total = "Linia start/meta", self._cum[-1]
        else:
            gates = [self._gate_at(self._loop, self._loop_cum, 0.0, "S/M", "start")]
            gates += [self._gate_at(self._loop, self._loop_cum, off, str(i), "sector")
                      for i, off in enumerate(self.offsets, 1)]
            n = len(self.offsets) + 1
            marker = self._gate_at(self._loop, self._loop_cum, self.pos, str(n), "sector")
            the_map = maps.polyline_map(self._loop_drawn, closed=True, gates=gates, marker=marker)
            step, total = f"Bramka sektora {n}", self._loop_cum[-1]
        return {"step": step, "map": the_map, "position": f"{round(self.pos)} m z {round(total)} m",
                "stepSize": f"{int(STEPS_M[self.step_i])} m",
                "gates": (0 if self.placing_start else 1) + len(self.offsets), "error": self.error}

    def hint(self) -> str:
        if self.placing_start:
            return "←→ przesuń · ↑↓ krok · OK ustaw start/metę · ESC porzuć"
        return "←→ przesuń · ↑↓ krok · OK ustaw bramkę · Tab gotowe · ESC cofnij"

    # ── keys ─────────────────────────────────────────────────────────────────
    def handle(self, action: str) -> bool:
        self.error = ""
        if action in ("Left", "Right"):
            step = STEPS_M[self.step_i]
            self.pos = self._clamp(self.pos + (step if action == "Right" else -step))
        elif action in ("Up", "Down"):
            self.step_i = max(0, min(len(STEPS_M) - 1, self.step_i + (1 if action == "Up" else -1)))
        elif action == "OK":
            self._set_gate()
        elif action == "Menu":
            if not self.placing_start:
                self._done()
        elif action == "Cancel":
            self._back()
        else:
            return False
        return True

    def _set_gate(self) -> None:
        if self.placing_start:
            self.start_s = self.pos
            self._loop = loop_xy(self._trace, self.start_s, self._gl)
            self._loop_cum = cumulative_lengths(self._loop)
            self._loop_drawn = maps.thin(self._loop)
            self.pos = self._clamp(NEXT_GATE_M)
            return
        low, high = self._limits()
        if low > high:
            self.error = "Nie zmieści się już bramka — naciśnij Tab (gotowe)"
            return
        self.offsets.append(self.pos)
        if len(self.offsets) >= MAX_SECTOR_GATES:
            self._done()
            return
        self.pos = self._clamp(self.pos + NEXT_GATE_M)

    def _back(self) -> None:
        if self.offsets:
            self.pos = self.offsets.pop()
        elif not self.placing_start:
            self.pos, self.start_s = self.start_s, None
        else:
            nav = self.nav
            nav.push(ConfirmDialog(self._discard, "Linie nie zostaną zapisane.", nav.pop))

    def _done(self) -> None:
        error = self._finish(self.nav, self.start_s, list(self.offsets))
        if error:
            self.error = error
