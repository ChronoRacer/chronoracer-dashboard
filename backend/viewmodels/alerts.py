"""Alarms, pit-wall flags, the takeover, the driver's message inbox and the
one-sentence verdict for the driver dash.

Exposed to QML as the `alerts` context property. Fed by OverlayManager (sensor
alarms and pit-wall flags, polled every 42 ms by tick()), the StateStore and
ChartDataService (verdict), and the event/inbox_clear bus topic (marshalled to
the GUI thread). It knows nothing of the dash itself: the dash's level, the
active driver and "republish display_state" come in as callables, and the dash
reaches it the same way (consume_button, recall_warning, snapshot, ...).
"""
import time
from typing import Callable

from PySide6.QtCore import QObject, Property, Signal, Slot, QTimer, QMetaObject, Qt

from backend.channels.stale import sensor_stale_after
from backend.controls.commands import takeover_ok_consumes
from backend.dash.ack_flash import AckFlash
from backend.dash.inbox import Inbox
from backend.dash.verdict import CALM
from backend.viewmodels.levels import _TAKEOVER_BLOCKING_LEVELS
import logging

log = logging.getLogger(__name__)


class AlertsViewModel(QObject):
    warningStatusChanged = Signal()
    flagOverlayChanged = Signal()
    inboxChanged = Signal()
    verdictChanged = Signal()
    takeoverAckFlashChanged = Signal()

    def __init__(
        self,
        bus,
        state_store,
        overlay_manager,
        chart_service,
        registry,
        *,
        dashboard_level: Callable[[], int] = lambda: 1,
        active_profile: Callable[[], str] = lambda: "",
        request_display_publish: Callable[[], None] = lambda: None,
        inbox_path: str = "inbox.json",
    ):
        super().__init__()
        self._bus = bus
        self._state_store = state_store
        self._overlay_manager = overlay_manager
        self._chart_service = chart_service
        # The channels this car has, their scales and limits — for the verdict.
        self._registry = registry
        self._dashboard_level = dashboard_level
        self._active_profile = active_profile
        self._request_display_publish = request_display_publish

        self._activeWarnings = []
        self._warningAcknowledged = False
        self._acknowledged_sensor_keys: set = set()  # keys suppressed by last ACK
        self._activeFlagOverlay: dict = {}
        self._inbox = Inbox(inbox_path)
        self._last_ack_ts: float = 0.0
        # 1.2 s "POTWIERDZONE" takeover flash after acknowledge_flag (R31) —
        # the boolean transitions are polled from tick()'s existing timer
        # (see there), not a new one.
        self._ack_flash = AckFlash()
        self._ack_flash_active = False

        self._verdict = {"level": "calm", "text": CALM, "key": None}
        self._verdict_last_ts = 0.0

        # Konsola Zjazd (task-11, spec R38): when the current pit stop began,
        # set by the dash's stop detector through stop_entered().
        self._stop_entered_ts: float | None = None

        # RaceInfoViewModel has no direct reference to the inbox, so a race_clear
        # command (see RaceInfoViewModel._on_race_cmd) reaches it via the bus
        # instead — marshalled to the GUI thread (see _on_inbox_clear).
        bus.subscribe("event/inbox_clear", self._on_inbox_clear)

        # Alarm/flag polling (split out of the old Dashboard.update_data tick).
        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(42)

        self.warningTimer = QTimer()
        self.warningTimer.timeout.connect(self.cycle_warnings)
        self.warningTimer.start(2000)

    @Slot()
    def tick(self):
        try:
            self._overlay_manager.tick()
            self.check_warnings()
            now = time.time()
            if now - self._verdict_last_ts >= 0.5:
                self._recompute_verdict()
            if self._ack_flash_active and not self._ack_flash.active(now):
                self._ack_flash_active = False
                self.takeoverAckFlashChanged.emit()
        except Exception as e:
            log.error("Error updating alerts: %s", e)

    # ---------- VERDICT (top strip) ----------
    @Property(str, notify=verdictChanged)
    def verdictLevel(self):
        return self._verdict["level"]

    @Property(str, notify=verdictChanged)
    def verdictText(self):
        return self._verdict["text"]

    @Property(str, notify=verdictChanged)
    def verdictKey(self):
        return self._verdict["key"] or ""

    # ---------- WARNING SYSTEM ----------
    @Property("QVariantList", notify=warningStatusChanged)
    def activeWarnings(self):
        return self._activeWarnings

    @Property(bool, notify=warningStatusChanged)
    def isWarningActive(self):
        return len(self._activeWarnings) > 0 and not self._warningAcknowledged

    @Property(bool, notify=warningStatusChanged)
    def hasAcknowledgedAlarms(self):
        """True when alarms are active but suppressed by ACK — badge strip shows."""
        return len(self._activeWarnings) > 0 and self._warningAcknowledged

    @Property(bool, notify=warningStatusChanged)
    def hasAlarms(self):
        return len(self._activeWarnings) > 0

    # ---------- FLAG OVERLAY ----------
    @Property("QVariantMap", notify=flagOverlayChanged)
    def activeFlagOverlay(self):
        return self._activeFlagOverlay

    @Property(bool, notify=flagOverlayChanged)
    def hasFlagOverlay(self):
        return bool(self._activeFlagOverlay)

    @staticmethod
    def _flag_kind_and_text(flag: dict) -> tuple[str, str]:
        """Shared by check_warnings (inbox logging) and takeoverState (QML
        summary) so both agree on how a raw OverlayManager flag dict maps to
        an inbox kind/headline."""
        flag_type = flag.get("flag_type", "")
        kind = "pit" if flag_type == "pit" else "info" if flag_type == "info" else "flag"
        text = flag.get("message") or f"{flag_type.upper()} FLAG"
        return kind, text

    @Property("QVariantMap", notify=inboxChanged)
    def takeoverState(self):
        """{id, kind, text, state} for the pit-wall takeover, derived solely
        from the inbox (`Inbox.takeover_state()`) — not the flag overlay,
        which is transient (auto-expires after 30 s) and cannot represent
        the "acked" state (`OverlayManager.acknowledge_flag` removes the
        overlay). The inbox is the single source of truth for takeover, so
        this notifies on `inboxChanged` (every mutation path already emits
        it: check_warnings, acknowledge_flag, inbox_mark_done, clear_inbox)."""
        return self._inbox.takeover_state()

    @Slot(str)
    def acknowledge_flag(self, overlay_id: str):
        self._overlay_manager.acknowledge_flag(overlay_id)
        self._inbox.ack(overlay_id)
        self._trigger_ack_flash()
        flag = self._overlay_manager.get_top_flag()
        self._activeFlagOverlay = flag if flag else {}
        self.flagOverlayChanged.emit()
        self.inboxChanged.emit()
        self._request_display_publish()

    def _trigger_ack_flash(self) -> None:
        """Common tail of acknowledge_flag() / _ack_expired_takeover(): starts
        the 1.2 s "POTWIERDZONE" AckFlash window and tells QML to re-read
        takeoverAckFlash right away (see there for the expiry side)."""
        self._last_ack_ts = time.time()
        self._ack_flash.trigger(self._last_ack_ts)
        self._ack_flash_active = True
        self.takeoverAckFlashChanged.emit()

    def _ack_expired_takeover(self, entry_id: str) -> None:
        """OK/Cancel dismissing a still-pending pit/info takeover whose
        OverlayManager entry already auto-expired (30 s) — fix round 1
        (Task 9 review): without this, `hasFlagOverlay` goes False on
        expiry but `takeoverState.state` (Inbox-derived, no timeout of its
        own — see Inbox.takeover_state()) stays "pending" forever, and
        handle_button's OK/Cancel only ever reached acknowledge_flag via
        `hasFlagOverlay` — an un-dismissable takeover. Same inbox-ack +
        AckFlash tail as acknowledge_flag, minus the OverlayManager /
        activeFlagOverlay bookkeeping (there's no overlay entry left to
        acknowledge)."""
        self._inbox.ack(entry_id)
        self._trigger_ack_flash()
        self.inboxChanged.emit()
        self._request_display_publish()

    @Property(bool, notify=takeoverAckFlashChanged)
    def takeoverAckFlash(self):
        """True for 1.2 s after acknowledge_flag (backend/dash/ack_flash.py) — the
        Takeover.qml "POTWIERDZONE" green screen. The property's own value
        transitions on its own timer-less clock (AckFlash.active(now)); the
        `takeoverAckFlashChanged` emit that tells QML to re-read it happens
        here on trigger, and from tick() when the window lapses."""
        return self._ack_flash.active(time.time())

    # ---------- INBOX (pit-wall message log) ----------
    @Property("QVariantList", notify=inboxChanged)
    def inbox(self):
        return self._inbox.items()

    @Slot(str)
    def inbox_mark_done(self, id: str):
        if self._inbox.mark_done(id):
            self.inboxChanged.emit()
            self._request_display_publish()

    @Slot()
    def clear_inbox(self):
        self._inbox.clear()
        self.inboxChanged.emit()

    def _on_inbox_clear(self, topic, data):
        """Bus callback (pit-wall link thread) for the pit wall's race-clear command:
        wipe the driver message inbox. Marshalled to the GUI thread."""
        QMetaObject.invokeMethod(self, "clear_inbox", Qt.QueuedConnection)

    # ---------- KONSOLA ZJAZD (pit-stop checklist, task-11) ----------
    @Property("QVariantList", notify=inboxChanged)
    def stopChecklist(self):
        """Inbox entries ("boks zamówił") from the 10 minutes before this
        stop began — pit/info messages only (an outgoing driver message has
        kind "message" and is excluded naturally)."""
        if self._stop_entered_ts is None:
            return []
        cutoff = self._stop_entered_ts - 600.0
        return [
            {"id": e["id"], "text": e["text"], "done": e["done"]}
            for e in self._inbox.items()
            if e.get("kind") in ("pit", "info") and e.get("ts", 0.0) >= cutoff
        ]

    def stop_entered(self) -> None:
        """The dash's stop detector saw the car come to a standstill."""
        self._stop_entered_ts = time.time()
        self.inboxChanged.emit()   # stopChecklist's window just moved

    def check_warnings(self):
        overlays = self._overlay_manager.get_active_overlays()
        # Only CRITICAL_ALARM (sensor >= alarm threshold) triggers the alarm display.
        # WARNING (sensor >= warning threshold only) is intentionally excluded.
        self._activeWarnings = [
            {
                "name":       o["display_name"],
                "sensor_key": o.get("sensor_key", ""),
                "value":      o["value"],
                "alarm":      o["threshold"],
                "over":       round(o["value"] - o["threshold"], 2),
                "offline":    False,
            }
            for o in overlays
            if o["type"] == "CRITICAL_ALARM" and o["value"] is not None
        ]
        if not self._activeWarnings:
            self._warningAcknowledged = False
            self._acknowledged_sensor_keys.clear()
        elif self._warningAcknowledged:
            # If any sensor key is active that wasn't part of the ACK set,
            # drop suppression so the bar slides back in for the new alarm.
            current_keys = {w["sensor_key"] for w in self._activeWarnings if w["sensor_key"]}
            if current_keys - self._acknowledged_sensor_keys:
                self._warningAcknowledged = False
                self._acknowledged_sensor_keys.clear()
        self.warningStatusChanged.emit()

        # Flag overlay (separate signal so QML can bind cleanly)
        flag = self._overlay_manager.get_top_flag()
        new_flag = flag if flag else {}
        if new_flag != self._activeFlagOverlay:
            prev_id = self._activeFlagOverlay.get("id")
            if new_flag and new_flag.get("id") != prev_id:
                kind, text = self._flag_kind_and_text(new_flag)
                self._inbox.add_incoming(new_flag["id"], kind, text)
                self.inboxChanged.emit()
                self._request_display_publish()
            self._activeFlagOverlay = new_flag
            self.flagOverlayChanged.emit()

    @Slot()
    def acknowledge_warning(self):
        # Record exactly which sensor keys we're suppressing so new ones still alert
        self._acknowledged_sensor_keys = {
            o.get("sensor_key", "") for o in self._overlay_manager.get_active_overlays()
            if o.get("sensor_key")
        }
        self._warningAcknowledged = True
        self._overlay_manager.acknowledge_all_sensor_overlays()
        self.warningStatusChanged.emit()

    def cycle_warnings(self):
        if self.isWarningActive:
            self.warningStatusChanged.emit()

    def _takeover_summary(self):
        p = self._inbox.pending()
        if p is None:
            return None
        return {
            "text": p["text"],
            "state": "acked" if p["acked"] else "pending",
            "acked_ago_secs": (time.time() - p["ackedTs"]) if p["ackedTs"] else None,
        }

    def _recompute_verdict(self):
        """One-sentence verdict for the top strip, recomputed at most every
        500 ms from tick(). Only emits + republishes display_state when
        the verdict actually changes."""
        from backend.dash.verdict import compute_verdict
        values = self._state_store.get_sensor_values(); stamps = self._state_store.get_sensor_timestamps()
        now, mono = time.time(), time.monotonic()
        channels = []
        for key, thr in self._registry.thresholds().items():
            fresh = key in values and mono - stamps.get(key, 0.0) <= sensor_stale_after(key)
            channels.append({"key": key, "label": thr["label"], "unit": thr["unit"], "value": values.get(key), "fresh": fresh, "threshold": thr, "stats": None})
        # C1: don't fetch stats() for every channel — it's a bounded-but-still-
        # not-free ring scan. Determine the verdict from value+threshold alone
        # first (compute_verdict already handles stats=None), then fetch stats
        # only for the single worst "watch" channel that _watch_text needs it
        # for (none at all for alarm/calm).
        v = compute_verdict(channels, self._takeover_summary())
        if v["level"] == "watch" and v["key"] is not None:
            st = self._chart_service.stats(v["key"], 1200)
            if st is not None:
                for c in channels:
                    if c["key"] == v["key"]:
                        c["stats"] = st
                        break
                v = compute_verdict(channels, self._takeover_summary())
        self._verdict_last_ts = now
        if v != self._verdict:
            self._verdict = v; self.verdictChanged.emit(); self._request_display_publish()

    # ---------- THE DASH'S SIDE (injected into DashViewModel) ----------
    def consume_button(self, button: str) -> bool:
        """Whether an active alarm/flag/takeover takes this press: then it
        must NOT leak to the modules, so the dash asks before buttonPressed."""
        if self.isWarningActive and button in ("OK", "Cancel"):
            self.acknowledge_warning()
            return True

        if self.hasFlagOverlay and button in ("OK", "Cancel"):
            flag_id = self._activeFlagOverlay.get("id", "")
            if flag_id:
                self.acknowledge_flag(flag_id)
            return True

        # Fix round 1 (Task 9 review): the OverlayManager flag/message entry
        # auto-expires after 30 s (hasFlagOverlay -> False) but the Inbox
        # entry backing takeoverState doesn't expire on its own — so a
        # still-pending pit/info takeover must stay dismissable by OK/Cancel
        # even after the overlay's gone, or it becomes stuck on screen.
        # Fix round 2 (Task 9 re-review): only when the takeover is actually
        # the visible top layer — legacy overlay Loaders now paint above it
        # (fix round 1's z-order fix), and a driver navigating LEVEL_SECTION/
        # LEVEL_GAUGE_MENU has a real, visible thing under their cursor too.
        # Pure decision in backend.controls.commands.takeover_ok_consumes (unit
        # tested without Qt, tests/test_navigation.py).
        takeover_state = self.takeoverState
        if button in ("OK", "Cancel") and takeover_ok_consumes(
            self._dashboard_level(), self.hasFlagOverlay,
            takeover_state.get("state") == "pending", _TAKEOVER_BLOCKING_LEVELS,
        ):
            self._ack_expired_takeover(takeover_state["id"])
            return True
        return False

    def recall_warning_pending(self) -> bool:
        """An acknowledged alarm is still active — ↓ on the plain dash shows it again."""
        return self._warningAcknowledged and bool(self._activeWarnings)

    def recall_warning(self) -> None:
        self._warningAcknowledged = False
        self.warningStatusChanged.emit()

    def ack_pending(self) -> bool:
        """An alarm, flag or pit message is on screen waiting for OK/Cancel."""
        return bool(self.isWarningActive or self.hasFlagOverlay
                    or self.takeoverState.get("state") == "pending")

    def snapshot(self) -> dict:
        """The verdict and the takeover for the dash's display_state."""
        takeover_state = self.takeoverState
        takeover = None if takeover_state.get("state") == "none" else takeover_state
        return {"verdict": self._verdict, "takeover": takeover}

    # ---------- DRIVER MESSAGES ----------
    def post_driver_message(self, message: str) -> None:
        """A driver → pit-wall message: into the inbox and onto the bus."""
        self._inbox.add_outgoing(message)
        self.inboxChanged.emit()
        self._bus.publish("event/driver_message", {
            "message": message,
            "driver":  self._active_profile(),
            "ts":      time.time(),
        })
