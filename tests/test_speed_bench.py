"""
Tests for tools/toyota_speed_bench.py — the pure helpers (no adapter needed).
"""
import importlib.util
import pathlib

import pytest

_spec = importlib.util.spec_from_file_location(
    "toyota_speed_bench", pathlib.Path(__file__).resolve().parents[1] / "tools" / "toyota_speed_bench.py")
bench = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bench)


def test_change_stats_counts_real_changes():
    # read every 5 ms; the value only moves every 20 ms (module refresh 50 Hz)
    samples = [(i * 0.005, 100 + (i // 4)) for i in range(201)]   # 1.0 s
    s = bench.change_stats(samples)
    assert s["reads"] == 201
    assert s["read_hz"] == pytest.approx(200, rel=0.01)
    assert s["changes"] == 50
    assert s["change_hz"] == pytest.approx(50, rel=0.01)
    assert s["median_change_ms"] == pytest.approx(20, abs=0.5)


def test_change_stats_static_value_and_too_few():
    assert bench.change_stats([(0, 5), (0.1, 5), (0.2, 5)])["changes"] == 0
    assert bench.change_stats([(0, 5)])["read_hz"] == 0.0


def test_latency_timer_path_resolves_by_id_symlink(tmp_path):
    tty = tmp_path / "ttyUSB3"
    tty.touch()
    link = tmp_path / "usb-www.vgatemall.com_vLinker_FS_X-if00-port0"
    link.symlink_to(tty)
    assert bench.latency_timer_path(str(link)) == "/sys/bus/usb-serial/devices/ttyUSB3/latency_timer"
