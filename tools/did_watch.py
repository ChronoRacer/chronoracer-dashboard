#!/usr/bin/env python3
"""
did_watch.py — re-read every DID a full scan found on chosen modules, over and
over, and log each value change. Read-only (same guard as full_scan.py).
Survives the car being switched off: no reply → wait and retry, adapter gone →
reopen. Built to watch the fuel level appear while refuelling.

    ./venv/bin/python tools/did_watch.py --scan obd_logs/corolla_2026-10-06_fullscan.txt \
        --modules 7C0,700,7D2 --out obd_logs/fuel_watch_$(date +%F_%H%M).csv
"""
import argparse
import csv
import pathlib
import re
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from tools.full_scan import Elm, classify, spaced  # noqa: E402
from backend.data_sources.toyota_poll_service import resolve_port  # noqa: E402


def dids_from_scan(path, modules):
    out = []
    for ln in open(path):
        m = re.match(r"^([0-9A-F]{3}) (22[0-9A-F]{4}): ", ln)
        if m and int(m.group(1), 16) in modules and not m.group(2).endswith("00"):
            out.append((int(m.group(1), 16), m.group(2)))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan", required=True)
    ap.add_argument("--modules", default="7C0")
    ap.add_argument("--out", required=True)
    ap.add_argument("--minutes", type=float, default=60)
    a = ap.parse_args()
    mods = {int(x, 16) for x in a.modules.split(",")}
    items = dids_from_scan(a.scan, mods)
    print(f"watching {len(items)} DIDs on {a.modules}", flush=True)

    last, end, elm = {}, time.time() + a.minutes * 60, None
    with open(a.out, "a", newline="", buffering=1) as f:
        w = csv.writer(f)
        if f.tell() == 0:
            w.writerow(["time", "module", "did", "hex"])
        while time.time() < end:
            try:
                if elm is None:
                    port = resolve_port("")
                    if not port:
                        raise OSError("no adapter")
                    elm = Elm(port)
                    elm.init()
                got, t0 = 0, time.time()
                for h, req in items:
                    kind, val = classify(elm.ask(h, req, 0.5), req)
                    if kind != "ok":
                        continue
                    got += 1
                    if last.get((h, req)) != val:
                        last[(h, req)] = val
                        w.writerow([time.strftime("%H:%M:%S"), f"{h:03X}", req[2:], spaced(val)])
                print(f"{time.strftime('%H:%M:%S')} cycle {time.time() - t0:.1f}s, {got}/{len(items)} answered",
                      flush=True)
                if got == 0:
                    time.sleep(3)            # car asleep: keep trying
            except Exception as e:
                print(f"{time.strftime('%H:%M:%S')} {e}", flush=True)
                try:
                    elm and elm.s.close()
                except Exception:
                    pass
                elm = None
                time.sleep(3)


if __name__ == "__main__":
    sys.exit(main())
