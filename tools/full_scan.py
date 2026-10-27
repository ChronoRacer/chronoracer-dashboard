#!/usr/bin/env python3
"""
full_scan.py — read-only sweep of everything the Corolla answers on the OBD port.

Stages (each appends to one report, so a stopped run still leaves results):
  modules   which physical IDs 0x700..0x7F7 answer at all (UDS 0x22 F190)
  mode01    every Mode-01 PID the supported-PID bitmaps announce, via 7DF
  mode09    vehicle information (VIN, calibration IDs, ECU names)
  svc21     Toyota service 0x21, local IDs 00..FF, on every module found
  svc22     UDS 0x22 DIDs on modules that accept the service, in --ranges

SAFETY: every command goes through _guard(), which only lets through adapter
commands (AT…) and the read services 01, 09, 21, 22. Anything else raises
before a byte reaches the car — no writes, no session or security changes.

Stop the dash first: tools/dash_pause.sh pause (then resume).
    ./venv/bin/python tools/full_scan.py --out obd_logs/fullscan_$(date +%F_%H%M).txt
"""
import argparse
import re
import sys
import time
import pathlib

import serial

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from backend.data_sources.toyota_poll_service import resolve_port  # noqa: E402

_ALLOWED = re.compile(r"^(AT[A-Z0-9 ]+|0[19][0-9A-F]{2,12}\d?|21[0-9A-F]{2}\d?|22[0-9A-F]{4}\d?)$")
NRC = {0x10: "generalReject", 0x11: "serviceNotSupported", 0x12: "subFunctionNotSupported",
       0x13: "badLength", 0x14: "responseTooLong", 0x22: "conditionsNotCorrect",
       0x31: "requestOutOfRange", 0x33: "securityAccessDenied",
       0x7F: "serviceNotSupportedInActiveSession"}
# DID ranges worth a look on a Toyota UDS module (identification, OBD mirror,
# and the low/vendor blocks where live data usually sits).
DEFAULT_RANGES = "0000-03FF,1000-13FF,1F00-1FFF,2000-20FF,A000-A0FF,F100-F1FF,F400-F4FF"


def _guard(cmd: str) -> str:
    if not _ALLOWED.match(cmd):
        raise ValueError(f"refused non-read command {cmd!r}")
    return cmd


class Elm:
    def __init__(self, port):
        self.s = serial.Serial(port, 115200, timeout=0)
        try:
            self.s.set_low_latency_mode(True)
        except Exception:
            pass
        self.header = None

    def send(self, cmd, timeout=1.0):
        self.s.reset_input_buffer()
        self.s.write((_guard(cmd) + "\r").encode())
        buf, end = b"", time.monotonic() + timeout
        while time.monotonic() < end:
            n = self.s.in_waiting
            if n:
                buf += self.s.read(n)
                if buf.endswith(b">"):
                    break
            else:
                time.sleep(0.001)
        return buf.decode(errors="replace").replace(">", "").strip()

    def init(self, headers=False):
        self.s.write(b"\r"); time.sleep(0.3); self.s.reset_input_buffer()
        if "ELM327" not in self.send("ATZ", 2.5):
            sys.exit("ELM init failed")
        for c in ["ATE0", "ATL0", "ATS0", "ATH1" if headers else "ATH0", "ATSP6", "ATCAF1", "ATAT2", "ATST19"]:
            self.send(c)
        self.header = None

    def ask(self, header, req, timeout=1.0):
        if header != self.header:
            self.send(f"ATSH{header:03X}")
            self.header = header
        r = self.send(req, timeout)
        if re.search(r"7F" + req[:2] + r"78", r.replace(" ", "")):   # NRC 78 = response pending
            r += self._wait_more(timeout * 3)
        return r

    def _wait_more(self, timeout):
        buf, end = b"", time.monotonic() + timeout
        while time.monotonic() < end and not buf.endswith(b">"):
            n = self.s.in_waiting
            buf += self.s.read(n) if n else b""
            time.sleep(0.002)
        return buf.decode(errors="replace").replace(">", "")


def body(resp):
    """ELM text (headers off) → one hex string, multi-frame indices stripped."""
    out = ""
    for ln in resp.upper().replace("\n", "\r").split("\r"):
        ln = ln.strip().replace(" ", "")
        if len(ln) > 2 and ln[1] == ":":
            ln = ln[2:]
        if ln and re.fullmatch(r"[0-9A-F]+", ln) and len(ln) > 3:
            out += ln
    return out


def classify(resp, req):
    """→ ('ok', hexdata) | ('nrc', name) | ('none', text)"""
    b = body(resp)
    echo = f"{int(req[:2], 16) + 0x40:02X}{req[2:].upper()}"
    i = b.find(echo)
    while i >= 0 and i % 2:
        i = b.find(echo, i + 1)
    if i >= 0:
        return "ok", b[i + len(echo):]
    m = re.search(r"7F" + req[:2] + r"([0-9A-F]{2})", b)
    if m:
        code = int(m.group(1), 16)
        return "nrc", NRC.get(code, f"0x{code:02X}")
    return "none", resp.strip().replace("\r", " ")[:40]


def spaced(h):
    return " ".join(h[i:i + 2] for i in range(0, len(h), 2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--stages", default="modules,mode01,mode09,svc21,svc22")
    ap.add_argument("--modules", help="skip discovery: comma-separated hex request IDs")
    ap.add_argument("--ranges", default=DEFAULT_RANGES)
    a = ap.parse_args()

    port = resolve_port("")
    if not port:
        sys.exit("no vLinker on USB")
    elm = Elm(port)
    elm.init()
    rep = open(a.out, "a", buffering=1)
    t_start = time.monotonic()

    def say(line=""):
        rep.write(line + "\n")
        print(line, flush=True)

    say(f"# full_scan {time.strftime('%F %T')}  battery {elm.send('ATRV')}")
    stages = a.stages.split(",")

    # ── modules ──────────────────────────────────────────────────────────────
    found = {}                                    # header → NRC/ok for 22F190
    if a.modules:
        found = {int(x, 16): "given" for x in a.modules.split(",")}
    elif "modules" in stages:
        say("\n== modules (22 F190 on 700..7F7) ==")
        for h in range(0x700, 0x7F8):
            if h == 0x7DF:
                continue
            kind, val = classify(elm.ask(h, "22F190", 0.3), "22F190")
            if kind != "none":
                found[h] = val if kind == "nrc" else "VIN " + bytes.fromhex(val).decode(errors="replace")
                say(f"{h:03X}: {found[h]}")
        say(f"-> {len(found)} modules: {', '.join(f'{h:03X}' for h in found)}")

    # ── Mode 01 via 7DF, headers on to see who answers ──────────────────────
    if "mode01" in stages:
        say("\n== Mode 01 via 7DF (all responders) ==")
        elm.init(headers=True)
        supported, base = set(), 0
        while base <= 0xE0:
            r = elm.send(f"01{base:02X}", 0.5) if elm.header == 0x7DF else elm.ask(0x7DF, f"01{base:02X}", 0.5)
            more = False
            for m in re.finditer(r"(7E[0-9A-F])[0-9A-F]{2}41" + f"{base:02X}" + r"([0-9A-F]{8})", r.replace(" ", "").replace("\r", "")):
                bits = int(m.group(2), 16)
                for i in range(32):
                    if bits & (1 << (31 - i)):
                        supported.add(base + i + 1)
                more |= bool(bits & 1)
            if not more:
                break
            base += 0x20
        for pid in sorted(supported):
            if pid % 0x20 == 0:
                continue
            r = elm.ask(0x7DF, f"01{pid:02X}", 0.4)
            say(f"01{pid:02X}  " + " | ".join(x.strip() for x in r.split("\r") if x.strip()))
        elm.init()

    # ── Mode 09 ──────────────────────────────────────────────────────────────
    if "mode09" in stages:
        say("\n== Mode 09 via 7DF ==")
        elm.init(headers=True)
        for pid in ("00", "02", "04", "06", "08", "0A", "0B", "0D"):
            r = elm.ask(0x7DF, f"09{pid}", 1.0)
            say(f"09{pid}  " + " | ".join(x.strip() for x in r.split("\r") if x.strip()))
        elm.init()

    # ── service 0x21 ─────────────────────────────────────────────────────────
    if "svc21" in stages:
        for h in sorted(found):
            say(f"\n== {h:03X} service 21 ==")
            kind, val = classify(elm.ask(h, "2100", 0.3), "2100")
            if kind == "nrc" and val == "serviceNotSupported":
                say("service not supported")
                continue
            n = 0
            for lid in range(0x100):
                req = f"21{lid:02X}"
                kind, val = classify(elm.ask(h, req, 0.5), req)
                if kind == "ok":
                    say(f"{h:03X} {req}: {spaced(val)}")
                    n += 1
            say(f"-> {n} local IDs")

    # ── service 0x22 ─────────────────────────────────────────────────────────
    if "svc22" in stages:
        ranges = [tuple(int(x, 16) for x in r.split("-")) for r in a.ranges.split(",")]
        for h in sorted(found):
            if found[h] == "serviceNotSupported":
                continue
            say(f"\n== {h:03X} service 22, {a.ranges} ==")
            n, nrcs, dead = 0, {}, False
            for lo, hi in ranges:
                if dead:
                    break
                for did in range(lo, hi + 1):
                    req = f"22{did:04X}"
                    kind, val = classify(elm.ask(h, req, 0.5), req)
                    if kind == "ok":
                        say(f"{h:03X} {req}: {spaced(val)}")
                        n += 1
                    elif kind == "nrc" and val not in ("requestOutOfRange",):
                        nrcs[val] = nrcs.get(val, 0) + 1
                        if nrcs[val] <= 3:
                            say(f"{h:03X} {req}: NRC {val}")
                    if kind == "nrc" and val == "serviceNotSupported":
                        dead = True
                        break
            say(f"-> {n} DIDs, other NRCs {nrcs or 'none'}")

    say(f"\n# done in {time.monotonic() - t_start:.0f} s")
    elm.s.close()


if __name__ == "__main__":
    sys.exit(main())
