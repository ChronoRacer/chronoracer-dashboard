#!/usr/bin/env python3
"""
uds_scan.py — find which modules answer physically-addressed diagnostic requests.

For every 11-bit request ID 0x700..0x7F7 (reply expected on ID+8) it sends one
read-only request: UDS 0x22 ReadDataByIdentifier F190 (VIN). Any reply — data or a
negative response (7F 22 xx) — proves a module lives there. Nothing is written,
no session is changed.

    ./venv/bin/python tools/uds_scan.py --port /dev/serial/by-id/...  [--start 700 --end 7F7]
"""
import argparse
import re
import sys
import time

import serial

NRC = {0x11: "serviceNotSupported", 0x12: "subFunctionNotSupported", 0x13: "badLength",
       0x22: "conditionsNotCorrect", 0x31: "requestOutOfRange", 0x33: "securityAccessDenied",
       0x7F: "serviceNotSupportedInActiveSession"}


class Elm:
    def __init__(self, port):
        self.s = serial.Serial(port, 115200, timeout=0.1)

    def cmd(self, c, wait=2.0):
        self.s.reset_input_buffer()
        self.s.write((c + "\r").encode())
        buf, end = b"", time.time() + wait
        while time.time() < end and not buf.endswith(b">"):
            buf += self.s.read(256)
        return buf.decode(errors="replace").replace(">", "").strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--start", default="700")
    ap.add_argument("--end", default="7F7")
    ap.add_argument("--req", default="22F190", help="read-only request to send")
    a = ap.parse_args()

    elm = Elm(a.port)
    for c in ["ATZ", "ATE0", "ATL0", "ATS1", "ATH1", "ATSP6", "ATCAF1", "ATST19"]:  # ATST19 ≈ 100 ms timeout
        elm.cmd(c)

    found = []
    for req in range(int(a.start, 16), int(a.end, 16) + 1):
        rsp = req + 8
        elm.cmd(f"ATSH{req:03X}", 1.0)
        elm.cmd(f"ATCRA{rsp:03X}", 1.0)
        r = elm.cmd(a.req, 1.5)
        frames = re.findall(rf"{rsp:03X}((?:\s+[0-9A-F]{{2}})+)", r)
        if not frames:
            continue
        data = " ".join(f.strip() for f in frames)
        b = data.split()
        note = ""
        if len(b) >= 4 and b[1] == "7F":
            note = "negative: " + NRC.get(int(b[3], 16), b[3])
        elif "62" in b[:3]:
            hexs = [x for x in b if len(x) == 2]
            try:
                i = hexs.index("F1")
                note = "VIN? " + bytes(int(x, 16) for x in hexs[i + 2:] if int(x, 16) >= 0x20 and int(x, 16) < 0x7F).decode()
            except ValueError:
                note = "positive"
        print(f"{req:03X} -> {rsp:03X}: {data}   {note}", flush=True)
        found.append(req)

    elm.cmd("ATCRA")   # back to defaults
    elm.cmd("ATD")
    print(f"\n{len(found)} modules answered: " + ", ".join(f"{x:03X}" for x in found))


if __name__ == "__main__":
    sys.exit(main())
