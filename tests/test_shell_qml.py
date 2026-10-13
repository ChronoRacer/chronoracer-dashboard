"""
Every shell page loads and renders its sample state without a QML warning
(docs/design/shell-scenarios/*.json — most are snapshots of the real
screens, tools/make_shell_scenarios.py). Offscreen, no window shown.
"""
import json
import pathlib

import pytest
from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtQml import QQmlComponent, QQmlEngine

REPO = pathlib.Path(__file__).resolve().parents[1]
SCENARIOS = sorted(p for p in (REPO / "docs" / "design" / "shell-scenarios").glob("*.json")
                   if not p.name.startswith("timing_"))


class FakeShell(QObject):
    stateChanged = Signal()

    def __init__(self, state):
        super().__init__()
        self._state = state

    @Property("QVariantMap", notify=stateChanged)
    def state(self):
        return self._state

    @Slot(str)
    def input(self, action):
        pass


def _load(qapp, qml, context):
    engine = QQmlEngine()
    engine.addImportPath(str(REPO / "frontend"))
    warnings = []
    engine.warnings.connect(lambda errs: warnings.extend(e.toString() for e in errs))
    for name, obj in context.items():
        engine.rootContext().setContextProperty(name, obj)
    component = QQmlComponent(engine, QUrl.fromLocalFile(str(qml)))
    item = component.create()
    assert item is not None, [e.toString() for e in component.errors()]
    for _ in range(3):
        qapp.processEvents()
    engine._keep = (component, context)          # the item dies with its component
    return engine, item, warnings


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda p: p.stem)
def test_shell_page_loads_without_warnings(qapp, scenario):
    shell = FakeShell(json.loads(scenario.read_text(encoding="utf-8")))
    engine, item, warnings = _load(qapp, REPO / "frontend" / "shell" / "ShellView.qml", {"shell": shell})
    assert warnings == []
    loader = [c for c in item.children() if c.metaObject().className().startswith("QQuickLoader")]
    kind = shell.state["base"]["kind"]
    if kind not in ("mode",):
        assert any(l.property("item") is not None for l in loader), f"no page loaded for {kind}"
    del item, engine


def test_race_strip_loads_with_timing(qapp):
    from tools.render_shell import build_arg_parser  # noqa: F401 — the tool stays importable

    class Timing(QObject):
        changed = Signal()
        _d = json.loads((REPO / "docs/design/shell-scenarios/timing_race.json").read_text(encoding="utf-8"))
        armed = Property(bool, lambda s: s._d["armed"], notify=changed)
        lap = Property(int, lambda s: s._d["lap"], notify=changed)
        lapTimeText = Property(str, lambda s: s._d["lapTimeText"], notify=changed)
        lastLapText = Property(str, lambda s: s._d["lastLapText"], notify=changed)
        bestLapText = Property(str, lambda s: s._d["bestLapText"], notify=changed)
        deltaText = Property(str, lambda s: s._d["deltaText"], notify=changed)
        newBest = Property(bool, lambda s: s._d["newBest"], notify=changed)
        sectors = Property("QVariantList", lambda s: s._d["sectors"], notify=changed)

    engine, item, warnings = _load(qapp, REPO / "frontend" / "shell" / "RaceStrip.qml", {"timing": Timing()})
    assert warnings == []
    del item, engine
