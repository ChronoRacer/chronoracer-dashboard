"""
MqttTelemetryService — Electra Racing car-side MQTT integration.

Bridges the in-process TelemetryBus to the team's external MQTT broker:

  • Publishes telemetry samples (sensor snapshot from StateStore) every
    MQTT_PUBLISH_INTERVAL on  electra/racing/<carKey>/telemetry.
  • Publishes car-initiated comm (driver messages) on
    electra/racing/<carKey>/comm.
  • Subscribes to  electra/racing/<carKey>/command  and routes incoming
    flag / box_now / text commands to the OverlayManager (driver-facing).

Design notes
  • sessionId is read from a local JSON file (MQTT_SESSION_FILE) so the
    strategist can change it live without editing code. Never hard-coded into
    the payload path; falls back to config.MQTT_SESSION_ID if the file is absent.
  • Every sensor field is optional — we send only what we actually have and
    never fabricate channels the car cannot measure.
  • Offline outbox: while disconnected, telemetry samples are persisted to a
    small SQLite DB (capped at MQTT_BUFFER_MAX) and replayed on reconnect. Rows
    are deleted only after the broker confirms delivery, so unsent data survives
    an app restart or power loss — the one thing the car still stores locally.
  • paho-mqtt runs its own network thread (loop_start); a separate publisher
    thread drives the fixed-cadence telemetry pump *and* drains the outbox.
"""

import json
import os
import threading
import time
import uuid
from typing import Any

import paho.mqtt.client as mqtt

from services.telemetry_bus import TelemetryBus
from services.state_store import StateStore
from services.overlay_manager import OverlayManager
from services.mqtt_outbox import PersistentOutbox
from commands import route_extra_command

# Internal bus sensor-key → telemetry schema field. Anything not listed here is
# emitted inside the free-form `extra` object so no data is lost.
_SCHEMA_MAP = {
    "gps_latitude":     "lat",
    "gps_longitude":    "lng",
    "gps_speed":        "speedKmh",
    "water_temperature": "coolantTempC",
    "oil_temperature":  "oilTempC",
    "oil_pressure":     "oilPressureBar",
    "fuel_level":       "fuelPct",
}

# Sensor keys we deliberately omit from `extra` because they map to top-level
# schema fields above (avoid duplicating them).
_SCHEMA_KEYS = set(_SCHEMA_MAP.keys())

# Valid flag bodies the pit wall may send → car-side flag_type vocabulary
# (DashContent.qml styles these; unknown types still render with a default look).
_FLAG_MAP = {
    "green":      "green",
    "yellow":     "yellow",
    "red":        "red",
    "blue":       "blue",
    "white":      "white",
    "fcy":        "safety",   # full-course yellow → safety styling
    "safety_car": "safety",
}

# Remote control: pit-wall button vocabulary → the canonical button names the
# driver dash understands (same names the input sources emit: handle_button() expects
# exactly Left/Right/Up/Down/OK/Cancel/Menu). Accepts common aliases so the
# server can send "enter"/"back"/"arrow_up" etc.
_BUTTON_MAP = {
    "left":      "Left",
    "right":     "Right",
    "up":        "Up",
    "arrow_up":  "Up",
    "down":      "Down",
    "arrow_down": "Down",
    "ok":        "OK",
    "enter":     "OK",
    "select":    "OK",
    "cancel":    "Cancel",
    "back":      "Cancel",
    "esc":       "Cancel",
    "escape":    "Cancel",
    "menu":      "Menu",
}

# Reverse direction: car-side flag_type → pit-wall flag vocabulary, used to
# mirror what the driver dash is actually showing (display_flag). Only true race
# flags map; pit/info overlays are not race flags → display_flag="" and their
# text is surfaced via display_message instead.
_DISPLAY_FLAG_MAP = {
    "green":     "green",
    "yellow":    "yellow",
    "red":       "red",
    "blue":      "blue",
    "white":     "white",
    "safety":    "safety_car",
    "checkered": "chequered",
}


class MqttTelemetryService:
    def __init__(
        self,
        bus: TelemetryBus,
        state_store: StateStore,
        overlay_manager: OverlayManager,
        host: str,
        port: int,
        user: str,
        password: str,
        car_key: str,
        qos: int = 1,
        publish_interval: float = 0.25,
        heartbeat_interval: float = 10.0,
        session_file: str = "mqtt_session.json",
        fallback_session_id: str = "",
        buffer_max: int = 5000,
        outbox_path: str = "mqtt_outbox.db",
    ):
        self._bus      = bus
        self._store    = state_store
        self._overlay  = overlay_manager
        self._qos      = qos
        self._interval = publish_interval
        self._hb_interval = heartbeat_interval

        self._car_key      = car_key
        self._topic_tele   = f"electra/racing/{car_key}/telemetry"
        self._topic_comm   = f"electra/racing/{car_key}/comm"
        self._topic_cmd    = f"electra/racing/{car_key}/command"

        self._session_file   = session_file
        self._fallback_sid   = fallback_session_id
        self._session_id     = fallback_session_id
        self._session_mtime  = 0.0

        self._lock       = threading.RLock()
        self._connected  = False
        self._running    = False
        self._lap_number = None
        self._display_state = None  # full dash layout snapshot; from event/display_state
        self._obd_status = None     # real OBD link status; from event/obd_status
        self._display_position = None  # position the dash shows; from event/display_position
        # Dash clock/target anchors read straight from race_config.json (mtime-cached).
        # We mirror STATIC anchors (race end epoch, stint start epoch, correction,
        # target/best/gap) — NOT ticking values — so the pit wall extrapolates the
        # clocks locally instead of us sending a value every second.
        self._race_cfg_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "..", "..", "race_config.json")
        self._race_cfg_cache: dict = {}
        self._race_cfg_mtime = None
        self._last_defs_ts = 0.0       # monotonic of last definitions publish (debounce)

        # Disk-backed store-and-forward queue for unsent telemetry. Any rows left
        # over from a previous run (crashed/powered off while offline) are picked
        # up here and flushed as soon as the link returns.
        self._outbox = PersistentOutbox(outbox_path, max_rows=buffer_max)
        # Drain a SMALL batch per tick: on a constrained hotspot uplink, dumping
        # a big batch (the old 200) pipelines ~90 KB into the socket at once,
        # which fills the send buffer and starves the MQTT keepalive ping →
        # keep-alive-timeout disconnects → online/offline flapping. Small batches
        # let the buffer drain between writes so the ping always gets through.
        self._flush_batch = 25    # max rows drained per publisher tick
        # Congestion guard for live telemetry: handle of the last published
        # frame; a new frame is skipped while this one is still unconfirmed so
        # in-flight live telemetry stays ~1 and never backs up the socket.
        self._last_tele_info = None
        self._dropped_congested = 0   # live frames dropped due to back-pressure
        self._pub_thread: threading.Thread | None = None

        client_id = f"{car_key}-{uuid.uuid4().hex[:8]}"
        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            clean_session=True,
        )
        self._client.username_pw_set(user, password)
        # Last Will & Testament: broker auto-publishes this if we drop
        # ungracefully (power loss, 4G blip) so the pit wall sees us go offline
        # immediately instead of waiting for telemetry to time out.
        will = json.dumps({
            "type":    "status",
            "state":   "offline",
            "carKey":  car_key,
            "reason":  "lwt",
        })
        self._client.will_set(self._topic_comm, will, qos=qos, retain=False)
        self._client.on_connect    = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message    = self._on_message
        self._host = host
        self._port = port

        # Car-initiated comm: driver messages get forwarded to the pit wall.
        bus.subscribe("event/driver_message", self._on_driver_message)
        # Track current lap so every telemetry sample carries lapNumber.
        bus.subscribe("event/lap_completed", self._on_lap_completed)
        # Mirror the driver dash mode (pit/driving) so the pit wall can render it.
        # Mirror the full dash layout so the server can reconstruct the display.
        bus.subscribe("event/display_state", self._on_display_state)
        bus.subscribe("event/button_done", self._on_button_done)
        # Real OBD link status (connected / disconnected / unavailable).
        bus.subscribe("event/obd_status", self._on_obd_status)
        # Mirror the race position the dash is showing back to the server.
        bus.subscribe("event/display_position", self._on_display_position)
        # Re-send sensor definitions when the crew edits thresholds in-car.
        bus.subscribe("event/sensor_defs_changed", self._on_defs_changed)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        self._running = True
        self._load_session_id(force=True)
        try:
            # keepalive 20s: this link is a phone hotspot whose NAT evicts
            # long-lived TCP flows (the connection black-holes — 50s+ with zero
            # receive — while ICMP to the broker stays perfect). A SHORT keepalive
            # both keeps the NAT mapping warm (frequent PINGREQ) and detects a
            # black-holed connection fast (~30s at 1.5×) so we reconnect instead
            # of publishing into a dead socket. Do NOT raise this on a hotspot.
            self._client.connect_async(self._host, self._port, keepalive=20)
            self._client.loop_start()
        except Exception as e:
            print("[mqtt] connect error:", e)
        self._pub_thread = threading.Thread(target=self._publish_loop, daemon=True)
        self._pub_thread.start()
        print(f"[mqtt] service started → {self._host}:{self._port} as {self._car_key}")

    def stop(self) -> None:
        self._running = False
        try:
            self._publish_status("offline")   # graceful goodbye
            self._client.loop_stop()
            self._client.disconnect()
        except Exception:
            pass
        self._outbox.close()

    def outbox_depth(self) -> int:
        """Rows currently queued in the persistent outbox (0 on any error, e.g.
        before start()/after stop()). Used by Dashboard.diagRows to show the
        pit-wall link's backlog."""
        try:
            return self._outbox.count()
        except Exception:
            return 0

    # ── Session id (live-configurable) ────────────────────────────────────────

    def _load_session_id(self, force: bool = False) -> None:
        """Re-read the session file if it changed; cheap mtime check."""
        try:
            mtime = os.path.getmtime(self._session_file)
        except OSError:
            if force and not self._session_id:
                self._session_id = self._fallback_sid
            return
        if not force and mtime == self._session_mtime:
            return
        self._session_mtime = mtime
        try:
            with open(self._session_file, "r") as f:
                data = json.load(f)
            sid = data.get("sessionId")
            if sid:
                if sid != self._session_id:
                    print(f"[mqtt] sessionId set to {sid}")
                self._session_id = sid
        except Exception as e:
            print("[mqtt] session file read error:", e)

    # ── paho callbacks ────────────────────────────────────────────────────────

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code != 0:
            print("[mqtt] connect failed:", reason_code)
            return
        with self._lock:
            self._connected = True
        # Fresh socket → forget any in-flight handle from the dropped connection
        # (it will never confirm, and would otherwise wedge the congestion guard
        # into skipping every live frame).
        self._last_tele_info = None
        client.subscribe(self._topic_cmd, qos=self._qos)
        print(f"[mqtt] connected; subscribed to {self._topic_cmd}")
        self._publish_status("online")    # immediate liveness ping
        self._publish_definitions()       # sensor catalog + sources (once per connect)
        # Outbox draining happens on the publisher thread (so it can wait for
        # PUBACK before deleting) — not here on the network thread.

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        with self._lock:
            self._connected = False
        print("[mqtt] disconnected:", reason_code)

    def _on_message(self, client, userdata, msg):
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except Exception as e:
            print("[mqtt] bad command payload:", e)
            return
        # A valid-JSON but non-object payload ("hi", 123, [...]) would blow up on
        # .get() inside _handle_command; on some paho builds that kills the network
        # loop thread. Reject anything that isn't a command object.
        if not isinstance(payload, dict):
            print("[mqtt] ignoring non-object command payload:", type(payload).__name__)
            return
        try:
            self._handle_command(payload)
        except Exception as e:
            print("[mqtt] command handler error:", e)

    # ── Incoming command routing ──────────────────────────────────────────────

    def _handle_command(self, cmd: dict) -> None:
        ctype = (cmd.get("type") or "").lower()
        body  = cmd.get("body") or ""
        cid   = cmd.get("id")
        # Button presses are acked only AFTER the GUI thread has applied them
        # (see _on_button_done) so the ack carries the resulting screen state.
        ack_now = True

        if ctype == "flag":
            flag = str(body).lower().strip()
            mapped = _FLAG_MAP.get(flag)
            if mapped:
                self._overlay.push_flag(mapped, source="pitwall")
            else:
                print("[mqtt] unknown flag body:", body)
        elif ctype == "box_now":
            self._overlay.push_flag(
                "pit", message=str(body) or "BOX NOW", source="pitwall"
            )
        elif ctype in ("text", "message", "msg"):
            # Free-text message from the pit wall (e.g. "BOX IN 3 LAPS"). Renders
            # full-screen on the dash with the body as the headline — NOT styled
            # or labelled as a flag. body = the text to display.
            self._overlay.push_flag(
                "info", message=str(body), source="pitwall"
            )
        elif ctype == "position":
            # Race position from the pit wall. body is an int, a numeric string,
            # or an object {positionInClass|position: N}. Routed onto the bus so
            # AdminBackend applies it (same inbound-command pattern as flags).
            pos = None
            if isinstance(body, dict):
                pos = body.get("positionInClass", body.get("position"))
            else:
                try:
                    pos = int(str(body).strip())
                except (TypeError, ValueError):
                    pos = None
            if pos is not None:
                try:
                    self._bus.publish("event/race_position",
                                      {"position": int(pos), "source": "pitwall"})
                except (TypeError, ValueError):
                    print("[mqtt] bad position body:", body)
            else:
                print("[mqtt] bad position body:", body)
        elif ctype in ("race_time", "racetime", "race_clock"):
            # Server-authoritative race clock. The dash shows THIS instead of its
            # local timer once received, extrapolating between updates. body:
            #   {elapsedMs|elapsed|seconds: N, running: bool, reset: bool}
            # or a bare number (= elapsed seconds, running). Routed onto the bus
            # → AdminBackend.applyServerRaceTime (same pattern as position).
            elapsed = None
            running = True
            if isinstance(body, dict):
                if body.get("reset"):
                    elapsed = 0.0
                elif body.get("elapsedMs") is not None:
                    try:
                        elapsed = float(body["elapsedMs"]) / 1000.0
                    except (TypeError, ValueError):
                        elapsed = None
                else:
                    raw = body.get("elapsed", body.get("seconds"))
                    try:
                        elapsed = float(raw)
                    except (TypeError, ValueError):
                        elapsed = None
                running = bool(body.get("running", True))
            else:
                try:
                    elapsed = float(str(body).strip())
                except (TypeError, ValueError):
                    elapsed = None
            if elapsed is not None:
                self._bus.publish("event/race_time",
                                  {"elapsed_secs": max(0.0, elapsed),
                                   "running": running})
            else:
                print("[mqtt] bad race_time body:", body)
        elif ctype == "profile":
            # Server-driven driver-profile switch. body = profile name (str) or
            # {profile|name: str, config: int}. Routed onto the bus → Dashboard.
            prof = None
            cfg = None
            if isinstance(body, dict):
                prof = body.get("profile") or body.get("name")
                cfg = body.get("config")
            else:
                prof = str(body).strip() or None
            if prof:
                evt = {"profile": str(prof), "source": "pitwall"}
                if cfg is not None:
                    evt["config"] = cfg
                self._bus.publish("event/set_profile", evt)
            else:
                print("[mqtt] bad profile body:", body)
        elif ctype == "button":
            # Remote control: pit wall injects a physical-button press on the
            # driver dash (navigate menus / ACK overlays / open settings, etc.).
            # body = button name (str) or {key|button|name: str}. Routed onto
            # the bus → Dashboard marshals it to handle_button on the GUI thread
            # (same inbound-command pattern as flags/position/profile).
            key = body.get("key") or body.get("button") or body.get("name") \
                if isinstance(body, dict) else body
            mapped = _BUTTON_MAP.get(str(key).lower().strip()) if key else None
            if mapped:
                self._bus.publish("event/remote_button",
                                  {"key": mapped, "source": "pitwall", "id": cid})
                ack_now = cid is None
            else:
                print("[mqtt] unknown button body:", body)
        elif ctype in ("target_lap", "targetlap", "target"):
            # Target lap time for the driver dash (shown where current-lap used to
            # be). body = number of seconds, a "M:SS.t" string, or
            # {seconds|ms|time: ...}. Routed onto the bus → AdminBackend parses it.
            self._bus.publish("event/target_lap", body)
        elif ctype in ("best_lap", "bestlap", "best"):
            # Best (fastest achieved) lap time for the driver dash. Same body
            # formats as target_lap. Routed onto the bus → AdminBackend.
            self._bus.publish("event/best_lap", body)
        elif ctype in ("gap_ahead", "gap", "gapahead"):
            # Time gap (seconds) to the car in the position ahead of us in class.
            # Same body formats as target_lap ("SS.mmm", "M:SS.t", number, or
            # {seconds|ms|time}). Routed onto the bus → AdminBackend.
            self._bus.publish("event/gap_ahead", body)
        elif ctype in ("stint_start", "stintstart"):
            # Start the stint clock now (counts up from this moment).
            self._bus.publish("event/stint_cmd", {"action": "start"})
        elif ctype in ("stint_reset", "stintreset"):
            # Clear the stint (back to 0:00:00, correction wiped).
            self._bus.publish("event/stint_cmd", {"action": "reset"})
        elif ctype in ("stint_set", "stintset"):
            # Set the stint clock to an exact value now. body = "M:SS" or seconds.
            self._bus.publish("event/stint_cmd", {"action": "set", "body": body})
        elif ctype in ("stint_correction", "stint_correct", "stintcorrection"):
            # Adjust the stint clock. body = signed seconds or "±M:SS" (absolute
            # correction), or {"adjust": <signed>} for a relative nudge.
            self._bus.publish("event/stint_cmd", {"action": "correction", "body": body})
        elif ctype in ("race_set", "raceset"):
            # Server-authoritative race countdown: start counting down with this much
            # time remaining. body = {remaining_ms} | {remaining_s} | seconds | "H:MM:SS".
            self._bus.publish("event/race_cmd", {"action": "set", "body": body})
        elif ctype in ("race_clear", "raceclear"):
            # Clear the race countdown (no active race).
            self._bus.publish("event/race_cmd", {"action": "clear"})
        elif ctype in ("save_layout", "savelayout", "save_config"):
            # Pit wall asks the car to persist what the driver dash is showing
            # right now as the active profile's active layout config.
            self._bus.publish("event/save_layout", {"source": "pitwall"})
        elif ctype == "status":
            pass  # heartbeat — no driver-facing action
        else:
            routed = route_extra_command(ctype, body)
            if routed:
                self._bus.publish(*routed)
            else:
                print("[mqtt] unhandled command type:", ctype)

        if cid is not None and ack_now:
            self._publish_comm({"type": "ack", "ackId": cid})

    def _on_button_done(self, topic: str, data: Any) -> None:
        """GUI thread finished handling a pit-wall button press: ack it now, with
        the display_state seq before/after so the pit wall can tell "the screen
        changed" from "delivered but nothing happened" without guessing."""
        if not isinstance(data, dict) or data.get("id") is None:
            return
        self._publish_comm({
            "type":      "ack",
            "ackId":     data["id"],
            "key":       data.get("key"),
            "seqBefore": data.get("seqBefore"),
            "seq":       data.get("seq"),
        })

    def _on_driver_message(self, topic: str, data: Any) -> None:
        if not isinstance(data, dict):
            return
        self._publish_comm({
            "type":   "text",
            "body":   data.get("message", ""),
            "driver": data.get("driver", ""),
        })

    def _on_lap_completed(self, topic: str, data: Any) -> None:
        if isinstance(data, dict) and "lap_num" in data:
            # lap_num is the lap that just finished; the car is now on the next.
            with self._lock:
                self._lap_number = int(data["lap_num"]) + 1

    def _on_display_state(self, topic: str, data: Any) -> None:
        if isinstance(data, dict):
            with self._lock:
                self._display_state = data
            # Push the new screen state to the server right away as its own
            # message (event-driven, QoS'd), instead of waiting for the next
            # telemetry frame — which may be up to 250 ms away, is dropped under
            # uplink back-pressure, and gets replayed from the outbox after a
            # reconnect (stale states arriving late). Telemetry still embeds it
            # as the fallback / for the DB.
            self._publish_comm({"type": "display_state", "state": data})

    def _on_obd_status(self, topic: str, data: Any) -> None:
        if isinstance(data, dict):
            with self._lock:
                self._obd_status = data

    def _on_defs_changed(self, topic: str, data: Any) -> None:
        # Coalesce bursts (both dash windows fire this on one edit) into one send.
        with self._lock:
            connected = self._connected
            recent = (time.monotonic() - self._last_defs_ts) < 1.0
        if connected and not recent:
            self._publish_definitions()   # resend with the new thresholds

    def _on_display_position(self, topic: str, data: Any) -> None:
        try:
            pos = int(data.get("position")) if isinstance(data, dict) else int(data)
        except (TypeError, ValueError):
            return
        with self._lock:
            self._display_position = pos

    def _dash_anchors(self) -> dict:
        """Static dash clock/target anchors from race_config.json (mtime-cached).
        These do NOT tick — the pit wall extrapolates the countdown/stint locally
        from these anchors + the car clock (telemetry `ts`), so nothing has to be
        re-sent every second. Returns keys ready to drop into telemetry `extra`."""
        try:
            mt = os.path.getmtime(self._race_cfg_path)
        except OSError:
            return self._race_cfg_cache
        if mt != self._race_cfg_mtime:
            try:
                with open(self._race_cfg_path) as f:
                    cfg = json.load(f)
            except (OSError, ValueError):
                return self._race_cfg_cache
            def _f(k, d=0.0):
                try: return float(cfg.get(k) if cfg.get(k) is not None else d)
                except (TypeError, ValueError): return d
            start = cfg.get("start_epoch")
            dur   = _f("duration_secs", 21600.0)
            corr  = _f("correction_secs", 0.0)
            stint = cfg.get("stint_start_epoch")
            tgt   = _f("target_lap_secs"); best = _f("best_lap_secs"); gap = _f("gap_ahead_secs")
            out = {
                # ms epoch (car clock) when the race countdown hits 0 — null if not started
                "race_end_ms":    int((float(start) + dur + corr) * 1000) if start is not None else None,
                # ms epoch (car clock) the stint started — null if not started
                "stint_start_ms": int(float(stint) * 1000) if stint is not None else None,
                "stint_corr_s":   _f("stint_correction_secs", 0.0),
                # static lap targets (ms) / gap (s) — mirror what the dash shows
                "target_lap_ms":  int(tgt * 1000) if tgt > 0 else None,
                "best_lap_ms":    int(best * 1000) if best > 0 else None,
                "gap_s":          round(gap, 3) if gap > 0 else None,
            }
            self._race_cfg_cache = out
            self._race_cfg_mtime = mt
        return self._race_cfg_cache

    # ── Telemetry publishing ──────────────────────────────────────────────────

    def _build_telemetry(self) -> dict | None:
        self._load_session_id()
        sid = self._session_id
        if not sid:
            return None  # sessionId required — broker drops samples without it.

        values = self._store.get_sensor_values()
        payload: dict[str, Any] = {
            "sessionId": sid,
            "ts":        int(time.time() * 1000),
        }
        with self._lock:
            if self._lap_number is not None:
                payload["lapNumber"] = self._lap_number

        extra: dict[str, Any] = {}
        for key, val in values.items():
            field = _SCHEMA_MAP.get(key)
            if field:
                payload[field] = val
            elif key not in _SCHEMA_KEYS:
                extra[key] = val

        # Driver-dash mirror: report what the driver actually sees right now so
        # the pit wall can confirm a command landed (display_flag ≠ sent → mismatch).
        top = self._overlay.get_top_flag()
        with self._lock:
            display_state = self._display_state
            obd_status = self._obd_status
            display_position = self._display_position
        # Real OBD link status so the pit wall knows if engine data is live.
        if obd_status is not None:
            extra["obd"]           = obd_status
            extra["obd_connected"] = bool(obd_status.get("connected"))
        # Mirror the race position the dash is showing (0 = none shown).
        if display_position is not None:
            extra["display_position"] = display_position
        # Static dash clock/target anchors (race countdown end, stint start +
        # correction, target/best/gap). The pit wall extrapolates the ticking
        # clocks locally — nothing here changes second-to-second.
        for k, v in self._dash_anchors().items():
            if v is not None:
                extra[k] = v
        extra["display_flag"]    = _DISPLAY_FLAG_MAP.get(top["flag_type"], "") if top else ""
        extra["display_message"] = (top.get("message") or "") if top else ""
        if display_state is not None:
            # Full snapshot for exact reconstruction (driver/config/level/slots).
            extra["display_state"] = display_state
            # Flat fields for the simple panel-mirror parser: 3-element arrays in
            # [left, middle, right] order.
            extra["display_panels"]        = display_state.get("panels", [])
            extra["display_panel_names"]   = display_state.get("panelNames", [])
            extra["display_panel_sensors"] = display_state.get("panelSensors", [])
            # Valid profile names the server may switch to (flat convenience field).
            extra["available_profiles"]    = display_state.get("availableProfiles", [])

        if extra:
            payload["extra"] = extra
        return payload

    def _publish_loop(self) -> None:
        next_t  = time.monotonic()
        next_hb = time.monotonic()   # send first heartbeat ASAP
        while self._running:
            # Drain any unsent telemetry first (oldest → newest) so a reconnect
            # delivers the backlog before fresh live samples.
            self._flush_outbox()

            payload = self._build_telemetry()
            if payload is not None:
                self._publish_telemetry(payload)

            now = time.monotonic()
            if now >= next_hb:
                self._publish_status("online")
                next_hb = now + self._hb_interval

            next_t += self._interval
            sleep = next_t - time.monotonic()
            if sleep > 0:
                time.sleep(sleep)
            else:
                next_t = time.monotonic()  # fell behind; resync

    def _publish_definitions(self) -> None:
        """Send the full sensor catalog (key → source/category/unit/status) ONCE
        per connect on …/comm, so the server learns where every channel comes
        from without us tagging each telemetry frame."""
        try:
            from sensor_catalog import definitions_payload, SOURCE_LABELS, OBD_GAUGE_PROFILES
            from sensor_profiles import load_sensor_profiles
            sensors = definitions_payload()
            # Merge in the live gauge profiles so the pit-wall mirror renders
            # 1:1 with the dash: registry sensors (sensor_profiles.json, with
            # their menu index) AND the OBD gauge profiles the dash modules use
            # for obd_* channels. `dashLabel` is the exact name the driver sees.
            profs = load_sensor_profiles()
            obd_profs = {o["key"]: o for o in OBD_GAUGE_PROFILES}
            _NO_ALARM = 10 ** 8   # OBD profiles use a huge sentinel for "no alarm"
            for s in sensors:
                p = profs.get(s["key"])
                o = obd_profs.get(s["key"])
                if p:
                    s["min"]            = p.get("min")
                    s["warning"]        = p.get("warning")
                    s["alarm"]          = p.get("alarm")
                    s["max"]            = p.get("max")
                    s["alarmDirection"] = p.get("alarmDirection", "high")
                    s["dashLabel"]      = p.get("displayName", s["key"])
                    s["sensorIndex"]    = p.get("sensorIndex")
                elif o:
                    s["min"]            = o.get("min")
                    s["max"]            = o.get("max")
                    for k in ("warning", "alarm"):
                        v = o.get(k)
                        if v is not None and v < _NO_ALARM:
                            s[k] = v
                    s["alarmDirection"] = o.get("alarmDirection", "high")
                    s["dashLabel"]      = o.get("name", s["key"])
            msg = {
                "type":    "definitions",
                "carKey":  self._car_key,
                "ts":      int(time.time() * 1000),
                "sources": SOURCE_LABELS,
                "sensors": sensors,
            }
            self._client.publish(self._topic_comm, json.dumps(msg), qos=self._qos)
            with self._lock:
                self._last_defs_ts = time.monotonic()
            n_thr = sum(1 for s in sensors if "min" in s)
            print(f"[mqtt] published sensor definitions ({len(sensors)} sensors, {n_thr} with thresholds)")
        except Exception as e:
            print("[mqtt] definitions publish error:", e)

    def _publish_status(self, state: str) -> None:
        """
        Liveness heartbeat on …/comm. Unlike telemetry/comm, this is sent even
        when no sessionId is set — the point is to prove the link is alive
        between/​before sessions. sessionId is included when available.
        """
        with self._lock:
            connected  = self._connected
            lap        = self._lap_number
            obd_status = self._obd_status
        if not connected:
            return
        self._load_session_id()
        msg = {
            "type":    "status",
            "state":   state,
            "carKey":  self._car_key,
            "ts":      int(time.time() * 1000),
            "sessionId": self._session_id or None,
            "lapNumber": lap,
            "buffered":  self._outbox.count(),
            "droppedCongested": self._dropped_congested,  # live frames shed to back-pressure
            "obd":       obd_status,   # real OBD link status (None until reported)
        }
        try:
            self._client.publish(self._topic_comm, json.dumps(msg), qos=self._qos)
        except Exception as e:
            print("[mqtt] status publish error:", e)

    def _publish_telemetry(self, payload: dict) -> None:
        with self._lock:
            connected = self._connected
        if not connected:
            self._outbox.append(payload)   # persisted; survives restart
            return
        # Back-pressure guard: don't queue a new live frame while the previous
        # one is still unconfirmed. This caps in-flight live telemetry at ~1 so a
        # slow uplink can't fill the socket send buffer and stall the keepalive
        # ping. Dropped frames are intentional — telemetry is latest-wins and the
        # next fresh sample is ~0.25s away; the disk outbox still covers genuine
        # disconnects (handled above). The effect is an adaptive publish rate:
        # full 4 Hz on a good link, gracefully thinned on a congested one.
        last = self._last_tele_info
        if last is not None and not last.is_published():
            self._dropped_congested += 1
            return
        try:
            self._last_tele_info = self._client.publish(
                self._topic_tele, json.dumps(payload), qos=self._qos
            )
        except Exception as e:
            print("[mqtt] telemetry publish error:", e)
            self._outbox.append(payload)

    def _publish_comm(self, body: dict) -> None:
        self._load_session_id()
        if not self._session_id:
            return
        msg = {"sessionId": self._session_id, "ts": int(time.time() * 1000)}
        msg.update(body)
        try:
            self._client.publish(self._topic_comm, json.dumps(msg), qos=self._qos)
        except Exception as e:
            print("[mqtt] comm publish error:", e)

    def _flush_outbox(self) -> None:
        """Replay persisted telemetry (original ts preserved) after reconnect,
        deleting rows only once the broker confirms delivery (PUBACK). Runs on
        the publisher thread, so wait_for_publish() is safe — the paho network
        thread that processes acks is separate and won't deadlock."""
        with self._lock:
            connected = self._connected
        if not connected:
            return

        # Congestion gate: if the last live frame still hasn't been confirmed,
        # the uplink is backed up — don't pile the backlog on top. Re-publishing
        # rows whose PUBACKs are merely slow just spams duplicates into a stalled
        # socket (wasting the link and keeping the send buffer full). Skip this
        # tick; we resume draining the instant the link confirms a frame, so the
        # whole publisher becomes confirmation-paced to the real link speed.
        last = self._last_tele_info
        if last is not None and not last.is_published():
            return

        batch = self._outbox.peek(self._flush_batch)
        if not batch:
            return
        print(f"[mqtt] flushing {len(batch)} buffered samples")

        # Publish the whole batch first (acks pipeline), then confirm in order.
        infos: list[tuple[int, Any]] = []
        for rid, payload in batch:
            if payload is None:
                infos.append((rid, None))   # corrupt row → drop it
                continue
            # Mark as history: the server stores it but must not push it to the
            # cockpit as live (it would roll gauges / the dash mirror back).
            payload["replay"] = True
            try:
                info = self._client.publish(
                    self._topic_tele, json.dumps(payload), qos=self._qos
                )
                infos.append((rid, info))
            except Exception as e:
                print("[mqtt] buffer flush error:", e)
                break

        confirmed: list[int] = []
        # ONE shared time budget for the whole confirm loop, not 3 s per row: the
        # publisher thread also sends the liveness heartbeat, and a batch of 25 at
        # 3 s each could block it for over a minute on a slow link and trip the
        # keepalive. Rows still unconfirmed when the budget runs out stay queued
        # and retry next tick.
        deadline = time.monotonic() + 3.0
        for rid, info in infos:
            if info is None:
                confirmed.append(rid)       # corrupt row → safe to remove
                continue
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break                        # out of budget → keep the rest
            try:
                info.wait_for_publish(timeout=remaining)
                if info.is_published():
                    confirmed.append(rid)
                else:
                    break                    # not delivered → keep it and retry
            except (ValueError, RuntimeError):
                break                        # disconnected mid-flush → keep rest
        self._outbox.delete(confirmed)
