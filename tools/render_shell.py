#!/usr/bin/env python3
"""
render_shell.py — render one app-shell state (docs/design/shell-scenarios/*.json,
i.e. Navigator.snapshot()) to a PNG, offscreen: car/shell/ShellView.qml with a
fake `shell` context property. No hardware, no main.py.

    ./venv/bin/python tools/render_shell.py STATE.json OUT.png [--size 1280x400]
                                            [--after-ms 400] [--strict]

`--strict` exits 2 when QML reported any warning (the PNG is still written).
"""
import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def build_arg_parser():
    p = argparse.ArgumentParser(description="Render an app-shell state to a PNG, offscreen.")
    p.add_argument("state_json")
    p.add_argument("out_png")
    p.add_argument("--size", default="1280x400")
    p.add_argument("--after-ms", type=int, default=400, dest="after_ms")
    p.add_argument("--strict", action="store_true")
    return p


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    width, _, height = args.size.lower().partition("x")
    width, height = int(width), int(height)
    state = json.loads(Path(args.state_json).read_text(encoding="utf-8"))

    from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QColor, QGuiApplication
    from PySide6.QtQuick import QQuickView

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    from backend.dash.fonts import register_fonts
    register_fonts(str(REPO))

    class FakeShell(QObject):
        stateChanged = Signal()

        def __init__(self, s):
            super().__init__()
            self._s = s

        @Property("QVariantMap", notify=stateChanged)
        def state(self):
            return self._s

        @Slot(str)
        def input(self, action):
            pass

    shell = FakeShell(state)
    view = QQuickView()
    view.engine().addImportPath(str(REPO / "car"))
    view.setColor(QColor("#0A0E14"))
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("shell", shell)
    warnings = []
    view.engine().warnings.connect(lambda errs: warnings.extend(errs))
    view.setSource(QUrl.fromLocalFile(str(REPO / "car" / "shell" / "ShellView.qml")))
    view.resize(width, height)
    if view.status() == QQuickView.Status.Error:
        for e in view.errors():
            print("[render_shell] QML error:", e.toString(), file=sys.stderr)
        return 1

    out = Path(args.out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    ok = {"v": True}

    def grab():
        if not view.grabWindow().save(str(out)):
            print(f"[render_shell] failed to save {out}", file=sys.stderr)
            ok["v"] = False
        app.quit()

    view.show()
    QTimer.singleShot(args.after_ms, grab)
    app.exec()
    for e in warnings:
        print("[qml]", e.toString(), file=sys.stderr)
    if not ok["v"]:
        return 1
    return 2 if args.strict and warnings else 0


if __name__ == "__main__":
    sys.exit(main())
