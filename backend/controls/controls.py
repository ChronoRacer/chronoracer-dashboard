"""
Controls — every setting and action the car accepts, declared once, applied
through one entry point, whether the change comes from the car itself (driver
input, menu) or from outside (pit wall).

    controls.apply("night", True, source="local")     # keyboard / menu
    controls.apply("night", True, source="remote")    # pit-wall command — same path

apply() resolves the name (aliases, any case), checks the policy for that
source, validates and normalises the value with the control's parser, delivers
the result (a bus event or a registered handler) and announces it on the bus as
"control/applied". Nothing raises out of apply(); every outcome is a Result
with a reason the caller can log or send back in an ack.

Delivery reuses the bus events the app already handled before this module
existed (event/night, event/set_layout, event/race_time, ...), so the consumers
are unchanged — controls only decide WHETHER and WHAT gets delivered.

Policy (who may change what) lives in controls_policy.json, not in code:
    {"night": {"local": true, "remote": true}, "driver_profile": {"remote": false}}
Missing file / missing entry → allowed from both sources.

Adding a control = one Control(...) entry in CONTROLS below. Nothing else.
"""

import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import logging

log = logging.getLogger(__name__)

# ── pit-wall command routing (tire_targets, fuel_per_lap, pit_target, night) ──
# (ctype, body) -> (bus topic, payload) for TelemetryBus.publish, or None when
# the command or its body isn't recognised.
_TIRE_KEYS = ("fl", "fr", "rl", "rr")

_TRUE_STRINGS = {"1", "true", "on", "yes"}
_FALSE_STRINGS = {"0", "false", "off", "no"}


def _to_float(val):
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _to_bool(val):
    if isinstance(val, str):
        s = val.strip().lower()
        if s in _TRUE_STRINGS:
            return True
        if s in _FALSE_STRINGS:
            return False
        return None
    return bool(val)


def route_extra_command(ctype: str, body) -> "tuple[str, dict] | None":
    ctype = (ctype or "").lower()

    if ctype == "tire_targets":
        if not isinstance(body, dict):
            return None
        payload = {}
        for k in _TIRE_KEYS:
            if k in body:
                v = _to_float(body[k])
                if v is not None:
                    payload[k] = v
        if not payload:
            return None
        return ("event/tire_targets", payload)

    if ctype == "fuel_per_lap":
        if isinstance(body, dict):
            body = body.get("pct", body)
        pct = _to_float(body)
        if pct is None:
            return None
        return ("event/fuel_per_lap", {"pct": pct})

    if ctype == "pit_target":
        if isinstance(body, dict):
            body = body.get("seconds", body)
        secs = _to_float(body)
        if secs is None:
            return None
        return ("event/pit_target", {"seconds": secs})

    if ctype == "night":
        if isinstance(body, dict):
            body = body.get("night", body)
        night = _to_bool(body)
        if night is None:
            return None
        return ("event/night", {"night": night})

    return None


SOURCES = ("local", "remote")
# value written into payloads that carry a "source" field (kept as before so
# existing consumers see identical events)
_SOURCE_LABEL = {"local": "car", "remote": "pitwall"}

# Pit-wall flag vocabulary → overlay flag types the dash styles.
FLAG_MAP = {
    "green": "green", "yellow": "yellow", "red": "red", "blue": "blue",
    "white": "white", "fcy": "safety", "safety_car": "safety",
}
# Button vocabulary (with common aliases) → canonical dash buttons.
BUTTON_MAP = {
    "left": "Left", "right": "Right", "up": "Up", "arrow_up": "Up",
    "down": "Down", "arrow_down": "Down", "ok": "OK", "enter": "OK",
    "select": "OK", "cancel": "Cancel", "back": "Cancel", "esc": "Cancel",
    "escape": "Cancel", "menu": "Menu",
}
MAX_LAYOUTS = 8   # driver_manager.MAX_CONFIGS


@dataclass(frozen=True)
class Control:
    name: str
    kind: str                          # "setting" (has a current value) | "action" (one-off)
    parse: Callable[[Any, dict], Any]  # (value, ctx) -> payload delivered as-is | None if invalid
    topic: Optional[str] = None        # bus topic the payload is published to …
    handler: Optional[str] = None      # … or the name of a handler registered with ControlCenter
    aliases: tuple = ()
    label: str = ""
    schema: dict = field(default_factory=dict)   # for menus / the outside: type, enum, range, unit
    limited: bool = True       # counts against the remote rate limit (False: driver safety messages)
    min_interval: float = 0.0  # remote: min seconds between two applies of THIS control (GUI-heavy ones)
    quiet: bool = False        # periodic info: no log line, not echoed on control/applied
    deferred: bool = False     # the consumer reports the effective value itself (ControlCenter.report)


@dataclass(frozen=True)
class Result:
    ok: bool
    reason: str  # ok | unknown | bad_source | not_allowed | invalid | busy | rate_limited | error
    name: str = ""
    payload: Any = None


# ── value parsers (pure; return None for anything invalid) ──────────────────
def _num(v) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def _pick(v, *keys):
    """A dict body's first present key, else the body itself."""
    if isinstance(v, dict):
        for k in keys:
            if k in v:
                return v[k]
    return v


def _p_flag(v, ctx):
    mapped = FLAG_MAP.get(str(_pick(v, "flag", "type")).lower().strip())
    return {"type": mapped, "message": "", "source": ctx["label"]} if mapped else None


def _p_box_now(v, ctx):
    return {"type": "pit", "message": str(_pick(v, "message", "text") or "") or "BOX NOW",
            "source": ctx["label"]}


def _p_message(v, ctx):
    return {"type": "info", "message": str(_pick(v, "message", "text") or ""), "source": ctx["label"]}


def _p_position(v, ctx):
    try:
        if isinstance(v, dict):                   # as before: int(value) — 3.7 → 3, "3" → 3
            raw = v.get("positionInClass", v.get("position"))
            if raw is None or isinstance(raw, bool):
                return None
            pos = int(raw)
        else:                                     # as before: a bare value must read as an integer
            pos = int(str(v).strip())
    except (TypeError, ValueError, OverflowError):
        return None
    return {"position": pos, "source": ctx["label"]}


def _p_race_time(v, ctx):
    running = True
    if isinstance(v, dict):
        if v.get("reset"):
            elapsed = 0.0
        elif v.get("elapsedMs") is not None:
            ms = _num(v["elapsedMs"])
            elapsed = None if ms is None else ms / 1000.0
        else:
            elapsed = _num(v.get("elapsed", v.get("seconds")))
        running = bool(v.get("running", True))
    else:
        elapsed = _num(str(v).strip()) if v is not None else None
    if elapsed is None:
        return None
    return {"elapsed_secs": max(0.0, elapsed), "running": running}


def _p_driver_profile(v, ctx):
    if isinstance(v, dict):
        name, cfg = v.get("profile") or v.get("name"), v.get("config")
    else:
        name, cfg = (str(v).strip() if v is not None else ""), None
    if not name:
        return None
    out = {"profile": str(name), "source": ctx["label"]}
    if cfg is not None:
        out["config"] = cfg
    return out


def _p_layout(v, ctx):
    """index 0..MAX_LAYOUTS-1, or a step of ±1. A number is always an index;
    a step is text: "+1", "-1", "next", "prev", "config:+1" (input vocabulary),
    or {"step": ±1}. Also "2" and {"index": 2}."""
    if isinstance(v, dict):
        if "step" in v:
            step = v["step"]
            if isinstance(step, bool) or step not in (1, -1):
                return None
            v = "+1" if step == 1 else "-1"
        elif "index" in v:
            v = v["index"]
        else:
            return None
    if isinstance(v, bool):
        return None
    if isinstance(v, int):                         # a number is always an index
        return {"index": v, "source": ctx["label"]} if 0 <= v < MAX_LAYOUTS else None
    s = str(v).strip().lower()
    if s.startswith("config:"):
        s = s[len("config:"):]
    if s in ("+1", "next"):
        return {"step": 1, "source": ctx["label"]}
    if s in ("-1", "prev", "previous"):
        return {"step": -1, "source": ctx["label"]}
    if s.isascii() and s.isdigit() and len(s) <= 2 and int(s) < MAX_LAYOUTS:
        return {"index": int(s), "source": ctx["label"]}
    return None


def _p_button(v, ctx):
    key = (v.get("key") or v.get("button") or v.get("name")) if isinstance(v, dict) else v
    mapped = BUTTON_MAP.get(str(key).lower().strip()) if key else None
    if not mapped:
        return None
    return {"key": mapped, "source": ctx["label"], "id": ctx["meta"].get("id")}


def _p_passthrough(v, ctx):
    """Lap/gap times: RaceInfoViewModel parses the many accepted formats itself, so
    the value is delivered unchanged; only a missing value is rejected."""
    return v


def _p_const(payload):
    return lambda v, ctx: dict(payload)


def _p_stint_body(action):
    return lambda v, ctx: None if v is None else {"action": action, "body": v}


def _p_save_layout(v, ctx):
    return {"source": ctx["label"]}


def _p_extra(name):
    """Controls whose parsing already lives in commands.route_extra_command."""
    def parse(v, ctx):
        routed = route_extra_command(name, v)
        return routed[1] if routed else None
    return parse


def _p_limit(v, ctx):
    """{"key": channel, "warning": n|null, "alarm": n|null} — one channel's
    thresholds for this car (backend/channels/registry.py)."""
    if not isinstance(v, dict) or not isinstance(v.get("key"), str) or not v["key"]:
        return None
    out = {"key": v["key"]}
    for f in ("warning", "alarm"):
        if f not in v:
            continue                      # not sent: keep the current value
        if v[f] is None:
            out[f] = None                 # explicit null: no alarm on that side
        else:
            n = _num(v[f])
            if n is None:
                return None
            out[f] = n
    return out


# ── the registry ────────────────────────────────────────────────────────────
CONTROLS = [
    # driver-facing messages (full-screen takeover)
    Control("flag", "action", _p_flag, handler="overlay", label="Flaga", limited=False,
            schema={"type": "enum", "values": sorted(FLAG_MAP)}),
    Control("box_now", "action", _p_box_now, handler="overlay", label="Zjazd do boksu", limited=False,
            schema={"type": "text", "optional": True}),
    Control("message", "action", _p_message, handler="overlay", aliases=("text", "msg"), limited=False,
            label="Wiadomość do kierowcy", schema={"type": "text"}),
    # screen
    Control("night", "setting", _p_extra("night"), topic="event/night", label="Tryb nocny", min_interval=0.5,
            schema={"type": "bool"}),
    Control("layout", "setting", _p_layout, topic="event/set_layout", label="Układ ekranu",
            min_interval=0.5, deferred=True,
            schema={"type": "int", "min": 0, "max": MAX_LAYOUTS - 1, "step": [-1, 1]}),
    Control("driver_profile", "setting", _p_driver_profile, topic="event/set_profile", min_interval=1.0,
            aliases=("profile",), label="Profil kierowcy", schema={"type": "text"}),
    Control("button", "action", _p_button, topic="event/remote_button", label="Przycisk", quiet=True,
            schema={"type": "enum", "values": sorted(set(BUTTON_MAP.values()))}),
    Control("save_layout", "action", _p_save_layout, topic="event/save_layout", min_interval=1.0,
            aliases=("savelayout", "save_config"), label="Zapisz układ"),
    # race information
    Control("position", "setting", _p_position, topic="event/race_position", quiet=True,
            label="Pozycja w klasie", schema={"type": "int", "min": 1}),
    Control("race_time", "setting", _p_race_time, topic="event/race_time", quiet=True,
            aliases=("racetime", "race_clock"), label="Czas wyścigu",
            schema={"type": "seconds"}),
    Control("target_lap", "setting", _p_passthrough, topic="event/target_lap", quiet=True,
            aliases=("targetlap", "target"), label="Docelowe okrążenie", schema={"type": "laptime"}),
    Control("best_lap", "setting", _p_passthrough, topic="event/best_lap", quiet=True,
            aliases=("bestlap", "best"), label="Najlepsze okrążenie", schema={"type": "laptime"}),
    Control("gap_ahead", "setting", _p_passthrough, topic="event/gap_ahead", quiet=True,
            aliases=("gap", "gapahead"), label="Strata do auta przed", schema={"type": "seconds"}),
    Control("race_set", "action", _p_stint_body("set"), topic="event/race_cmd",
            aliases=("raceset",), label="Ustaw odliczanie wyścigu", schema={"type": "seconds"}),
    Control("race_clear", "action", _p_const({"action": "clear"}), topic="event/race_cmd",
            aliases=("raceclear",), label="Wyczyść odliczanie wyścigu"),
    # stint clock
    Control("stint_start", "action", _p_const({"action": "start"}), topic="event/stint_cmd",
            aliases=("stintstart",), label="Start stintu"),
    Control("stint_reset", "action", _p_const({"action": "reset"}), topic="event/stint_cmd",
            aliases=("stintreset",), label="Reset stintu"),
    Control("stint_set", "action", _p_stint_body("set"), topic="event/stint_cmd",
            aliases=("stintset",), label="Ustaw stint", schema={"type": "seconds"}),
    Control("stint_correction", "action", _p_stint_body("correction"), topic="event/stint_cmd",
            aliases=("stint_correct", "stintcorrection"), label="Korekta stintu",
            schema={"type": "seconds"}),
    # targets for the driver
    Control("tire_targets", "setting", _p_extra("tire_targets"), topic="event/tire_targets",
            label="Docelowe ciśnienia opon", schema={"type": "tires", "unit": "bar", "min": 0.5, "max": 5.0}),
    Control("fuel_per_lap", "setting", _p_extra("fuel_per_lap"), topic="event/fuel_per_lap",
            label="Paliwo na okrążenie", schema={"type": "number", "unit": "%", "min": 0, "max": 100}),
    Control("pit_target", "setting", _p_extra("pit_target"), topic="event/pit_target",
            label="Docelowy czas postoju", schema={"type": "number", "unit": "s", "min": 0, "max": 3600}),
    # this car's alarm thresholds, one channel at a time
    Control("limit", "setting", _p_limit, topic="event/set_limit", label="Próg kanału",
            schema={"type": "limit", "fields": ["key", "warning", "alarm"]}),
]


# ── policy ──────────────────────────────────────────────────────────────────
def load_policy(path: Optional[str], controls=CONTROLS) -> dict:
    """{control_name: {"local": bool, "remote": bool}} from a JSON file.
    Never raises: a missing/unreadable/malformed file or entry falls back to
    "allowed from both sources" for that control, with a warning."""
    names = {c.name for c in controls}
    policy = {n: {s: True for s in SOURCES} for n in names}
    if not path or not os.path.exists(path):
        return policy
    try:
        with open(path) as f:
            data = json.load(f)
    except (OSError, ValueError) as e:
        log.warning(f"[controls] policy file {path} unreadable ({e}) — everything allowed")
        return policy
    if not isinstance(data, dict):
        log.info(f"[controls] policy file {path} is not an object — everything allowed")
        return policy
    for name, entry in data.items():
        if name.startswith("_"):            # comments / metadata
            continue
        if name not in names:
            log.warning(f"[controls] policy: unknown control {name!r} ignored")
            continue
        if not isinstance(entry, dict):
            log.info(f"[controls] policy: {name!r} is not an object — default kept")
            continue
        for src in SOURCES:
            if src in entry:
                if isinstance(entry[src], bool):
                    policy[name][src] = entry[src]
                else:
                    log.info(f"[controls] policy: {name}.{src} must be true/false — default kept")
    return policy


class _TokenBucket:
    def __init__(self, rate: float, burst: float, clock):
        self.rate, self.burst, self.clock = rate, burst, clock
        self.tokens, self.t = burst, clock()

    def take(self) -> bool:
        now = self.clock()
        elapsed = max(0.0, now - self.t)            # a clock that steps back refills nothing
        self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
        self.t = now
        if self.tokens >= 1:
            self.tokens -= 1
            return True
        return False


class ControlCenter:
    def __init__(self, bus, controls=CONTROLS, policy: Optional[dict] = None,
                 handlers: Optional[dict] = None, clock=time.time, mono=time.monotonic,
                 remote_rate: float = 20.0, remote_burst: float = 40.0):
        self._bus = bus
        self._controls = {c.name: c for c in controls}
        self._names = {}
        for c in controls:
            for n in (c.name,) + tuple(c.aliases):
                key = n.lower()
                if key in self._names:
                    raise ValueError(f"control name {n!r} used twice")
                self._names[key] = c.name
            if bool(c.topic) == bool(c.handler):
                raise ValueError(f"control {c.name!r} needs exactly one of topic/handler")
        self._policy = policy or load_policy(None, controls)
        self._handlers = dict(handlers or {})
        self._guards: dict = {}
        self._clock = clock                 # wall clock: timestamps in reports only
        self._mono = mono                   # monotonic: every rate decision
        self._lock = threading.Lock()
        self._state: dict = {}              # setting name → last applied {value, source, ts}
        self._bucket = _TokenBucket(remote_rate, remote_burst, mono)
        self._last_remote: dict = {}        # control name → mono time of its last remote apply
        self._last_limit_log = -1e9

    def register_handler(self, name: str, fn: Callable[[str, Any], None]) -> None:
        self._handlers[name] = fn

    def register_guard(self, name: str, fn: Callable[[Any, str], Optional[str]]) -> None:
        """fn(payload, source) -> None to allow, or a reason ("busy", "invalid")
        to refuse — for checks only the consumer can make (menu open, profile
        exists). Runs on the caller's thread, so it must only read."""
        canon = self.resolve(name)
        if canon is None:
            raise ValueError(f"guard for unknown control {name!r}")
        self._guards[canon] = fn

    def resolve(self, name) -> Optional[str]:
        if not isinstance(name, str):
            return None
        return self._names.get(name.strip().lower())

    def apply(self, name, value=None, *, source: str, meta: Optional[dict] = None) -> Result:
        canon = self.resolve(name)
        if canon is None:
            return Result(False, "unknown", str(name))
        if source not in SOURCES:
            return Result(False, "bad_source", canon)
        if not self._policy.get(canon, {}).get(source, True):
            log.warning(f"[controls] {source} {canon} refused by policy")
            return Result(False, "not_allowed", canon)
        ctl = self._controls[canon]
        if source == "remote" and ctl.limited:
            with self._lock:
                allowed = self._bucket.take()
            if not allowed:
                now = self._mono()
                if now - self._last_limit_log > 1.0:
                    log.info("[controls] remote commands arriving too fast — dropping")
                    self._last_limit_log = now
                return Result(False, "rate_limited", canon)
        ctx = {"source": source, "label": _SOURCE_LABEL[source], "meta": dict(meta or {})}
        try:
            payload = ctl.parse(value, ctx)
        except Exception as e:                     # a parser bug must not escape
            log.warning(f"[controls] {canon}: parser error {e!r}")
            return Result(False, "error", canon)
        if payload is None:
            log.info(f"[controls] {source} {canon}: invalid value {value!r}"[:200])
            return Result(False, "invalid", canon)
        guard = self._guards.get(canon)
        if guard is not None:
            try:
                refused = guard(payload, source)
            except Exception as e:
                log.warning(f"[controls] {canon}: guard error {e!r}")
                return Result(False, "error", canon, payload)
            if refused:
                log.warning(f"[controls] {source} {canon} refused: {refused}")
                return Result(False, str(refused), canon, payload)
        if source == "remote" and ctl.min_interval > 0:
            with self._lock:
                now = self._mono()
                last = self._last_remote.get(canon)
                too_soon = last is not None and 0 <= now - last < ctl.min_interval
                if not too_soon:
                    self._last_remote[canon] = now
            if too_soon:
                return Result(False, "rate_limited", canon, payload)
        try:
            if ctl.handler:
                fn = self._handlers.get(ctl.handler)
                if fn is None:
                    log.info(f"[controls] {canon}: no {ctl.handler!r} handler registered")
                    return Result(False, "error", canon)
                fn(canon, payload)
            else:
                self._bus.publish(ctl.topic, payload)
        except Exception as e:
            log.warning(f"[controls] {canon}: delivery failed {e!r}")
            return Result(False, "error", canon, payload)
        if not ctl.quiet:
            log.info(f"[controls] {source} {canon} {payload!r}"[:200])
        if not ctl.deferred:
            self._record(ctl, payload, source)
        return Result(True, "ok", canon, payload)

    def report(self, name, value, source: str) -> None:
        """For deferred controls: the consumer reports the value that actually
        took effect (e.g. the layout index after the screen switched)."""
        canon = self.resolve(name)
        if canon is None or source not in SOURCES:
            log.warning(f"[controls] report for unknown control/source {name!r}/{source!r} ignored")
            return
        self._record(self._controls[canon], value, source)

    def _record(self, ctl: Control, payload, source: str) -> None:
        ts = self._clock()
        if ctl.kind == "setting":
            with self._lock:
                self._state[ctl.name] = {"value": payload, "source": source, "ts": ts}
        if ctl.quiet:
            return
        try:
            self._bus.publish("control/applied",
                              {"name": ctl.name, "kind": ctl.kind, "source": source,
                               "value": payload, "ts": ts})
        except Exception as e:
            log.warning(f"[controls] {ctl.name}: announce failed {e!r}")

    def state(self) -> dict:
        """Last applied value of every setting (for the outside / diagnostics)."""
        with self._lock:
            return {k: dict(v) for k, v in self._state.items()}

    def describe(self) -> list:
        """Every control with its schema and policy — the car's control contract."""
        return [{"name": c.name, "kind": c.kind, "label": c.label, "aliases": list(c.aliases),
                 "schema": dict(c.schema), "allowed": dict(self._policy.get(c.name, {}))}
                for c in self._controls.values()]


def build_control_center(bus, push_flag: Callable, policy_path: Optional[str] = None) -> ControlCenter:
    """The ControlCenter the app runs with: policy from policy_path and the
    driver messages (flag / box_now / message) shown through push_flag
    (OverlayManager.push_flag)."""
    cc = ControlCenter(bus, policy=load_policy(policy_path))
    cc.register_handler("overlay", lambda name, p: push_flag(
        p["type"], message=p.get("message", ""), source=p.get("source", "car")))
    return cc

