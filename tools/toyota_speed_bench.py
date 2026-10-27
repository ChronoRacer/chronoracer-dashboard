#!/usr/bin/env python3
"""
toyota_speed_bench.py — where does the time per request go, and how often does
the car actually refresh a value? Read-only. One run answers:

  1. the FTDI latency timer the kernel uses for the vLinker (sysfs)
  2. round trip of typical requests with low-latency mode OFF and ON
  3. several Mode-01 PIDs in ONE request (ISO 15765-4 allows up to 6)
  4. how often ABS updates the steering angle: ask for it back-to-back while
     the driver turns the wheel slowly, count how often the value changes

Stop the dash first (it owns the adapter). Results go to stdout and to
obd_logs/corolla_bench_<date_time>.txt.

    ./venv/bin/python tools/toyota_speed_bench.py [--steer-seconds 10]
"""
import argparse
import datetime
import os
import pathlib
import statistics
import sys
import time

import serial

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.data_sources.toyota_poll_service import ToyotaPollService, parse_reply, resolve_port  # noqa: E402

CASES = [(0x7B0, "21061"), (0x7B0, "21042"), (0x7DF, "01491"), (0x7DF, "010C1"),
         (0x7DF, "01490C0D"), (0x7DF, "01490C0D1"), (0x7DF, "01490C0D2")]


class _NullBus:
    def publish(self, *_):
        pass


def latency_timer_path(port: str) -> str:
    """/dev/serial/by-id/... → /sys/bus/usb-serial/devices/ttyUSBn/latency_timer"""
    tty = os.path.basename(os.path.realpath(port))
    return f"/sys/bus/usb-serial/devices/{tty}/latency_timer"


def read_latency_timer(port: str) -> str:
    try:
        with open(latency_timer_path(port)) as f:
            return f.read().strip() + " ms"
    except OSError as e:
        return f"unreadable ({e.strerror})"


def change_stats(samples: list) -> dict:
    """[(t_seconds, value), ...] from back-to-back reads → request rate and how
    often the value really changed (the module's own refresh, while it moves)."""
    if len(samples) < 2:
        return {"reads": len(samples), "read_hz": 0.0, "changes": 0, "change_hz": 0.0,
                "median_change_ms": None, "min_change_ms": None}
    span = samples[-1][0] - samples[0][0]
    change_t = [t for (t, v), (_, prev) in zip(samples[1:], samples) if v != prev]
    gaps = [(b - a) * 1000 for a, b in zip(change_t, change_t[1:])]
    return {
        "reads": len(samples),
        "read_hz": (len(samples) - 1) / span if span > 0 else 0.0,
        "changes": len(change_t),
        "change_hz": len(change_t) / span if span > 0 else 0.0,
        "median_change_ms": statistics.median(gaps) if gaps else None,
        "min_change_ms": min(gaps) if gaps else None,
    }


def open_elm(port: str, low: bool) -> ToyotaPollService:
    elm = ToyotaPollService(_NullBus(), port)
    elm._ser = serial.Serial(port, 115200, timeout=0)
    try:
        elm._ser.set_low_latency_mode(low)
    except Exception as e:
        print(f"set_low_latency_mode({low}) failed: {e}")
    if not elm._init_elm():
        sys.exit("ELM init failed — is the car in READY?")
    return elm


def bench(elm, header, req, n=40):
    elm._send(f"ATSH{header:03X}")
    ts, last = [], ""
    for _ in range(n):
        t = time.perf_counter()
        last = elm._send(req, 1.0)
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts), last.strip().replace("\r", " | ")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steer-seconds", type=float, default=10.0)
    a = ap.parse_args()
    port = resolve_port("")
    if not port:
        sys.exit("no vLinker on USB")

    out = []
    def say(line=""):
        print(line, flush=True)
        out.append(line)

    say(f"port {port}")
    say(f"FTDI latency timer before: {read_latency_timer(port)}")

    for low in (False, True):
        elm = open_elm(port, low)
        say(f"\n== low latency {'ON' if low else 'OFF'} — timer now {read_latency_timer(port)} ==")
        for header, req in CASES:
            ms, reply = bench(elm, header, req)
            say(f"  {header:03X} {req:10s} {ms:6.1f} ms   {reply[:70]}")
        if low:
            say(f"\n== steering refresh: turn the wheel slowly for {a.steer_seconds:.0f} s ==")
            for i in (3, 2, 1):
                print(f"  start in {i}…", flush=True)
                time.sleep(1)
            elm._send("ATSH7B0")
            samples, t0 = [], time.perf_counter()
            while time.perf_counter() - t0 < a.steer_seconds:
                d = parse_reply(elm._send("21061", 1.0), "2106")
                if d and len(d) >= 4:
                    samples.append((time.perf_counter() - t0, d[2] * 256 + d[3]))
            s = change_stats(samples)
            say(f"  reads {s['reads']} ({s['read_hz']:.1f}/s), value changed {s['changes']}× "
                f"({s['change_hz']:.1f}/s), median gap between changes {s['median_change_ms']} ms, "
                f"min {s['min_change_ms']} ms")
        elm._ser.close()

    path = ROOT / "obd_logs" / f"corolla_bench_{datetime.datetime.now():%Y-%m-%d_%H%M}.txt"
    path.write_text("\n".join(out) + "\n")
    print(f"\nsaved {path}")


if __name__ == "__main__":
    sys.exit(main())
