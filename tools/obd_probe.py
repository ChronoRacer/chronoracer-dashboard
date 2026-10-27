#!/usr/bin/env python3
"""
obd_probe.py — read-only survey of a new car through the vLinker FS (ELM327).
Answers "what does this car give us on the OBD port?" before writing a car profile:

  1. protocol the ELM auto-detects (ATSP0 → ATDPN)
  2. which ECUs answer a functional Mode-01 request (reply headers 7E8, 7EA, ...)
  3. supported Mode-01 PIDs per ECU (bitmaps 0100/0120/.../01A0) + their current values
  4. VIN (0902)
  5. passive ATMA sniff: is broadcast CAN visible on the port, or is it gated?

Only Mode 01 / Mode 09 requests and listen-only monitoring — nothing is written or
cleared. Stop the dash first (it owns the adapter):

    pkill -f "venv/bin/python main.py"      # start-dashboard.sh relaunches it ~2s later,
                                            # so run the probe right after, or stop the supervisor
    ./venv/bin/python tools/obd_probe.py --seconds 10 | tee obd_logs/probe_$(date +%F).txt
"""
import argparse
import collections
import re
import sys
import time

import serial

DEFAULT_PORT = "/dev/serial/by-id/usb-www.vgatemall.com_vLinker_FS_D3C3D9C5-if00-port0"

PID_NAMES = {
    0x04: "engine_load", 0x05: "coolant_temp", 0x06: "stft_b1", 0x07: "ltft_b1",
    0x0B: "map", 0x0C: "rpm", 0x0D: "speed", 0x0E: "timing", 0x0F: "intake_temp",
    0x10: "maf", 0x11: "throttle", 0x1F: "run_time", 0x2F: "fuel_level",
    0x33: "baro", 0x42: "module_voltage", 0x45: "rel_throttle", 0x46: "ambient_temp",
    0x49: "accel_pos_d", 0x4A: "accel_pos_e", 0x51: "fuel_type", 0x5B: "hybrid_batt_pct",
    0x5C: "oil_temp", 0x5E: "fuel_rate", 0x62: "actual_torque_pct", 0x63: "ref_torque",
    0x9A: "hybrid_ev_system",
}


class Elm:
    def __init__(self, port: str):
        self.s = serial.Serial(port, 115200, timeout=0.2)

    def cmd(self, c: str, wait: float = 3.0) -> str:
        self.s.reset_input_buffer()
        self.s.write((c + "\r").encode())
        buf, end = b"", time.time() + wait
        while time.time() < end and not buf.endswith(b">"):
            buf += self.s.read(256)
        return buf.decode(errors="replace").replace(">", "").strip()


def lines_by_ecu(resp: str, mode_echo: str) -> dict:
    """'7E8 06 41 00 BE 3F A8 13' → {'7E8': [0xBE, 0x3F, 0xA8, 0x13]} (single-frame replies)."""
    # the adapter may return all frames on one line, so split on the reply headers
    out = {}
    for ecu, body in re.findall(r"(7E[89A-F])\s+((?:[0-9A-F]{2}\s*)+?)(?=7E[89A-F]\s|$)", resp):
        parts = body.split()
        if len(parts) >= 3 and parts[2] == mode_echo:
            out[ecu] = [int(b, 16) for b in parts[3:]]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=DEFAULT_PORT)
    ap.add_argument("--seconds", type=float, default=10, help="ATMA sniff duration")
    a = ap.parse_args()

    elm = Elm(a.port)
    for c in ["ATZ", "ATE0", "ATL0", "ATS1", "ATH1", "ATSP0"]:
        elm.cmd(c, wait=2.0)
    print("ELM:", elm.cmd("ATI"), "| battery", elm.cmd("ATRV"))

    print("\n== 0100 (auto-detect) ==")
    r = elm.cmd("0100", wait=8.0)
    print(r)
    print("protocol:", elm.cmd("ATDPN"), elm.cmd("ATDP"))

    # supported-PID bitmaps per ECU
    supported = collections.defaultdict(set)
    for base in range(0x00, 0xC0, 0x20):
        got = lines_by_ecu(elm.cmd(f"01{base:02X}"), f"{base:02X}")
        if not got:
            break
        for ecu, data in got.items():
            bits = int.from_bytes(bytes(data[:4]), "big")
            for i in range(32):
                if bits & (1 << (31 - i)):
                    supported[ecu].add(base + i + 1)
    print("\n== ECUs answering Mode 01 / supported PIDs ==")
    for ecu, pids in sorted(supported.items()):
        print(f"{ecu}: " + ", ".join(f"{p:02X}{'('+PID_NAMES[p]+')' if p in PID_NAMES else ''}"
                                     for p in sorted(pids) if p % 0x20))

    print("\n== current values (raw) ==")
    for p in sorted(set().union(*supported.values()) if supported else []):
        if p % 0x20 == 0:
            continue
        print(f"01{p:02X} {PID_NAMES.get(p, ''):18s} {elm.cmd(f'01{p:02X}').replace(chr(13), ' | ')}")

    print("\n== VIN (0902) ==")
    print(elm.cmd("0902", wait=4.0))

    print(f"\n== passive ATMA sniff, {a.seconds:.0f}s ==")
    for c in ["ATSP6", "ATCAF0"]:
        elm.cmd(c)
    elm.s.write(b"ATMA\r")
    counts, end, buf = collections.Counter(), time.time() + a.seconds, b""
    while time.time() < end:
        buf += elm.s.read(4096)
        *done, buf = buf.split(b"\r")
        for ln in done:
            parts = ln.decode(errors="replace").split()
            if parts and re.fullmatch(r"[0-9A-F]{3}", parts[0]):
                counts[parts[0]] += 1
    elm.s.write(b"\r")          # any char stops ATMA
    time.sleep(0.3)
    elm.cmd("ATCAF1")
    if counts:
        print(f"{sum(counts.values())} frames, {len(counts)} IDs:")
        for cid, n in sorted(counts.items()):
            print(f"  {cid}: {n / a.seconds:6.1f} Hz")
    else:
        print("no broadcast frames — port is gated (gateway); use Mode-01 polling only")


if __name__ == "__main__":
    sys.exit(main())
