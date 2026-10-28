#!/usr/bin/env python3
"""
kwp21_record.py — repeatedly read Toyota service-0x21 local IDs from chosen modules
and log every reply to CSV (t, module, lid, hex). Read-only. Used to find which
bytes move with steering / brake / throttle while the driver follows a script.

    ./venv/bin/python tools/kwp21_record.py --port ... --seconds 90 --out obd_logs/rec.csv \
        7B0:03,04*,05,06 7A1:07,08,0A
"""
import argparse
import csv
import re
import sys
import time

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from uds_scan import Elm


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True)
    ap.add_argument("--seconds", type=float, default=90)
    ap.add_argument("--out", required=True)
    ap.add_argument("targets", nargs="+", help="MOD:lid,lid,...  (hex)")
    a = ap.parse_args()

    targets = []
    for t in a.targets:
        mod, lids = t.split(":")
        # "04*" = multi-frame reply: don't use the one-reply shortcut for it
        targets += [(int(mod, 16), int(l.rstrip("*"), 16), l.endswith("*")) for l in lids.split(",")]

    elm = Elm(a.port)
    for c in ["ATZ", "ATE0", "ATL0", "ATS0", "ATH0", "ATSP6", "ATCAF1", "ATST19"]:
        elm.cmd(c)
    cur, t0, n = None, time.time(), 0
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t", "mod", "lid", "hex"])
        while time.time() - t0 < a.seconds:
            for mod, lid, multi in targets:
                if mod != cur:
                    elm.cmd(f"ATSH{mod:03X}", 1.0)
                    elm.cmd(f"ATCRA{mod + 8:03X}", 1.0)
                    cur = mod
                r = elm.cmd(f"21{lid:02X}" + ("" if multi else "1"), 1.0)   # trailing "1": one reply, no ATST wait
                # ATH0/ATS0 + CAF1: single frame → "6103...", multi-frame → "00A\r0:6104...\r1:..."
                body = "".join(re.sub(r"^[0-9A-F]:", "", ln.strip()) for ln in r.splitlines()
                               if re.fullmatch(r"([0-9A-F]:)?[0-9A-F]+", ln.strip()) and len(ln.strip()) > 3)
                i = body.find(f"61{lid:02X}")
                if i >= 0:
                    w.writerow([f"{time.time() - t0:.2f}", f"{mod:03X}", f"{lid:02X}", body[i + 4:]])
                    n += 1
            f.flush()
    elm.cmd("ATCRA"); elm.cmd("ATD")
    print(f"{n} replies in {a.seconds:.0f}s → {a.out}")


if __name__ == "__main__":
    sys.exit(main())
