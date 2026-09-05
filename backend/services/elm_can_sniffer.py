"""
ElmCanSnifferService — passive CAN sniffing of the Mazda MX-5 NC's OBD-port
broadcast bus *through the existing ELM327 adapter* (vLinker FS), using monitor
mode (ATMA). No extra CAN hardware needed — it reuses the OBD port already wired.

This is the "plug in and it works" path for the chassis signals generic OBD PIDs
can't give (brake pressure, steering, wheel speeds) PLUS the engine signals that
ride the same broadcast frames (RPM/coolant/throttle/intake/speed/accel). It is
an ALTERNATIVE to the polling OBDService (both own the same serial port, so only
one runs — selected by config.OBD_MODE). Monitor mode does NOT expose engine_load
(not broadcast); use poll mode if you need that.

Init handshake (verified on the vLinker FS, ELM327 v2.3):
  ATZ ATE0 ATL0 ATS1 ATH1 ATCAF0 ATSP6  → then ATMA streams raw frames.
Each frame line (headers on, CAN auto-format off, 11-bit) looks like:
  "201 1F 40 00 00 13 88 32 00"  →  id=0x201, data=[1F 40 00 00 13 88 32 00]

⚠️ The NC CAN IDs/decoders live in can_obd_service._DECODERS — community
   reverse-engineered, VERIFY ON CAR with a candump/log before trusting.
"""

import threading
import time
from typing import Optional

from services.telemetry_bus import TelemetryBus
from services.can_obd_service import _DECODERS

# ELM327 init sequence (each must return OK / a prompt).
_INIT_CMDS = ["ATZ", "ATE0", "ATL0", "ATS1", "ATH1", "ATCAF0", "ATSP6"]

_STALE_SECS = 4.0   # no valid frame for this long → re-init the link
_SKIP_TOKENS = {"NODATA", "SEARCHING", "STOPPED", "BUFFERFULL",
                "CANERROR", "ERROR", "?", "OK", "UNABLETOCONNECT"}

# ── Diagnostic (request-only) PIDs, time-shared into the monitor stream ───────
# These are NOT broadcast on CAN — the ECU only sends them in reply to a Mode-01
# request. Every _DIAG_PERIOD we briefly leave ATMA, ask for them, publish, and
# resume monitor. Cadence is short-ish (diagnostics change slowly) while the
# broadcast blackout stays small: each PID that answers returns in ~50-100 ms and
# _send() returns as soon as it sees the ">" prompt; only NODATA PIDs cost the
# full per-PID timeout below.
_DIAG_PERIOD = 12.0
_DIAG_PID_TIMEOUT = 0.4   # per-PID reply deadline (CAN replies are fast)
# The NC's generic OBD-II doesn't expose every PID we ask for; each unsupported
# one costs the full timeout with ATMA suspended (RPM/speed/etc. frozen). After a
# PID returns NODATA this many polls running, stop asking it — but re-probe every
# _DIAG_REPROBE_EVERY polls so a channel that appears after engine start recovers.
_DIAG_NODATA_MAX = 3
_DIAG_REPROBE_EVERY = 20

def _trim(d):  return (d[0] - 128) * 100.0 / 128.0
# pid -> fn(data_bytes) -> {sensor_key: value}
_DIAG_PIDS = [
    ("06", lambda d: {"obd_short_fuel_trim": _trim(d)}),
    ("07", lambda d: {"obd_long_fuel_trim":  _trim(d)}),
    ("03", lambda d: {"obd_fuel_status":     float(d[0])}),
    ("04", lambda d: {"obd_engine_load":     d[0] * 100.0 / 255.0}),
    ("44", lambda d: {"obd_lambda_cmd":      (d[0] * 256 + d[1]) / 32768.0}),
    ("34", lambda d: {"obd_lambda_o2":       (d[0] * 256 + d[1]) / 32768.0,
                      "obd_o2_current":      (d[2] * 256 + d[3]) / 256.0 - 128.0}),
    ("0B", lambda d: {"obd_map":             float(d[0])}),
    ("33", lambda d: {"obd_baro":            float(d[0])}),
    ("0E", lambda d: {"obd_timing_adv":      d[0] / 2.0 - 64.0}),
    ("42", lambda d: {"obd_module_voltage":  (d[0] * 256 + d[1]) / 1000.0}),
    ("10", lambda d: {"obd_maf":             (d[0] * 256 + d[1]) / 100.0}),
]


def _pid_data(resp: str, pid: str):
    """Pull the data bytes following '41 <pid>' out of an ELM reply (headers off).
    Returns a list of ints, or None if no positive response."""
    toks = [t.upper() for t in resp.replace("\r", " ").split()
            if len(t) == 2 and all(c in "0123456789ABCDEFabcdef" for c in t)]
    tag = pid.upper()
    for i in range(len(toks) - 1):
        if toks[i] == "41" and toks[i + 1] == tag:
            return [int(x, 16) for x in toks[i + 2:]]
    return None


class ElmCanSnifferService:
    def __init__(self, bus: TelemetryBus, port: str, baudrate: int = 115200):
        self._bus       = bus
        self._port      = port
        self._baudrate  = baudrate
        self._running   = False
        self._connected = None   # None → first _set_connected always emits
        self._ser = None
        self._thread: Optional[threading.Thread] = None
        # Diagnostic-poll adaptive skip: consecutive NODATA count per PID, and a
        # poll counter used to periodically re-probe skipped PIDs.
        self._diag_nodata: dict[str, int] = {}
        self._diag_poll_n = 0

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run, name="ElmCanSniffer", daemon=True)
        self._thread.start()
        print(f"[ElmCanSniffer] started (monitor mode on {self._port})")

    def stop(self) -> None:
        # Signal the reader and let IT close the port from its own thread. The
        # read timeout (0.2 s) makes the loop notice _running quickly; touching
        # the serial handle from here would race the in-flight read/close.
        self._running = False
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=2.0)
        self._set_connected(False)

    # ── main loop ────────────────────────────────────────────────────────────
    def _run(self) -> None:
        import serial
        while self._running:
            errored = False
            try:
                self._ser = serial.Serial(self._port, self._baudrate, timeout=0.2)
                if not self._init_elm(self._ser):
                    raise RuntimeError("ELM init failed")
                self._monitor(self._ser)   # returns cleanly on the stale watchdog
            except Exception as e:
                errored = True
                if self._running:
                    print(f"[ElmCanSniffer] {e} — retry in 5s")
                self._set_connected(False)
            finally:
                # Always close before the next iteration re-opens the port — the
                # stale-watchdog path returns without raising, so relying on the
                # except branch alone leaked an FD every ~4 s with the engine off.
                try:
                    if self._ser:
                        self._ser.close()
                except Exception:
                    pass
                self._ser = None
            if errored and self._running:
                time.sleep(5.0)

    def _send(self, ser, cmd: str, timeout: float) -> str:
        ser.reset_input_buffer()
        ser.write((cmd + "\r").encode())
        deadline = time.monotonic() + timeout
        resp = ""
        while time.monotonic() < deadline:
            chunk = ser.read(64).decode(errors="replace")
            resp += chunk
            if ">" in chunk:
                break
        return resp

    def _init_elm(self, ser) -> bool:
        # Break out of any lingering monitor mode (a prior session may have left
        # ATMA running → the first byte just returns "STOPPED") and flush.
        ser.write(b"\r")
        time.sleep(0.3)
        ser.reset_input_buffer()

        for cmd in _INIT_CMDS:
            resp = self._send(ser, cmd, 2.0 if cmd == "ATZ" else 1.0)
            up = resp.upper()
            if cmd == "ATZ":
                if "ELM327" not in up:
                    # One retry: a "STOPPED" here means we just broke a monitor.
                    resp = self._send(ser, "ATZ", 2.0)
                    if "ELM327" not in resp.upper():
                        print(f"[ElmCanSniffer] ATZ unexpected: {resp!r}")
                        return False
            elif "OK" not in up and ">" not in up:
                print(f"[ElmCanSniffer] {cmd} unexpected: {resp!r}")
                return False
        # Enter monitor-all mode (streams until any byte is sent).
        ser.reset_input_buffer()
        ser.write(b"ATMA\r")
        return True

    def _monitor(self, ser) -> None:
        # Announce a known status immediately (waiting for frames = disconnected
        # until the car's bus actually streams).
        if self._connected is None:
            self._set_connected(False)
        last_frame = time.monotonic()
        # First diagnostic burst ~8 s after monitor starts (quick confirmation),
        # then every _DIAG_PERIOD.
        last_diag = time.monotonic() - _DIAG_PERIOD + 8.0
        buf = ""
        while self._running:
            if time.monotonic() - last_diag >= _DIAG_PERIOD:
                self._poll_diag(ser)
                last_diag = time.monotonic()
                last_frame = last_diag   # don't let the poll gap trip the watchdog
                buf = ""
                continue
            try:
                # ELM327 streams frames terminated by CR (\r); with ATL0 there is
                # NO LF, so ser.readline() (splits on \n) would block until timeout
                # and hand back every frame glued into one blob — read raw bytes
                # and split on \r ourselves.
                chunk = ser.read(max(1, ser.in_waiting))
            except Exception:
                return
            now = time.monotonic()
            if chunk:
                buf += chunk.decode(errors="replace")
                if "\r" in buf:
                    parts = buf.split("\r")
                    buf = parts[-1]            # keep trailing partial frame
                    for line in parts[:-1]:
                        line = line.strip()
                        if not line:
                            continue
                        if "BUFFER" in line.upper():
                            # ELM serial fell behind on the busy NC bus — restart
                            # monitor in place (≪ a full ATZ reconnect).
                            self._restart_monitor(ser)
                            buf = ""
                            last_frame = now
                            break
                        if self._handle_line(line):
                            last_frame = now
                            if not self._connected:
                                self._set_connected(True)
                if len(buf) > 4096:          # runaway partial → drop it
                    buf = ""
            # Watchdog: stream dead (no car / unplugged / overrun lockup).
            if now - last_frame > _STALE_SECS:
                if self._connected:
                    print("[ElmCanSniffer] no frames — re-initialising link")
                self._set_connected(False)
                return   # bubble up → _run reconnects/re-inits

    def _poll_diag(self, ser) -> None:
        """Time-share: leave ATMA, request the diagnostic (request-only) PIDs —
        fuel trims, lambda, fuel status, MAP/baro, timing, load — publish each,
        then resume monitor. ~1×/min so the broadcast blackout stays tiny. Always
        re-enters ATMA (even on error) so a failed poll can't kill the stream."""
        got = 0
        self._diag_poll_n += 1
        reprobe = (self._diag_poll_n % _DIAG_REPROBE_EVERY == 0)
        try:
            ser.write(b"\r")               # break ATMA → command mode
            time.sleep(0.1)
            ser.reset_input_buffer()
            # Monitor runs with ATCAF0 (raw frames) + ATH1. Mode-01 PID requests
            # need CAN auto-formatting ON so the ELM builds the request frame and
            # reassembles the ISO-TP reply into a clean "41 <pid> <data...>";
            # headers OFF keeps the reply parseable by _pid_data.
            self._send(ser, "ATCAF1", 0.5)   # CAN auto-format on for PID requests
            self._send(ser, "ATH0", 0.5)     # headers off → clean PID replies
            for pid, fn in _DIAG_PIDS:
                # Skip PIDs the ECU has repeatedly refused (each unsupported one
                # costs a full timeout with the broadcast stream frozen), but
                # re-probe them occasionally in case the channel appears later.
                if self._diag_nodata.get(pid, 0) >= _DIAG_NODATA_MAX and not reprobe:
                    continue
                resp = self._send(ser, "01" + pid, _DIAG_PID_TIMEOUT)
                data = _pid_data(resp, pid)
                if not data:
                    self._diag_nodata[pid] = self._diag_nodata.get(pid, 0) + 1
                    continue
                self._diag_nodata[pid] = 0   # responded — keep polling it
                try:
                    for key, val in fn(data).items():
                        self._bus.publish(f"sensor/{key}", float(val))
                        got += 1
                except (IndexError, ValueError, TypeError):
                    continue
        except Exception as e:
            print(f"[ElmCanSniffer] diag poll error: {e}")
        finally:
            try:
                self._send(ser, "ATCAF0", 0.5)   # back to raw-frame mode for ATMA
                self._send(ser, "ATH1", 0.5)     # restore headers for monitor parse
                ser.reset_input_buffer()
                ser.write(b"ATMA\r")             # resume monitor
            except Exception:
                pass
        if got:
            print(f"[ElmCanSniffer] diag poll: {got} channels")

    def _restart_monitor(self, ser) -> None:
        """Quick in-place ATMA restart after a BUFFER FULL — no full re-init."""
        try:
            ser.write(b"\r")        # break out of ATMA
            time.sleep(0.05)
            ser.reset_input_buffer()
            ser.write(b"ATMA\r")
        except Exception:
            pass

    def _handle_line(self, line: str) -> bool:
        """Parse one ATMA frame line → decode → publish. Returns True if it was a
        real CAN frame we recognised."""
        if not line:
            return False
        compact = line.replace(" ", "").upper()
        if compact in _SKIP_TOKENS or "SEARCHING" in compact:
            return False
        toks = line.split()
        if len(toks) < 2:
            return False
        try:
            arb = int(toks[0], 16)
        except ValueError:
            return False
        dec = _DECODERS.get(arb)
        if dec is None:
            return False
        try:
            data = bytes(int(t, 16) for t in toks[1:])
        except ValueError:
            return False
        for key, val in dec(data).items():
            self._bus.publish(f"sensor/{key}", float(val))
        return True

    def _set_connected(self, ok: bool) -> None:
        if ok == self._connected:
            return
        self._connected = ok
        self._bus.publish("event/obd_status", {
            "connected": ok,
            "state":     "connected" if ok else "disconnected",
            "via":       "elm-monitor",
            "port":      self._port,
            "ts":        time.time(),
        })
        print(f"[ElmCanSniffer] {'connected — frames flowing' if ok else 'disconnected'}")
