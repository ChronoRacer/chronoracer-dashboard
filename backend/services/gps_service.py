"""
GPS service — reads position from SIM7600G-H via AT commands on /dev/ttyUSB2.

ModemSerialWorker   — single daemon thread owns the serial port; command queue
                      serialises AT commands from any caller (GPS + future signal-strength).
GPSService          — polls AT+CGNSSINFO every poll_interval seconds, publishes on bus.
                      Falls back to AT+CGPSINFO if CGNSSINFO unsupported (older firmware).
SimulatedGPSService — circular-track sim used when --sim flag is active.

Bus topics published
────────────────────
  sensor/gps_latitude   float  decimal degrees (+ = N)
  sensor/gps_longitude  float  decimal degrees (+ = E)
  sensor/gps_speed      float  km/h
  sensor/gps_heading    float  degrees 0-360
  sensor/gps_altitude   float  metres
  sensor/gps_hdop       float  horizontal dilution of precision (lower = better)
  sensor/gps_sats       float  number of GNSS satellites used
  event/gps_fix         dict   {fix: bool, quality: int, sats: int, hdop: float}
                               quality: 0=no fix, 1=2D, 2=3D
"""

import math
import queue
import threading
import time
from typing import Optional

from services.telemetry_bus import TelemetryBus


# ── ModemSerialWorker ─────────────────────────────────────────────────────────

class ModemSerialWorker:
    """
    Single daemon thread that owns /dev/ttyUSB2 exclusively.

    Callers post tuples to _queue:
        (cmd_str, done_event_or_None, result_list_or_None, timeout_secs, callback_or_None)

    The thread sends the command, collects lines until "OK"/"ERROR", stores them in
    result_list, sets done_event, and/or calls callback(lines).

    sync  usage: lines = worker.send_command("AT+CGNSSINFO")
    async usage: worker.send_command_async("AT+CSQ", callback=my_fn)
    """

    _RECONNECT_DELAY = 5.0

    def __init__(self, port: str, baudrate: int, default_timeout: float = 2.0):
        self._port    = port
        self._baud    = baudrate
        self._timeout = default_timeout
        self._queue: queue.Queue = queue.Queue()
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(
            target=self._run,
            name="ModemSerialWorker",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def send_command(self, cmd: str, timeout: float = 2.0) -> list[str]:
        """Blocking. Returns response lines (without echo / OK / ERROR)."""
        ev     = threading.Event()
        result: list[str] = []
        self._queue.put((cmd, ev, result, timeout, None))
        ev.wait(timeout=timeout + 1.0)
        return result

    def send_command_async(self, cmd: str,
                           callback=None, timeout: float = 2.0) -> None:
        """Non-blocking. callback(lines) called from the worker thread."""
        self._queue.put((cmd, None, None, timeout, callback))

    # ── internal ─────────────────────────────────────────────────────────────

    def _run(self) -> None:
        while self._running:
            try:
                self._connect_and_loop()
            except Exception as exc:
                print(f"[ModemSerialWorker] error: {exc} — retry in {self._RECONNECT_DELAY}s")
                time.sleep(self._RECONNECT_DELAY)

    def _connect_and_loop(self) -> None:
        import serial
        with serial.Serial(self._port, self._baud, timeout=self._timeout) as ser:
            ser.reset_input_buffer()
            while self._running:
                try:
                    item = self._queue.get(timeout=1.0)
                except queue.Empty:
                    continue

                cmd, ev, result, t, cb = item if len(item) == 5 else (*item, None)
                lines = self._execute(ser, cmd, t)

                if result is not None:
                    result.extend(lines)
                if ev is not None:
                    ev.set()
                if cb is not None:
                    try:
                        cb(lines)
                    except Exception as e:
                        print(f"[ModemSerialWorker] callback error: {e}")

    def _execute(self, ser, cmd: str, timeout: float) -> list[str]:
        ser.reset_input_buffer()
        ser.write((cmd + "\r\n").encode())
        lines: list[str] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            raw = ser.readline()
            if not raw:
                continue
            line = raw.decode(errors="replace").strip()
            if not line:
                continue
            if line in ("OK", "ERROR", "NO CARRIER"):
                break
            if line.strip() == cmd.strip():  # skip echo
                continue
            lines.append(line)
        return lines


# ── helpers ──────────────────────────────────────────────────────────────────

def _dmm_to_dd(dmm: str) -> float:
    """Convert ddmm.mmmmmm (degrees+decimal minutes) to decimal degrees."""
    val = float(dmm)
    deg = int(val / 100)
    minutes = val - deg * 100.0
    return deg + minutes / 60.0


def _parse_cgnssinfo(lines: list[str]) -> Optional[dict]:
    """
    Parse AT+CGNSSINFO response (SIM7600 extended GNSS info).

    Format:
      +CGNSSINFO: mode,gps_sats_view,gnss_sats_view,gps_sats_used,gnss_sats_used,
                  lat,N/S,lon,E/W,date,time,alt,speed,course,PDOP,HDOP,VDOP

    mode: 0/1=no fix, 2=2D fix, 3=3D fix.
    Returns dict or None on no-fix or parse error.
    """
    for line in lines:
        if not line.startswith("+CGNSSINFO:"):
            continue
        payload = line[len("+CGNSSINFO:"):].strip()
        parts = [p.strip() for p in payload.split(",")]
        if len(parts) < 17:
            return None
        try:
            mode = int(parts[0]) if parts[0] else 0
        except ValueError:
            mode = 0
        if mode < 2:
            return None  # no fix
        lat_raw, ns, lon_raw, ew = parts[5], parts[6], parts[7], parts[8]
        if not lat_raw or not lon_raw:
            return None
        try:
            lat = _dmm_to_dd(lat_raw)
            if ns.upper() == "S":
                lat = -lat
            lon = _dmm_to_dd(lon_raw)
            if ew.upper() == "W":
                lon = -lon
            alt     = float(parts[11]) if parts[11] else 0.0
            # CGNSSINFO course-over-ground speed is in knots — convert to km/h to
            # match the NMEA path (sensor/gps_speed is published as km/h).
            speed   = (float(parts[12]) * 1.852) if parts[12] else 0.0
            heading = float(parts[13]) if parts[13] else 0.0
            hdop    = float(parts[15]) if parts[15] else 99.9
            sats    = int(parts[3])    if parts[3]  else 0
        except (ValueError, IndexError):
            return None
        return {
            "lat": lat, "lon": lon, "alt": alt,
            "speed": speed, "heading": heading,
            "hdop": hdop, "sats": sats,
            "quality": mode - 1,  # 2D fix → quality=1, 3D fix → quality=2
        }
    return None


def _parse_cgpsinfo(lines: list[str]) -> Optional[dict]:
    """
    Parse AT+CGPSINFO response (fallback for older firmware).
    Format: +CGPSINFO: lat,N/S,lon,E/W,date,time,alt,speed,course
    Returns dict or None (no fix / parse error).
    """
    for line in lines:
        if not line.startswith("+CGPSINFO:"):
            continue
        payload = line[len("+CGPSINFO:"):].strip()
        parts = payload.split(",")
        if len(parts) < 9:
            return None
        lat_raw, ns, lon_raw, ew = parts[0], parts[1], parts[2], parts[3]
        if not lat_raw.strip() or not lon_raw.strip():
            return None  # no fix
        try:
            lat = _dmm_to_dd(lat_raw)
            if ns.upper() == "S":
                lat = -lat
            lon = _dmm_to_dd(lon_raw)
            if ew.upper() == "W":
                lon = -lon
            alt     = float(parts[6]) if parts[6].strip() else 0.0
            # CGPSINFO speed is in knots — convert to km/h (matches NMEA path).
            speed   = (float(parts[7]) * 1.852) if parts[7].strip() else 0.0
            heading = float(parts[8]) if parts[8].strip() else 0.0
        except (ValueError, IndexError):
            return None
        return {
            "lat": lat, "lon": lon, "alt": alt,
            "speed": speed, "heading": heading,
            "hdop": 99.9, "sats": 0, "quality": 2,
        }
    return None


def _parse_cgpsstatus(lines: list[str]) -> int:
    """
    Parse AT+CGPSSTATUS response (fallback only).
    Returns quality: 0=no fix, 1=2D fix, 2=3D fix.
    """
    for line in lines:
        low = line.lower()
        if "3d fix" in low:
            return 2
        if "2d fix" in low:
            return 1
        if "not fix" in low or "no fix" in low:
            return 0
    return 0


# ── GPSService ────────────────────────────────────────────────────────────────

class GPSService:
    """Polls SIM7600G-H GPS via AT commands; publishes position on TelemetryBus."""

    def __init__(
        self,
        bus: TelemetryBus,
        modem_worker: ModemSerialWorker,
        poll_interval: float = 1.0,
        quality_threshold: int = 1,
        smooth_alpha: float = 0.35,
    ):
        self._bus               = bus
        self._worker            = modem_worker
        self._poll_interval     = poll_interval
        self._quality_threshold = quality_threshold
        self._smooth_alpha      = smooth_alpha
        self._running           = False
        self._thread: Optional[threading.Thread] = None

        # EMA smoothing state
        self._lat_smoothed: Optional[float] = None
        self._lon_smoothed: Optional[float] = None

        # Track whether firmware supports CGNSSINFO
        self._use_cgnssinfo = True

    def start(self) -> None:
        # Enable GPS session (ignore errors — may already be on)
        try:
            self._worker.send_command("AT+CGPS=1", timeout=3.0)
        except Exception as e:
            print(f"[GPSService] AT+CGPS=1 failed: {e}")
        self._running = True
        self._thread = threading.Thread(
            target=self._poll_loop,
            name="GPSService",
            daemon=True,
        )
        self._thread.start()
        print("[GPSService] started")

    def stop(self) -> None:
        self._running = False
        try:
            self._worker.send_command("AT+CGPS=0", timeout=3.0)
        except Exception:
            pass

    def _poll_loop(self) -> None:
        while self._running:
            t0 = time.monotonic()
            try:
                self._poll_once()
            except Exception as exc:
                print(f"[GPSService] poll error: {exc}")
            elapsed = time.monotonic() - t0
            sleep_for = max(0.0, self._poll_interval - elapsed)
            time.sleep(sleep_for)

    def _poll_once(self) -> None:
        fix_data = None

        if self._use_cgnssinfo:
            lines = self._worker.send_command("AT+CGNSSINFO", timeout=2.0)
            fix_data = _parse_cgnssinfo(lines)
            # Check if command returned anything meaningful; if blank/error, fall back
            if fix_data is None and not any("+CGNSSINFO:" in l for l in lines):
                # Firmware doesn't support CGNSSINFO — switch to fallback permanently
                self._use_cgnssinfo = False
                print("[GPSService] AT+CGNSSINFO unsupported, falling back to AT+CGPSINFO")

        if not self._use_cgnssinfo:
            lines = self._worker.send_command("AT+CGPSINFO", timeout=2.0)
            fix_data = _parse_cgpsinfo(lines)
            if fix_data is not None:
                # Supplement quality from status command
                status_lines = self._worker.send_command("AT+CGPSSTATUS", timeout=2.0)
                fix_data["quality"] = _parse_cgpsstatus(status_lines)

        if fix_data:
            # EMA position smoothing
            if self._smooth_alpha > 0.0:
                if self._lat_smoothed is None:
                    self._lat_smoothed = fix_data["lat"]
                    self._lon_smoothed = fix_data["lon"]
                else:
                    a = self._smooth_alpha
                    self._lat_smoothed = a * fix_data["lat"] + (1 - a) * self._lat_smoothed
                    self._lon_smoothed = a * fix_data["lon"] + (1 - a) * self._lon_smoothed
                fix_data["lat"] = self._lat_smoothed
                fix_data["lon"] = self._lon_smoothed

            self._bus.publish("sensor/gps_latitude",  fix_data["lat"])
            self._bus.publish("sensor/gps_longitude", fix_data["lon"])
            self._bus.publish("sensor/gps_speed",     fix_data["speed"])
            self._bus.publish("sensor/gps_heading",   fix_data["heading"])
            self._bus.publish("sensor/gps_altitude",  fix_data["alt"])
            self._bus.publish("sensor/gps_hdop",      fix_data.get("hdop", 99.9))
            self._bus.publish("sensor/gps_sats",      float(fix_data.get("sats", 0)))

        self._bus.publish("event/gps_fix", {
            "fix":     fix_data is not None,
            "quality": fix_data["quality"] if fix_data else 0,
            "sats":    fix_data.get("sats", 0) if fix_data else 0,
            "hdop":    fix_data.get("hdop", 99.9) if fix_data else 99.9,
        })


# ── NmeaGPSService (ModemManager-friendly) ────────────────────────────────────

def _nmea_checksum_ok(sentence: str) -> bool:
    """Validate the *XX checksum of an NMEA sentence (without leading $)."""
    if "*" not in sentence:
        return False
    body, _, chk = sentence.partition("*")
    try:
        want = int(chk[:2], 16)
    except ValueError:
        return False
    got = 0
    for ch in body:
        got ^= ord(ch)
    return got == want


class NmeaGPSService:
    """
    Reads GPS straight from the modem's NMEA stream (e.g. /dev/ttyUSB1) instead
    of polling AT commands. This is the path to use when ModemManager owns the
    modem's AT ports (so AT+CGNSSINFO on ttyUSB2 would fail with "device busy")
    while keeping the 4G data connection alive.

    On start it asks ModemManager to power the GPS engine in *unmanaged* mode
    (`mmcli --location-enable-gps-unmanaged`), which turns the GNSS hardware on
    but leaves the raw NMEA port free for us to read directly @1 Hz.

    Publishes the exact same bus topics as GPSService.
    """

    def __init__(
        self,
        bus: TelemetryBus,
        nmea_port: str = "/dev/ttyUSB1",
        baudrate: int = 115200,
        quality_threshold: int = 1,
        smooth_alpha: float = 0.35,
        modem_index: str = "any",
    ):
        self._bus               = bus
        self._port              = nmea_port
        self._baudrate          = baudrate
        self._quality_threshold = quality_threshold
        self._smooth_alpha      = smooth_alpha
        self._modem_index       = modem_index
        self._running           = False
        self._thread: Optional[threading.Thread] = None
        self._ser = None        # serial handle (so stop() can close it)

        # EMA smoothing state
        self._lat_smoothed: Optional[float] = None
        self._lon_smoothed: Optional[float] = None

        # Latest values accumulated from the different sentence types.
        self._lat: Optional[float] = None
        self._lon: Optional[float] = None
        self._alt     = 0.0
        self._speed   = 0.0     # km/h
        self._heading = 0.0
        self._hdop    = 99.9
        self._sats    = 0
        self._fix_q   = 0       # 0=no fix, 1=2D, 2=3D
        self._last_publish = 0.0

        # Stream watchdog: if no GGA arrives for _stale_secs, the NMEA feed is
        # dead (cable/module/MM) — publish a no-fix so the dash stops showing a
        # frozen position, and periodically re-enable the modem's GNSS.
        self._last_gga_ts    = 0.0    # monotonic of last GGA seen
        self._stale          = False
        self._last_enable_ts = 0.0    # monotonic of last mmcli enable attempt
        self._stale_secs     = 4.0
        self._reenable_secs  = 30.0

    def start(self) -> None:
        self._enable_modem_gps()
        self._running = True
        self._thread = threading.Thread(
            target=self._read_loop, name="NmeaGPSService", daemon=True
        )
        self._thread.start()
        print(f"[NmeaGPSService] started (reading {self._port})")

    def stop(self) -> None:
        self._running = False
        # Close the port so a blocking readline() returns promptly.
        if self._ser is not None:
            try:
                self._ser.close()
            except Exception:
                pass

    def _enable_modem_gps(self) -> None:
        """Best-effort: ask ModemManager to power the GPS (unmanaged NMEA)."""
        import subprocess
        try:
            r = subprocess.run(
                ["mmcli", "-m", self._modem_index,
                 "--location-enable-gps-unmanaged"],
                capture_output=True, text=True, timeout=10,
            )
            if r.returncode == 0:
                print("[NmeaGPSService] ModemManager GPS enabled (unmanaged)")
            else:
                # Already enabled, or mmcli unavailable — port may still stream.
                msg = (r.stderr or r.stdout).strip().splitlines()[-1:] or [""]
                print(f"[NmeaGPSService] mmcli enable note: {msg[0]}")
        except Exception as e:
            print(f"[NmeaGPSService] mmcli enable skipped: {e}")

    def _read_loop(self) -> None:
        import serial
        ser = None
        while self._running:
            if ser is None:
                try:
                    ser = serial.Serial(self._port, self._baudrate, timeout=1.0)
                    self._ser = ser
                    # Arm the watchdog so a feed that never starts is detected.
                    self._last_gga_ts = time.monotonic()
                except Exception as e:
                    print(f"[NmeaGPSService] open {self._port} failed: {e} — retry 5s")
                    time.sleep(5.0)
                    continue
            try:
                raw = ser.readline()
            except Exception as e:
                if not self._running:
                    break
                print(f"[NmeaGPSService] read error: {e} — reopening")
                try:
                    ser.close()
                except Exception:
                    pass
                ser = None
                self._ser = None
                time.sleep(2.0)
                continue

            self._check_stream_watchdog()

            if not raw:
                continue
            line = raw.decode(errors="replace").strip()
            if line.startswith("$"):
                self._handle_sentence(line[1:])

        try:
            if ser is not None:
                ser.close()
        except Exception:
            pass
        self._ser = None

    def _check_stream_watchdog(self) -> None:
        """If the NMEA feed has gone silent, flag no-fix and periodically ask
        ModemManager to re-power the GNSS."""
        now = time.monotonic()
        if (now - self._last_gga_ts) <= self._stale_secs:
            return
        if not self._stale:
            self._stale = True
            print("[NmeaGPSService] NMEA feed silent — publishing no-fix")
            self._publish_nofix()
        if (now - self._last_enable_ts) >= self._reenable_secs:
            self._last_enable_ts = now
            self._enable_modem_gps()   # best-effort re-power

    def _publish_nofix(self) -> None:
        self._lat = self._lon = None
        self._lat_smoothed = self._lon_smoothed = None
        self._bus.publish("event/gps_fix", {
            "fix": False, "quality": 0, "sats": 0, "hdop": 99.9,
        })

    def _handle_sentence(self, sentence: str) -> None:
        if not _nmea_checksum_ok(sentence):
            return
        body = sentence.split("*", 1)[0]
        parts = body.split(",")
        if len(parts) < 2:
            return
        stype = parts[0][2:]   # strip 2-char talker (GP/GN/BD/GL) → GGA/RMC/GSA

        if stype == "GGA":
            self._parse_gga(parts)
            self._maybe_publish()
        elif stype == "RMC":
            self._parse_rmc(parts)
        elif stype == "GSA":
            self._parse_gsa(parts)

    def _parse_gga(self, p: list) -> None:
        # $--GGA,time,lat,N/S,lon,E/W,fixQual,numSats,HDOP,alt,M,...
        try:
            fix_qual = int(p[6]) if len(p) > 6 and p[6] else 0
        except ValueError:
            fix_qual = 0
        if fix_qual > 0 and p[2] and p[4]:
            lat = _dmm_to_dd(p[2])
            if p[3].upper() == "S":
                lat = -lat
            lon = _dmm_to_dd(p[4])
            if p[5].upper() == "W":
                lon = -lon
            self._lat, self._lon = lat, lon
            try:
                self._sats = int(p[7]) if p[7] else self._sats
            except ValueError:
                pass
            try:
                self._hdop = float(p[8]) if p[8] else self._hdop
            except ValueError:
                pass
            try:
                self._alt = float(p[9]) if len(p) > 9 and p[9] else self._alt
            except ValueError:
                pass
        else:
            # No fix this sentence: drop position so consumers see fix=False.
            self._lat = self._lon = None

    def _parse_rmc(self, p: list) -> None:
        # $--RMC,time,status,lat,N/S,lon,E/W,speedKnots,course,date,...
        try:
            if len(p) > 7 and p[7]:
                self._speed = float(p[7]) * 1.852   # knots → km/h
        except ValueError:
            pass
        try:
            if len(p) > 8 and p[8]:
                self._heading = float(p[8])
        except ValueError:
            pass

    def _parse_gsa(self, p: list) -> None:
        # $--GSA,mode,fixType(1/2/3),...,PDOP,HDOP,VDOP
        try:
            ft = int(p[2]) if len(p) > 2 and p[2] else 1
            self._fix_q = max(0, ft - 1)   # 1→0(no), 2→1(2D), 3→2(3D)
        except ValueError:
            self._fix_q = 0

    def _maybe_publish(self) -> None:
        # GGA arrives ~1 Hz; publish a combined snapshot on each one.
        now = time.time()
        self._last_publish = now
        # Feed is alive — pet the watchdog.
        self._last_gga_ts = time.monotonic()
        self._stale = False
        has_fix = self._lat is not None and self._lon is not None

        if has_fix:
            lat, lon = self._lat, self._lon
            if self._smooth_alpha > 0.0:
                if self._lat_smoothed is None:
                    self._lat_smoothed, self._lon_smoothed = lat, lon
                else:
                    a = self._smooth_alpha
                    self._lat_smoothed = a * lat + (1 - a) * self._lat_smoothed
                    self._lon_smoothed = a * lon + (1 - a) * self._lon_smoothed
                lat, lon = self._lat_smoothed, self._lon_smoothed

            self._bus.publish("sensor/gps_latitude",  lat)
            self._bus.publish("sensor/gps_longitude", lon)
            self._bus.publish("sensor/gps_speed",     self._speed)
            self._bus.publish("sensor/gps_heading",   self._heading)
            self._bus.publish("sensor/gps_altitude",  self._alt)
            self._bus.publish("sensor/gps_hdop",      self._hdop)
            self._bus.publish("sensor/gps_sats",      float(self._sats))
        else:
            self._lat_smoothed = self._lon_smoothed = None

        self._bus.publish("event/gps_fix", {
            "fix":     has_fix,
            "quality": self._fix_q if has_fix else 0,
            "sats":    self._sats if has_fix else 0,
            "hdop":    self._hdop if has_fix else 99.9,
        })


# ── SimulatedGPSService ───────────────────────────────────────────────────────

class SimulatedGPSService:
    """
    Publishes fake GPS data tracing a circle around a fixed centre.
    Used in --sim mode so the full lap-timing pipeline can be exercised
    without hardware.

    Default lap time at R=200 m ≈ 113 s (circumference / 40 km/h).
    """

    def __init__(
        self,
        bus: TelemetryBus,
        center_lat: float = 51.0,
        center_lon: float = 20.5,
        radius_m:   float = 200.0,
    ):
        self._bus        = bus
        self._center_lat = center_lat
        self._center_lon = center_lon
        self._radius_m   = radius_m
        self._running    = False
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(
            target=self._run,
            name="SimulatedGPSService",
            daemon=True,
        )
        self._thread.start()
        print("[SimulatedGPSService] started")

    def stop(self) -> None:
        self._running = False

    def _run(self) -> None:
        # Speed ~40 km/h = 11.11 m/s
        speed_ms      = 11.11
        circumference = 2.0 * math.pi * self._radius_m
        lap_time_s    = circumference / speed_ms  # seconds per lap

        # Flat-earth conversion factors at center
        m_per_deg_lat = 111_320.0
        m_per_deg_lon = 111_320.0 * math.cos(math.radians(self._center_lat))

        angle = 0.0  # radians; 0 = east, advances counter-clockwise
        fix_counter = 0

        while self._running:
            t_start = time.monotonic()

            # Position on circle
            east_m  =  self._radius_m * math.cos(angle)
            north_m =  self._radius_m * math.sin(angle)
            lat = self._center_lat + north_m / m_per_deg_lat
            lon = self._center_lon + east_m  / m_per_deg_lon

            # Heading as a compass bearing (0=N, 90=E, clockwise) derived from
            # the velocity vector (east=-sin, north=cos): bearing = atan2(E, N).
            heading_deg = (-math.degrees(angle)) % 360.0

            self._bus.publish("sensor/gps_latitude",  lat)
            self._bus.publish("sensor/gps_longitude", lon)
            self._bus.publish("sensor/gps_speed",     speed_ms * 3.6)  # km/h
            self._bus.publish("sensor/gps_heading",   heading_deg)
            self._bus.publish("sensor/gps_altitude",  120.0)
            self._bus.publish("sensor/gps_hdop",      0.8)
            self._bus.publish("sensor/gps_sats",      8.0)

            # Publish fix event every 5 samples
            fix_counter += 1
            if fix_counter >= 5:
                fix_counter = 0
                self._bus.publish("event/gps_fix", {
                    "fix":     True,
                    "quality": 2,
                    "sats":    8,
                    "hdop":    0.8,
                })

            # Advance angle for next sample (1 Hz → 1 s per sample)
            angle += (2.0 * math.pi) / lap_time_s  # radians per second
            angle %= 2.0 * math.pi

            elapsed = time.monotonic() - t_start
            time.sleep(max(0.0, 1.0 - elapsed))
