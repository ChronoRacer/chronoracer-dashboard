"""
TelemetryBus — thread-safe in-process pub/sub.

Topic conventions:
  sensor/{key}       — a sensor value update (data = float)
  event/{type}       — an application event (data = dict)
  can/heartbeat      — CAN heartbeat received
  can/raw/{id}       — raw CAN frame (data = bytes)

Subscription types:
  subscribe(exact_topic, cb)         — fires only for that exact topic
  subscribe_prefix(prefix, cb)       — fires for any topic starting with prefix
"""
import threading
from collections import defaultdict
from typing import Any, Callable
import logging

log = logging.getLogger(__name__)


class TelemetryBus:
    def __init__(self):
        self._lock = threading.RLock()
        # exact topic -> list of callbacks
        self._exact: dict[str, list[Callable]] = defaultdict(list)
        # prefix -> list of callbacks  (checked for every publish)
        self._prefix: list[tuple[str, Callable]] = []

    # ── exact subscriptions ──────────────────────────────────────────────────

    def subscribe(self, topic: str, cb: Callable) -> None:
        with self._lock:
            if cb not in self._exact[topic]:
                self._exact[topic].append(cb)

    def unsubscribe(self, topic: str, cb: Callable) -> None:
        with self._lock:
            try:
                self._exact[topic].remove(cb)
            except ValueError:
                pass

    # ── prefix subscriptions ─────────────────────────────────────────────────

    def subscribe_prefix(self, prefix: str, cb: Callable) -> None:
        """Fire cb(topic, data) for any published topic starting with prefix."""
        with self._lock:
            if (prefix, cb) not in self._prefix:
                self._prefix.append((prefix, cb))

    def unsubscribe_prefix(self, prefix: str, cb: Callable) -> None:
        with self._lock:
            try:
                self._prefix.remove((prefix, cb))
            except ValueError:
                pass

    # ── publish ──────────────────────────────────────────────────────────────

    def publish(self, topic: str, data: Any = None) -> None:
        """
        Deliver to all matching subscribers synchronously.
        Callbacks must be fast; long work should be queued internally.
        """
        with self._lock:
            exact_cbs = list(self._exact.get(topic, []))
            prefix_cbs = [cb for pfx, cb in self._prefix if topic.startswith(pfx)]

        for cb in exact_cbs + prefix_cbs:
            try:
                cb(topic, data)
            except Exception as e:
                log.warning(f"[TelemetryBus] subscriber error on '{topic}': {e}")
