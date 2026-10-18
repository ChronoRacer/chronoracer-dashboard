"""Offscreen QML render harness.

Renders any frontend/**/*.qml file to a PNG, driven by a fake `dashboard`/`admin`
backend seeded from a scenario JSON file (tools/fake_backend.py) — no real
hardware, OBD data or network needed. Meant for eyeballing QML changes (see
docs/design/renders/) and for design review, not for automated pixel tests.

Usage:
    ./venv/bin/python tools/render_console.py QML_FILE SCENARIO_JSON OUT_PNG \\
        [--size 1280x400] [--bg '#0A0E14'] [--set prop=value ...] \\
        [--root-set prop=value ...] [--item-set name:prop=value ...] \\
        [--after-ms 400] [--strict]

`--set name=value` overrides one dashboard/admin property after the scenario
loads (before the QML is shown); `value` is parsed as JSON when possible
(so `--set nightMode=true` or `--set verdictLevel='"watch"'` both work),
otherwise used as a raw string. Unlike `--root-set` below, `--set` only
ever touches the FakeDashboard/FakeAdmin scenario objects — it does not
reach into the loaded QML tree at all, so it cannot set a property that
lives on the rendered component itself (e.g. Console.qml's `showSplash`).

`--root-set prop=value` (repeatable) sets a property directly on the loaded
QML file's *root item* after it loads, before the grab — for a property
declared on the rendered component itself rather than on `dashboard`/
`admin` (e.g. `--root-set showSplash=false` for Console.qml's splash
screen, task-2/8 ruling: the splash otherwise still covers the screen at
the default 400 ms grab). `value` is parsed as JSON the same way `--set`
values are. Unknown property names are a hard error (root.setProperty()
returning false), same as an unknown `--set` name.

`--item-set objectName:prop=value` (repeatable) is `--root-set` for an item
*nested* inside the loaded tree, found by `objectName` (QObject.findChild) —
the console's slots live behind `Console.qml` → `OverviewView.qml` →
`SlotHost.qml` → a `Loader`, so `--root-set` can't reach a module's own
properties. `SlotHost` names each loaded module `moduleLeft`/`moduleMiddle`/
`moduleRight` for exactly this, which is how the three module-menu levels
(`--item-set moduleLeft:menuLevel=3`) get rendered through the real shell
instead of a per-level dev harness. An objectName that matches nothing, or a
property the item doesn't have, is a hard error.

`--after-ms N` delays the grab by N ms instead of the default 400 — use it
when a render needs more time to settle (an animation, a delayed splash
dismissal) than the default window allows.

`--bg` sets the QQuickView's window background colour (default `#0A0E14`, the
dash's dark ground) — most frontend/*.qml roots are `color: "transparent"`, so
without this every render would come out on a plain white background,
misrepresenting the dark dash.

Exits 1 (printing the QML component errors) if the QML fails to load.

QML runtime-warning handling: the engine's `warnings` signal is collected
(previously it was split into an "early"/"late" window keyed off elapsed
time since setSource(), on the theory that a known, self-healing Qt/QML
startup race — see task-11-report.md "Fix round 1"/"Fix round 2" — only
ever fires early. Measurement showed that split backwards in practice: a
genuine binding error can land inside the "early" window and get reduced to
a one-line suppressed-count, while the known transient race doesn't reach
`engine.warnings` at all on this Qt/PySide6 build — so the split classified
nothing correctly and let `--strict` pass over a real load-time error).
Every collected warning is now printed in full as `[qml] <error>` —
nothing is ever silently dropped or summarized. `--strict` exits 2 when ANY
warning was collected (the PNG is still written either way).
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
    parser = argparse.ArgumentParser(description="Render a frontend/ QML file offscreen to a PNG.")
    parser.add_argument("qml_file")
    parser.add_argument("scenario_json")
    parser.add_argument("out_png")
    parser.add_argument("--size", default="1280x400", help="WIDTHxHEIGHT, default 1280x400")
    parser.add_argument("--bg", default="#0A0E14", help="window background colour (#RRGGBB), default #0A0E14")
    parser.add_argument("--set", action="append", default=[], metavar="prop=value",
                         dest="overrides", help="override a dashboard/admin property after loading the scenario")
    parser.add_argument("--root-set", action="append", default=[], metavar="prop=value",
                         dest="root_overrides",
                         help="set a property on the loaded QML file's root item after it loads "
                              "(e.g. Console.qml's showSplash) — repeatable")
    parser.add_argument("--item-set", action="append", default=[], metavar="name:prop=value",
                         dest="item_overrides",
                         help="set a property on a nested item found by objectName "
                              "(e.g. moduleLeft:menuLevel=3) — repeatable")
    parser.add_argument("--after-ms", type=int, default=400, metavar="N",
                         dest="after_ms", help="delay the grab by N ms instead of the default 400")
    parser.add_argument("--strict", action="store_true",
                         help="exit 2 if any QML warning was collected during the render "
                              "(the PNG is still written)")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)

    try:
        width, height = _parse_size(args.size)
    except ValueError:
        print(f"[render_console] invalid --size: {args.size!r} (expected WIDTHxHEIGHT)", file=sys.stderr)
        return 1

    from PySide6.QtCore import QObject, QTimer, QUrl
    from PySide6.QtGui import QColor, QGuiApplication
    from PySide6.QtQuick import QQuickView

    bg_color = QColor(args.bg)
    if not bg_color.isValid():
        print(f"[render_console] invalid --bg: {args.bg!r} (expected #RRGGBB)", file=sys.stderr)
        return 1

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])

    from backend.dash.fonts import register_fonts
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
    # `import console 1.0` (frontend/console/qmldir) resolves via this import path.
    view.engine().addImportPath(str(REPO_ROOT / "frontend"))
    # Most frontend/*.qml roots are `color: "transparent"`; without an explicit
    # window colour the offscreen grab comes out on Qt's default white
    # background, misrepresenting the dark dash. --bg (default #0A0E14).
    view.setColor(bg_color)
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    # Context properties MUST be set before setSource so the QML's very
    # first binding pass sees real `dashboard`/`admin` objects.
    view.rootContext().setContextProperty("dashboard", dashboard)
    view.rootContext().setContextProperty("admin", admin)

    # Collect every QML engine warning instead of letting Qt print it.
    # `warnings` fires for genuine binding errors (verified: a probe with a
    # deliberately bad binding path is captured here); it does NOT, on this
    # Qt/PySide6 build, fire for the known transient startup-race error
    # described in the module docstring — that one is a *different* internal
    # Qt reporting path Qt's own default handler still owns, which is why
    # setOutputWarningsToStandardError() is not touched here at all (round 1
    # disabled it wholesale, which was wrong: it also silenced genuine
    # errors like the probe above — see task-11-report.md "Fix round 2").
    # Every warning collected here is therefore a real one; no elapsed-time
    # classification is applied (see module docstring — the earlier
    # early/late split was backwards in practice).
    warnings_log = []  # list of QQmlError

    def _on_warnings(errs):
        warnings_log.extend(errs)

    view.engine().warnings.connect(_on_warnings)

    qml_path = Path(args.qml_file).resolve()
    view.setSource(QUrl.fromLocalFile(str(qml_path)))
    # Root cause (isolated by bisecting the call order — see task-11-report.md
    # "Fix round 1"): resizing/showing the QQuickView *before* setSource()
    # measurably increases the odds of the transient startup race above — a
    # spurious extra binding-evaluation pass fires right after
    # Component.onCompleted where context properties transiently read back
    # as null — so size/show only happen after the component has finished
    # loading, once bindings are already wired to the real objects.
    view.resize(width, height)

    if view.status() == QQuickView.Status.Error:
        for error in view.errors():
            print("[render_console] QML error:", error.toString(), file=sys.stderr)
        return 1

    root = view.rootObject()
    for override in args.root_overrides:
        name, sep, raw_value = override.partition("=")
        if not sep:
            print(f"[render_console] invalid --root-set (expected prop=value): {override!r}", file=sys.stderr)
            return 1
        value = _parse_set_value(raw_value)
        if root is None or not root.setProperty(name, value):
            print(f"[render_console] unknown --root-set property on the loaded root item: {name!r}", file=sys.stderr)
            return 1

    for override in args.item_overrides:
        target, sep, rest = override.partition(":")
        name, sep2, raw_value = rest.partition("=")
        if not sep or not sep2:
            print(f"[render_console] invalid --item-set (expected objectName:prop=value): {override!r}",
                  file=sys.stderr)
            return 1
        item = root.findChild(QObject, target) if root is not None else None
        if item is None:
            print(f"[render_console] --item-set: no item named {target!r} in the loaded tree", file=sys.stderr)
            return 1
        if not item.setProperty(name, _parse_set_value(raw_value)):
            print(f"[render_console] --item-set: {target!r} has no property {name!r}", file=sys.stderr)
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
    QTimer.singleShot(args.after_ms, _grab_and_quit)
    app.exec()

    for error in warnings_log:
        print("[qml]", error.toString(), file=sys.stderr)

    if not result["ok"]:
        return 1
    if args.strict and warnings_log:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
