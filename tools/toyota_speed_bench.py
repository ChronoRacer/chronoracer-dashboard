#!/usr/bin/env python3
"""
toyota_speed_bench.py — where does the time per request go? Read-only.

Measures the round trip of typical Corolla requests with the FTDI low-latency
mode off and on, and tries several Mode-01 PIDs in ONE request (ISO 15765-4
allows up to 6), which would replace three round trips by one.

    ./venv/bin/python tools/toyota_speed_bench.py      # stop the dash first
"""
import pathlib, statistics, sys, time

import serial

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
from services.toyota_poll_service import ToyotaPollService, resolve_port  # noqa: E402


class _NullBus:
    def publish(self, *_):
        pass


def bench(elm, header, req, n=40):
    elm._send(f"ATSH{header:03X}")
    ts, last = [], ""
    for _ in range(n):
        t = time.perf_counter()
        last = elm._send(req, 1.0)
        ts.append((time.perf_counter() - t) * 1000)
    return statistics.median(ts), last.strip().replace("\r", " | ")


def main():
    port = resolve_port("")
    if not port:
        sys.exit("no vLinker on USB")
    cases = [(0x7B0, "21061"), (0x7B0, "21042"), (0x7DF, "01491"), (0x7DF, "010C1"),
             (0x7DF, "01490C0D"), (0x7DF, "01490C0D1"), (0x7DF, "01490C0D2")]
    for low in (False, True):
        elm = ToyotaPollService(_NullBus(), port)
        elm._ser = serial.Serial(port, 115200, timeout=0)
        try:
            elm._ser.set_low_latency_mode(low)
        except Exception as e:
            print(f"set_low_latency_mode({low}) failed: {e}")
        elm._init_elm()
        print(f"\n== low latency {'ON' if low else 'OFF'} ==")
        for header, req in cases:
            ms, reply = bench(elm, header, req)
            print(f"  {header:03X} {req:10s} {ms:6.1f} ms   {reply[:70]}")
        elm._ser.close()


if __name__ == "__main__":
    sys.exit(main())
