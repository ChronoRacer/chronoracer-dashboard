#!/usr/bin/env python3
"""Render one fragment of docs/design/console-mockup.html to a PNG via
headless Chromium, so it can be eyeballed next to a frontend/console/*.qml render
from tools/render_console.py (same mockup, cropped to the piece being built).

Usage:
    ./venv/bin/python docs/design/render_fragment.py MARKER OUT.png [--size 449x358]

MARKER is resolved two ways:
  1. As an HTML comment `<!-- MARKER -->` in console-mockup.html — the next
     `<div class="slot-wrap">...</div>` after it (tag-balanced) is extracted.
     This is how every module style in the mockup is anchored
     (`<!-- 6 four_gauges -->`, `<!-- 0 single_gauge -->`, ...).
  2. When no such comment exists, MARKER is treated as a CSS class name and
     the first `<div class="MARKER ...">...</div>` (tag-balanced) in the
     document is extracted instead — for blocks that aren't module tiles
     (e.g. `gcases`, the "Cztery realne przypadki" grid).

The extracted block is wrapped in a standalone HTML harness: the mockup's own
`<style>` block, `docs/design/fonts/local.css` (rewritten so every
`url(./...)` becomes an absolute `file://` path — the harness lives in a
temp dir, not next to the fonts), and `.hold{width:437px;padding:6px}`
around the fragment. It is then rendered with headless Chromium using the
flags from the plan header (docs/superpowers/plans/2026-09-07-plan-2-car-ui.md).
"""
import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
MOCKUP = REPO_ROOT / "docs" / "design" / "console-mockup.html"
FONTS_CSS = REPO_ROOT / "docs" / "design" / "fonts" / "local.css"
FONTS_DIR = REPO_ROOT / "docs" / "design" / "fonts"
CHROMIUM = "/usr/bin/chromium"

_DIV_TAG_RE = re.compile(r"<div\b[^>]*>|</div>")


def _parse_size(text):
    w, _, h = text.lower().partition("x")
    return int(w), int(h)


def _extract_balanced_div(html, open_start):
    """`open_start` is the index of the `<` of an opening `<div ...>` tag.
    Returns the full `<div ...>...</div>` substring, balancing nested divs."""
    tag_end = html.index(">", open_start) + 1
    depth = 1
    for m in _DIV_TAG_RE.finditer(html, tag_end):
        if m.group(0).startswith("</div"):
            depth -= 1
        else:
            depth += 1
        if depth == 0:
            return html[open_start:m.end()]
    raise ValueError("unbalanced <div> while extracting fragment")


# Wrapper div classes a comment marker's fragment may open with, checked in
# this order (first match after the comment wins): a module tile
# (`.slot-wrap`, e.g. `<!-- 6 four_gauges -->`) or a full 1280x400 screen
# (`.screen-wrap`, e.g. `<!-- ══ ZJAZD -->`/`<!-- ══ DIAGNOSTYKA -->` — task-11,
# carried item 7: "screen-level markers").
_WRAPPER_CLASSES = ("slot-wrap", "screen-wrap")


def _find_fragment(html, marker):
    # Screen markers are decorated (`<!-- ══ ZJAZD ══...══ -->`), not the bare
    # `<!-- marker -->` every module-tile marker uses — so this only requires
    # `marker` to appear as a whole word inside the comment, not that it's
    # the comment's entire (trimmed) content.
    comment_re = re.compile(r"<!--[^>]*\b" + re.escape(marker.strip()) + r"\b[^>]*-->")
    m = comment_re.search(html)
    if m:
        starts = [i for i in (html.find(f'<div class="{cls}"', m.end()) for cls in _WRAPPER_CLASSES) if i != -1]
        if not starts:
            raise ValueError(
                f"marker {marker!r}: comment found but no following "
                f"{'/'.join('.' + c for c in _WRAPPER_CLASSES)} div"
            )
        return _extract_balanced_div(html, min(starts))

    class_re = re.compile(r'<div\s+class="[^"]*\b' + re.escape(marker.strip()) + r'\b[^"]*"')
    m = class_re.search(html)
    if not m:
        raise ValueError(f"marker {marker!r}: no matching HTML comment and no .{marker} div found")
    return _extract_balanced_div(html, m.start())


def _rewrite_font_urls(css_text):
    fonts_dir_uri = FONTS_DIR.resolve().as_uri()
    return re.sub(r"url\(\./([^)\"']+)\)", lambda mo: f"url({fonts_dir_uri}/{mo.group(1)})", css_text)


def build_harness(fragment, hold_width=437):
    """`hold_width`: the `.hold` wrapper's CSS width — everything in the
    mockup is sized off `cqw` container-query units relative to it (or, for
    a `.screen-wrap`, relative to its own content box, one padding step
    further in), so this is what makes a render 1:1 with the QML's own
    pixel grid. 437 (the historical default, unchanged) is exactly a
    449x358 module-tile render's 449px window width minus `.hold`'s own
    12px of padding. A screen-level marker (`.screen-wrap`, container width
    1280 at 100cqw) instead wants `hold_width=1292` (1280 + `.screen-wrap`'s
    own 12px padding) — see render_console.py's `--size 1280x...` renders
    for the QML side of the same comparison.
    """
    mockup_html = MOCKUP.read_text()
    style_m = re.search(r"<style>(.*?)</style>", mockup_html, re.S)
    if not style_m:
        raise ValueError("could not find <style> block in console-mockup.html")
    mockup_style = style_m.group(1)
    fonts_css = _rewrite_font_urls(FONTS_CSS.read_text())
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\">\n"
        f"<style>\n{fonts_css}\n</style>\n"
        f"<style>\n{mockup_style}\n</style>\n"
        f"<style>.hold{{width:{hold_width}px;padding:6px}}</style>\n"
        "</head><body>\n"
        f"<div class=\"hold\">\n{fragment}\n</div>\n"
        "</body></html>\n"
    )


def build_arg_parser():
    parser = argparse.ArgumentParser(description="Render one fragment of console-mockup.html to a PNG.")
    parser.add_argument("marker")
    parser.add_argument("out_png")
    parser.add_argument("--size", default="449x358", help="WIDTHxHEIGHT, default 449x358")
    parser.add_argument("--hold-width", type=int, default=437, dest="hold_width",
                         help="`.hold` wrapper CSS width in px, default 437 (a module tile's "
                              "449px default --size minus 12px of .hold padding) — pass 1292 "
                              "for a screen-level (`.screen-wrap`) marker at --size 1280x420 "
                              "or similar, see build_harness()'s docstring")
    return parser


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    try:
        width, height = _parse_size(args.size)
    except ValueError:
        print(f"[render_fragment] invalid --size: {args.size!r} (expected WIDTHxHEIGHT)", file=sys.stderr)
        return 1

    html = MOCKUP.read_text()
    try:
        fragment = _find_fragment(html, args.marker)
    except ValueError as e:
        print(f"[render_fragment] {e}", file=sys.stderr)
        return 1

    harness = build_harness(fragment, hold_width=args.hold_width)

    out_path = Path(args.out_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="render_fragment_") as tmp_dir:
        harness_path = Path(tmp_dir) / "harness.html"
        harness_path.write_text(harness)
        cmd = [
            CHROMIUM,
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--user-data-dir=/tmp/cprof",
            "--hide-scrollbars",
            f"--window-size={width},{height}",
            "--virtual-time-budget=3500",
            f"--screenshot={out_path}",
            harness_path.resolve().as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0:
            print(f"[render_fragment] chromium failed (exit {result.returncode}):", file=sys.stderr)
            print(result.stdout, file=sys.stderr)
            print(result.stderr, file=sys.stderr)
            return 1

    if not out_path.exists():
        print(f"[render_fragment] chromium exited 0 but {out_path} was not written", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
