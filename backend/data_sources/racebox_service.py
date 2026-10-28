"""
RaceBoxService — 25 Hz GPS/IMU source from a RaceBox Mini over BLE.

The car's GPS: a RaceBox Mini's own u-blox GNSS module, streamed over
Bluetooth LE Nordic UART Service (NUS) notifications. Publishes the gps_* bus
topics everything downstream reads (StateStore → uplink →
pit-wall GPS tab) and, per frame, event/gps_sample for lap timing and track
recording (backend/gps/feed.py).

Protocol: RaceBox streams UBX-framed messages on the NUS TX characteristic:
    0xB5 0x62 | class 0xFF | id 0x01 | len(u16 LE)=80 | payload | 2B Fletcher-8
The 80-byte Data Message payload carries GNSS time, fix status, position
(1e-7 deg), altitude (mm), speed (mm/s), heading (1e-5 deg), accuracies,
PDOP, battery and the onboard IMU (milli-g / centi-deg/s). Verified against
`tools/racebox_probe.py` at 24.7 Hz on device C4:31:08:6A:C9:B8.

Three pure functions do all the real work and are unit-tested without any
BLE hardware (tests/test_racebox.py):
    decode_data_message(payload) -> dict   — 80-byte payload -> human units
    RaceBoxFramer                          — BLE notification chunks -> payloads
    bus_updates(msg) -> [(topic, data)]    — decoded dict -> bus publishes (R1, R2)
                                             (gps_sample(msg) builds event/gps_sample)

RaceBoxService is a thin daemon-thread wrapper (own asyncio loop + bleak)
around those functions: scan/connect, feed notifications to the framer,
publish bus_updates() for each decoded frame, and reconnect with backoff.

Bus topics published
────────────────────────────────────────────────────────────────────────────
  sensor/gps_latitude   float  decimal degrees (+ = N)      — only with fix
  sensor/gps_longitude  float  decimal degrees (+ = E)      — only with fix
  sensor/gps_speed      float  km/h                         — only with fix
  sensor/gps_heading    float  degrees 0-360                — only with fix
  sensor/gps_altitude   float  metres (MSL)                 — only with fix
  sensor/gps_fix_quality  float  0 = no fix, 2 = 2D, 3 = 3D
  sensor/gps_hdop       float  RaceBox does not report HDOP; this carries
                                **PDOP** instead (lower = better, same as
                                HDOP semantics). Published even with no
                                fix, so diagnostics can see dilution improve.
  sensor/gps_sats       float  number of GNSS satellites used — always published
  event/gps_fix         dict   {fix: bool, quality: int, sats: int, hdop: float}
                               quality: 0=no fix, 1=2D, 2=3D (RaceBox fix 0/2/3
                               remapped to the dash's convention)
  event/gps_sample      dict   {itow_ms: int, lat: float, lon: float,
                                speed_kmh: float, heading_deg: float, fix: bool,
                                sats: int, hacc_m: float} — one per frame, with
                               or without a fix: the whole position in one
                               message, stamped with GPS time of week, for lap
                               timing and track recording (backend/gps/feed.py)

"fix" gating (R2): position/speed/heading/altitude are only published when
the RaceBox reports fix >= 2 (2D or 3D). Without a fix, gps_sats, gps_hdop
(PDOP) and event/gps_fix keep flowing so the dash/logs can see the device is
alive and searching. event/gps_sample flows too, with fix False, so its
listeners see the dropout itself (the lap timer skips those positions and
won't join points across a long hole).
"""
import struct
import threading
import time
from typing import Callable, Optional

from backend.data_bus.telemetry_bus import TelemetryBus
import logging

log = logging.getLogger(__name__)

# ── protocol constants ───────────────────────────────────────────────────────

NUS_TX_UUID = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"   # device -> host (notify)
DATA_CLASS, DATA_ID, DATA_LEN = 0xFF, 0x01, 80


# ── decode_data_message ──────────────────────────────────────────────────────

def decode_data_message(payload: bytes) -> dict:
    """80-byte RaceBox Data Message payload -> plain dict in SI/human units.

    Keys: utc, itow_ms, fix, sats, lat, lon, alt_m, speed_kmh, heading_deg,
    hacc_m, vacc_m, pdop, battery_pct, charging, g (x,y,z tuple, in g),
    rot (x,y,z tuple, in deg/s).
    """
    itow_ms, = struct.unpack_from('<I', payload, 0)
    year, month, day, hh, mm, ss = struct.unpack_from('<HBBBBB', payload, 4)
    fix, _fix_flags, _dt_flags, sats = (
        payload[20], payload[21], payload[22], payload[23]
    )
    lon_raw, lat_raw, _wgs_alt, msl_alt = struct.unpack_from('<iiii', payload, 24)
    hacc, vacc = struct.unpack_from('<II', payload, 40)
    speed_raw, heading_raw = struct.unpack_from('<ii', payload, 48)
    pdop_raw, = struct.unpack_from('<H', payload, 64)
    batt = payload[67]
    gx, gy, gz, rx, ry, rz = struct.unpack_from('<hhhhhh', payload, 68)

    return dict(
        utc=f"{year:04d}-{month:02d}-{day:02d} {hh:02d}:{mm:02d}:{ss:02d}",
        itow_ms=itow_ms,
        fix=fix,
        sats=sats,
        lat=lat_raw / 1e7,
        lon=lon_raw / 1e7,
        alt_m=msl_alt / 1000.0,
        speed_kmh=speed_raw * 0.0036,       # mm/s -> km/h
        heading_deg=heading_raw / 1e5,
        hacc_m=hacc / 1000.0,
        vacc_m=vacc / 1000.0,
        pdop=pdop_raw / 100.0,
        battery_pct=batt & 0x7F,
        charging=bool(batt & 0x80),
        g=(gx / 1000.0, gy / 1000.0, gz / 1000.0),         # milli-g -> g
        rot=(rx / 100.0, ry / 100.0, rz / 100.0),          # centi-deg/s -> deg/s
    )


# ── framing ───────────────────────────────────────────────────────────────────

def _fletcher_checksum(data: bytes) -> tuple[int, int]:
    """UBX 8-bit Fletcher checksum over class+id+len+payload."""
    ck_a = ck_b = 0
    for byte in data:
        ck_a = (ck_a + byte) & 0xFF
        ck_b = (ck_b + ck_a) & 0xFF
    return ck_a, ck_b


class RaceBoxFramer:
    """Reassembles BLE notification chunks into whole, checksum-verified UBX
    frames and hands the 0xFF/0x01/len-80 Data Message payload to on_packet.

    Garbage before the 0xB5 0x62 sync marker is skipped. A frame whose
    Fletcher checksum doesn't match is dropped (not delivered) and the framer
    resynchronises on the next 0xB5 0x62 rather than getting stuck.
    """

    def __init__(self, on_packet: Callable[[bytes], None]) -> None:
        self._buf = bytearray()
        self._on = on_packet

    def feed(self, chunk: bytes) -> None:
        self._buf.extend(chunk)
        while True:
            i = self._buf.find(b'\xb5\x62')
            if i < 0:
                # Keep a trailing lone 0xB5 in case the next chunk brings the
                # matching 0x62 — otherwise nothing worth keeping.
                if self._buf and self._buf[-1] == 0xb5:
                    del self._buf[:-1]
                else:
                    self._buf.clear()
                return
            if i:
                del self._buf[:i]
            if len(self._buf) < 6:
                return  # need class/id/len before we can size the frame
            cls, mid = self._buf[2], self._buf[3]
            ln, = struct.unpack_from('<H', self._buf, 4)
            total = 6 + ln + 2
            if len(self._buf) < total:
                return  # frame not fully arrived yet — wait for more chunks
            frame = bytes(self._buf[:total])
            ck_a, ck_b = _fletcher_checksum(frame[2:6 + ln])
            if ck_a == frame[-2] and ck_b == frame[-1]:
                if (cls, mid, ln) == (DATA_CLASS, DATA_ID, DATA_LEN):
                    self._on(frame[6:6 + ln])
                del self._buf[:total]
            else:
                # Bad checksum: this sync marker was either noise or a
                # corrupted frame — drop just the 2 sync bytes and rescan.
                del self._buf[:2]


# ── bus_updates ──────────────────────────────────────────────────────────────

def bus_updates(msg: dict) -> list[tuple[str, object]]:
    """Pure function: decoded RaceBox message -> list of (topic, data) bus
    publishes (R1, R2). Position/speed/heading/altitude are gated on
    fix >= 2 (RaceBox: 2=2D, 3=3D); sats/hdop(=PDOP)/event stay live so
    diagnostics can see the device even without a fix."""
    fix = msg.get("fix", 0)
    has_fix = fix >= 2
    sats = msg.get("sats", 0)
    pdop = msg.get("pdop", 99.9)

    updates: list[tuple[str, object]] = []
    if has_fix:
        updates.append(("sensor/gps_latitude", msg["lat"]))
        updates.append(("sensor/gps_longitude", msg["lon"]))
        updates.append(("sensor/gps_speed", msg["speed_kmh"]))
        updates.append(("sensor/gps_heading", msg["heading_deg"]))
        updates.append(("sensor/gps_altitude", msg["alt_m"]))

    updates.append(("sensor/gps_sats", float(sats)))
    updates.append(("sensor/gps_hdop", pdop))
    # Fix quality as a *sensor* too (0 = none, 2 = 2D, 3 = 3D): event/gps_fix
    # never leaves the car, so this is what the pit wall sees in telemetry
    # `extra` when it wants to tell a 2D fix from a 3D one.
    updates.append(("sensor/gps_fix_quality", float(fix if has_fix else 0)))
    updates.append(("event/gps_fix", {
        "fix": has_fix,
        "quality": max(0, fix - 1) if has_fix else 0,
        "sats": sats,
        "hdop": pdop,
    }))
    updates.append(("event/gps_sample", gps_sample(msg)))
    return updates


def gps_sample(msg: dict) -> dict:
    """The event/gps_sample payload: one frame's whole position in one
    message, stamped with the receiver's time of week (40 ms apart at 25 Hz,
    whatever Bluetooth did to the arrival times). The sensor/gps_* topics
    arrive one value at a time, only with a fix and without GPS time — not
    enough to time a crossing."""
    itow = msg.get("itow_ms")
    return {
        "itow_ms": int(itow) if itow is not None else None,
        "lat": float(msg.get("lat", 0.0)),
        "lon": float(msg.get("lon", 0.0)),
        "speed_kmh": float(msg.get("speed_kmh", 0.0)),
        "heading_deg": float(msg.get("heading_deg", 0.0)),
        "fix": msg.get("fix", 0) >= 2,
        "sats": int(msg.get("sats", 0)),
        "hacc_m": float(msg.get("hacc_m", 0.0)),
    }


# ── RaceBoxService ────────────────────────────────────────────────────────────

class RaceBoxService:
    """Daemon-thread wrapper: owns a private asyncio loop + bleak client,
    scans/connects to the RaceBox, streams NUS notifications through
    RaceBoxFramer, and publishes bus_updates() for each decoded frame.

    Reconnects with backoff (2s -> 4 -> 8 -> capped 30s) on any disconnect
    or scan/connect failure (R4); backoff resets to the minimum after a
    successful connection. stop() clears the run flag and joins the thread
    (bounded so a held BLE connection — the device accepts only one at a
    time — is released promptly).
    """

    _RECONNECT_MIN = 2.0
    _RECONNECT_MAX = 30.0
    _SCAN_TIMEOUT = 3.0
    _CONNECT_TIMEOUT = 12.0
    _JOIN_TIMEOUT = 3.0

    def __init__(
        self,
        bus: TelemetryBus,
        address: Optional[str] = None,
        name_prefix: str = "RaceBox",
        publish_every: int = 1,
        log_every: float = 5.0,
    ) -> None:
        self._bus = bus
        self._address = address or None
        self._name_prefix = name_prefix
        self._publish_every = max(1, publish_every)
        self._log_every = log_every

        self._running = threading.Event()
        self._thread: Optional[threading.Thread] = None

        # Set once the thread's asyncio loop is up, so stop() can reach in
        # and cancel the running task from the outside (threading.Event alone
        # can't interrupt a blocking `await`, e.g. mid client.connect()).
        self._loop = None
        self._main_task = None

        self._lock = threading.Lock()
        self._connected = False

        self._frame_count = 0
        self._last_log = 0.0

    @property
    def connected(self) -> bool:
        with self._lock:
            return self._connected

    def start(self) -> None:
        self._running.set()
        self._thread = threading.Thread(
            target=self._run, name="RaceBoxService", daemon=True
        )
        self._thread.start()
        log.info("[racebox] started")

    def channels(self) -> set:
        return {"gps_latitude", "gps_longitude", "gps_speed", "gps_heading", "gps_altitude",
                "gps_fix_quality", "gps_hdop", "gps_sats"}

    def stop(self) -> None:
        """Ends the loop and disconnects. Cancels whatever the BLE thread is
        currently awaiting (scan, idle backoff wait, or the connected/
        streaming loop) so a held connection is released promptly — bounded
        by _JOIN_TIMEOUT (R4: within ~3 s for the common case of being
        connected-and-idling or scanning/waiting). The one case this can't
        bound tightly is a `connect()` call already in flight: BlueZ's
        Connect() D-Bus call has no client-side cancel, so if stop() lands
        exactly then, the thread finishes once that call resolves on its own
        (bounded by the connect timeout below) rather than risking a
        half-aborted connect that can wedge the adapter for the next attempt.
        """
        self._running.clear()
        loop = self._loop
        task = self._main_task
        if loop is not None and task is not None:
            loop.call_soon_threadsafe(lambda: None if task.done() else task.cancel())
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=self._JOIN_TIMEOUT)
            if thread.is_alive():
                log.info("[racebox] stop() timed out waiting for the BLE thread")
        with self._lock:
            self._connected = False

    # ── thread entry point ──────────────────────────────────────────────────

    def _run(self) -> None:
        import asyncio
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            task = loop.create_task(self._async_main())
            self._main_task = task
            loop.run_until_complete(task)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            log.warning(f"[racebox] fatal error in BLE thread: {type(exc).__name__}: {exc}")
        finally:
            try:
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            loop.close()
            self._loop = None
            self._main_task = None

    async def _async_main(self) -> None:
        import asyncio
        backoff = self._RECONNECT_MIN
        while self._running.is_set():
            try:
                connected_ok = await self._connect_and_stream()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning(f"[racebox] error: {exc}")
                connected_ok = False

            if not self._running.is_set():
                break

            if connected_ok:
                backoff = self._RECONNECT_MIN
            else:
                log.warning(f"[racebox] retrying in {backoff:.0f}s")

            try:
                await asyncio.sleep(backoff)
            except asyncio.CancelledError:
                raise
            backoff = min(backoff * 2.0, self._RECONNECT_MAX)

    async def _connect_and_stream(self) -> bool:
        """Scan, connect, stream notifications until disconnected or stopped.
        Returns True iff a connection was actually established (used to
        decide whether to reset the backoff)."""
        import asyncio

        device = await self._find_device()
        if device is None and await self._drop_stale_link():
            # A connected device stops advertising, so the scan above can never
            # see it and we would retry forever. This happens whenever a previous
            # process died without disconnecting. Dropping BlueZ's leftover link
            # makes the RaceBox advertise again, so one more scan is enough.
            device = await self._find_device()
        if device is None:
            if not getattr(self, "_reported_missing", False):    # once per absence
                log.warning(f"[racebox] device not found "
                      f"(address={self._address!r} prefix={self._name_prefix!r}) — still looking")
                self._reported_missing = True
            return False
        self._reported_missing = False

        from bleak import BleakClient

        connected_ok = False
        framer = RaceBoxFramer(self._on_packet)
        client = BleakClient(device, timeout=self._CONNECT_TIMEOUT)
        try:
            await client.connect()
            connected_ok = True
            with self._lock:
                self._connected = True
            log.info(f"[racebox] connected {getattr(device, 'address', device)}")

            await client.start_notify(
                NUS_TX_UUID, lambda _handle, data: framer.feed(bytes(data))
            )
            try:
                while self._running.is_set() and client.is_connected:
                    await asyncio.sleep(0.2)
            finally:
                try:
                    await client.stop_notify(NUS_TX_UUID)
                except Exception:
                    pass
        except Exception as exc:
            log.warning(f"[racebox] connection error: {type(exc).__name__}: {exc}")
        finally:
            with self._lock:
                self._connected = False
            try:
                await asyncio.wait_for(client.disconnect(), timeout=2.0)
            except Exception as exc:
                log.warning(f"[racebox] disconnect error: {type(exc).__name__}: {exc}")

        if connected_ok:
            log.warning("[racebox] disconnected")
        return connected_ok

    async def _drop_stale_link(self) -> bool:
        """Disconnect a leftover BlueZ link to our device, if there is one.

        Returns True iff a connected device object was found and disconnected,
        i.e. iff it is worth scanning again. Talks to BlueZ over D-Bus through
        dbus_fast (already a bleak dependency) rather than shelling out; any
        failure is swallowed and reported as "nothing to drop", so a machine
        without BlueZ just falls through to the normal retry.
        """
        try:
            from dbus_fast.aio import MessageBus
            from dbus_fast.constants import BusType
        except Exception:
            return False

        wanted = (self._address or "").upper()
        if not wanted:
            return False

        bus = None
        try:
            bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
            introspection = await bus.introspect("org.bluez", "/")
            obj = bus.get_proxy_object("org.bluez", "/", introspection)
            manager = obj.get_interface("org.freedesktop.DBus.ObjectManager")
            objects = await manager.call_get_managed_objects()
            for path, ifaces in objects.items():
                dev = ifaces.get("org.bluez.Device1")
                if not dev:
                    continue
                addr = dev.get("Address")
                if addr is None or str(addr.value).upper() != wanted:
                    continue
                connected = dev.get("Connected")
                if connected is None or not connected.value:
                    return False
                log.warning(f"[racebox] {wanted} is held by a stale link — dropping it")
                dev_introspection = await bus.introspect("org.bluez", path)
                dev_obj = bus.get_proxy_object("org.bluez", path, dev_introspection)
                await dev_obj.get_interface("org.bluez.Device1").call_disconnect()
                return True
            return False
        except Exception as exc:
            log.info(f"[racebox] could not inspect BlueZ: {type(exc).__name__}: {exc}")
            return False
        finally:
            if bus is not None:
                try:
                    bus.disconnect()
                except Exception:
                    pass

    async def _find_device(self):
        from bleak import BleakScanner
        if self._address:
            return await BleakScanner.find_device_by_address(
                self._address, timeout=self._SCAN_TIMEOUT
            )
        prefix = self._name_prefix.lower()
        devices = await BleakScanner.discover(timeout=self._SCAN_TIMEOUT)
        for d in devices:
            if d.name and prefix in d.name.lower():
                return d
        return None

    # ── notification handling (runs on the service's asyncio-loop thread) ──

    def _on_packet(self, payload: bytes) -> None:
        try:
            msg = decode_data_message(payload)
        except Exception as exc:
            log.warning(f"[racebox] decode error: {type(exc).__name__}: {exc}")
            return

        self._frame_count += 1
        if self._frame_count % self._publish_every == 0:
            for topic, data in bus_updates(msg):
                self._bus.publish(topic, data)

        self._maybe_log_status(msg)

    def _maybe_log_status(self, msg: dict) -> None:
        """One line when the fix is gained or lost, otherwise one every
        log_every seconds — not a "no fix" line every few seconds while the
        car sits in a garage."""
        now = time.monotonic()
        has_fix = msg["fix"] >= 2
        changed = has_fix != getattr(self, "_last_has_fix", None)
        if not changed and now - self._last_log < self._log_every:
            return
        self._last_has_fix = has_fix
        self._last_log = now
        if has_fix:
            log.info(f"[racebox] fix={msg['fix']} sats={msg['sats']} "
                  f"{msg['lat']:.6f},{msg['lon']:.6f} pdop={msg['pdop']:.2f}")
        else:
            log.info(f"[racebox] no fix — sats={msg['sats']} pdop={msg['pdop']:.2f}")
