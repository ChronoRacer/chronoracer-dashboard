"""Offscreen QML render harness.

Renders any car/**/*.qml file to a PNG, driven by a fake `dashboard`/`admin`
backend seeded from a scenario JSON file (tools/fake_backend.py) — no real
hardware, OBD data or MQTT needed. Meant for eyeballing QML changes (see
docs/design/renders/) and for design review, not for automated pixel tests.

Usage:
    ./venv/bin/python tools/render_console.py QML_FILE SCENARIO_JSON OUT_PNG \\
        [--size 1280x400] [--bg '#0A0E14'] [--set prop=value ...]

`--set name=value` overrides one dashboard/admin property after the scenario
loads (before the QML is shown); `value` is parsed as JSON when possible
(so `--set nightMode=true` or `--set verdictLevel='"watch"'` both work),
otherwise used as a raw string.

`--bg` sets the QQuickView's window background colour (default `#0A0E14`, the
dash's dark ground) — most car/*.qml roots are `color: "transparent"`, so
without this every render would come out on a plain white background,
misrepresenting the dark dash.

Exits 1 (printing the QML component errors) if the QML fails to load.

Note on stderr: the QML engine's own automatic warning-to-stderr printing is
disabled (`engine.setOutputWarningsToStandardError(False)`) — see the "known
root cause" note by the `setSource` call below. Component-level QML errors
(bad syntax, missing file, ...) are unaffected and still make this exit 1.
"""
import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _parse_size(text):
    w, _, h = text.lower().partition("x")
    return int(w), int(h)


def _parse_set_value(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Render a car/ QML file offscreen to a PNG.")
    parser.add_argument("qml_file")
    parser.add_argument("scenario_json")
    parser.add_argument("out_png")
    parser.add_argument("--size", default="1280x400", help="WIDTHxHEIGHT, default 1280x400")
    parser.add_argument("--bg", default="#0A0E14", help="window background colour (#RRGGBB), default #0A0E14")
    parser.add_argument("--set", action="append", default=[], metavar="prop=value",
                         dest="overrides", help="override a dashboard/admin property after loading the scenario")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)

    try:
        width, height = _parse_size(args.size)
    except ValueError:
        print(f"[render_console] invalid --size: {args.size!r} (expected WIDTHxHEIGHT)", file=sys.stderr)
        return 1

    from PySide6.QtCore import QTimer, QUrl
    from PySide6.QtGui import QColor, QGuiApplication
    from PySide6.QtQuick import QQuickView

    bg_color = QColor(args.bg)
    if not bg_color.isValid():
        print(f"[render_console] invalid --bg: {args.bg!r} (expected #RRGGBB)", file=sys.stderr)
        return 1

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])

    from backend.fonts import register_fonts
    register_fonts(str(REPO_ROOT))

    from tools.fake_backend import ADMIN_API, DASHBOARD_API, load_scenario

    dashboard, admin = load_scenario(args.scenario_json)

    for override in args.overrides:
        name, sep, raw_value = override.partition("=")
        if not sep:
            print(f"[render_console] invalid --set (expected prop=value): {override!r}", file=sys.stderr)
            return 1
        value = _parse_set_value(raw_value)
        if name in DASHBOARD_API:
            dashboard.setProperty(name, value)
        elif name in ADMIN_API:
            admin.setProperty(name, value)
        else:
            print(f"[render_console] unknown --set property: {name!r}", file=sys.stderr)
            return 1

    view = QQuickView()
    # Most car/*.qml roots are `color: "transparent"`; without an explicit
    # window colour the offscreen grab comes out on Qt's default white
    # background, misrepresenting the dark dash. --bg (default #0A0E14).
    view.setColor(bg_color)
    # See the root-cause note above `setSource` below: this is not masking a
    # real failure — view.status()/view.errors() (checked right after and
    # again before the grab) remain fully authoritative for genuine QML
    # errors and are unaffected by this setting.
    view.engine().setOutputWarningsToStandardError(False)
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    # Context properties MUST be set before setSource so the QML's very
    # first binding pass sees real `dashboard`/`admin` objects.
    view.rootContext().setContextProperty("dashboard", dashboard)
    view.rootContext().setContextProperty("admin", admin)

    qml_path = Path(args.qml_file).resolve()
    view.setSource(QUrl.fromLocalFile(str(qml_path)))
    # Root cause (isolated by bisecting the call order — see task-11-report.md
    # "Fix round 1"): resizing/showing the QQuickView *before* setSource()
    # measurably increases the odds of a genuine Qt/QML timing race — a
    # spurious extra binding-evaluation pass fires right after
    # Component.onCompleted where context properties transiently read back
    # as null — so size/show only happen after the component has finished
    # loading, once bindings are already wired to the real objects.
    view.resize(width, height)

    if view.status() == QQuickView.Status.Error:
        for error in view.errors():
            print("[render_console] QML error:", error.toString(), file=sys.stderr)
        return 1

    out_path = Path(args.out_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    result = {"ok": True}

    def _grab_and_quit():
        if view.status() == QQuickView.Status.Error:
            for error in view.errors():
                print("[render_console] QML error:", error.toString(), file=sys.stderr)
            result["ok"] = False
        else:
            image = view.grabWindow()
            if not image.save(str(out_path)):
                print(f"[render_console] failed to save {out_path}", file=sys.stderr)
                result["ok"] = False
        app.quit()

    view.show()
    QTimer.singleShot(400, _grab_and_quit)
    app.exec()

    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
