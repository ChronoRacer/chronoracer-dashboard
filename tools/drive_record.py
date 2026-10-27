#!/usr/bin/env python3
"""
drive_record.py — log raw replies from the Corolla while driving, for offline
analysis. Every cycle reads the FAST set (driver inputs, speeds) and ONE item of
the EXTRA set round-robin (candidates still to be verified + slow engine data).
Read-only: Mode 01 and Toyota service 0x21 only.

Survives the terminal going away when started with setsid/nohup:
    setsid nohup ./venv/bin/python tools/drive_record.py --minutes 15 \
        --out obd_logs/drive_$(date +%F_%H%M).csv > obd_logs/drive.out 2>&1 &
"""
import argparse
import csv
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from backend.data_sources.toyota_poll_service import (ToyotaPollService, parse_reply, resolve_port,  # noqa: E402
                                                      set_low_latency)

# (module, request, reply frames — sent as the ELM expected-responses digit)
FAST = [
    (0x7B0, "2106", 1),   # steering angle
    (0x7B0, "2104", 2),    # brake pressure
    (0x7B0, "211F", 1),   # brake switch
    (0x7B0, "2103", 1),   # wheel speeds FR FL RR RL
    (0x7B0, "2105", 1),   # longitudinal / lateral G
    (0x7DF, "0149", 1),   # accel pedal D
    (0x7DF, "010D", 1),   # vehicle speed
    (0x7DF, "010C", 1),   # engine rpm (engine ECU)
]
EXTRA = [
    (0x7DF, "014A", 1), (0x7DF, "015B", 1), (0x7DF, "019A", 2),
    (0x7DF, "010C", 1), (0x7DF, "0104", 1), (0x7DF, "0105", 1),
    (0x7DF, "010E", 1), (0x7DF, "010F", 1), (0x7DF, "0110", 1),
    (0x7DF, "0111", 1), (0x7DF, "015C", 1), (0x7DF, "0106", 1),
    (0x7DF, "0107", 1), (0x7DF, "0134", 1), (0x7DF, "0144", 1),
    (0x7DF, "0142", 1), (0x7DF, "0146", 1), (0x7DF, "0187", 1),
    (0x7A1, "210F", 1), (0x7A1, "2107", 1), (0x7A1, "2116", 1),
    (0x7B3, "2103", 1), (0x7B3, "2105", 1), (0x7B3, "2106", 1),
    (0x7B3, "2107", 1), (0x7B0, "2105", 1), (0x7B0, "2147", 2),
    (0x7B0, "2141", 1), (0x7B0, "2108", 1), (0x7B0, "210A", 1),
]


class _NullBus:
    def publish(self, *_):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="")
    ap.add_argument("--minutes", type=float, default=15)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    import serial
    port = resolve_port(a.port)
    if not port:
        sys.exit("no vLinker on USB")
    # reuse the service's fast non-blocking ELM I/O
    elm = ToyotaPollService(_NullBus(), port)
    elm._ser = serial.Serial(port, 115200, timeout=0)
    set_low_latency(elm._ser)
    if not elm._init_elm():
        sys.exit("ELM init failed")

    t0 = time.time()
    end = t0 + a.minutes * 60
    n_cycles, n_rows, xi, t_print = 0, 0, 0, t0
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "mod", "req", "hex"])
        while time.time() < end:
            items = FAST + [EXTRA[xi]]
            xi = (xi + 1) % len(EXTRA)
            for mod, req, frames in items:
                if mod != elm._header:
                    elm._send(f"ATSH{mod:03X}")
                    elm._header = mod
                data = parse_reply(elm._send(f"{req}{frames}"), req)
                if data is not None:
                    w.writerow([f"{time.time() - t0:.3f}", f"{mod:03X}", req, bytes(data).hex().upper()])
                    n_rows += 1
            n_cycles += 1
            if time.time() - t_print >= 30:
                f.flush()
                el = time.time() - t0
                print(f"{el:6.0f}s  cycles {n_cycles}  ({n_cycles / el:.1f} Hz)  rows {n_rows}", flush=True)
                t_print = time.time()
    elm._ser.close()
    el = time.time() - t0
    print(f"done: {n_cycles} cycles in {el:.0f}s ({n_cycles / el:.1f} Hz), {n_rows} rows -> {a.out}")


if __name__ == "__main__":
    sys.exit(main())
