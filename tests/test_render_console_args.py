"""Cheap arg-parsing tests for tools/render_console.py's --root-set/--item-set/
--after-ms (task-8-brief.md carried item 1; --item-set added for the
three-level module menu, which needs to park a *nested* module on a given
level) — no Qt/QML involved, just argparse."""
from tools.render_console import build_arg_parser


def test_after_ms_defaults_to_400():
    args = build_arg_parser().parse_args(["a.qml", "s.json", "out.png"])
    assert args.after_ms == 400
    assert args.root_overrides == []


def test_after_ms_override():
    args = build_arg_parser().parse_args(["a.qml", "s.json", "out.png", "--after-ms", "900"])
    assert args.after_ms == 900


def test_root_set_is_repeatable():
    args = build_arg_parser().parse_args([
        "a.qml", "s.json", "out.png",
        "--root-set", "showSplash=false",
        "--root-set", "someInt=3",
    ])
    assert args.root_overrides == ["showSplash=false", "someInt=3"]


def test_set_still_only_overrides_scenario_props_flag_name():
    # --set is unchanged (still its own separate list) — this just guards
    # against --root-set accidentally aliasing/clobbering it.
    args = build_arg_parser().parse_args([
        "a.qml", "s.json", "out.png",
        "--set", "verdictLevel=\"watch\"",
        "--root-set", "showSplash=false",
    ])
    assert args.overrides == ['verdictLevel="watch"']
    assert args.root_overrides == ["showSplash=false"]


def test_item_set_defaults_to_empty_and_is_repeatable():
    args = build_arg_parser().parse_args(["a.qml", "s.json", "out.png"])
    assert args.item_overrides == []
    args = build_arg_parser().parse_args([
        "a.qml", "s.json", "out.png",
        "--item-set", "moduleLeft:menuCell=1",
        "--item-set", "moduleLeft:menuLevel=3",
    ])
    assert args.item_overrides == ["moduleLeft:menuCell=1", "moduleLeft:menuLevel=3"]


def test_item_set_is_its_own_list_next_to_set_and_root_set():
    args = build_arg_parser().parse_args([
        "a.qml", "s.json", "out.png",
        "--set", "nightMode=true",
        "--root-set", "showSplash=false",
        "--item-set", "moduleMiddle:menuLevel=2",
    ])
    assert args.overrides == ["nightMode=true"]
    assert args.root_overrides == ["showSplash=false"]
    assert args.item_overrides == ["moduleMiddle:menuLevel=2"]
