"""
Inbox — persisted pit-wall/driver message log with ack/done state.

Entries record messages sent TO the driver (incoming: pit/info chatter, race
flag broadcasts) and messages the driver sends back (outgoing free text).
Kept in memory and mirrored to `path` (default inbox.json, relative to CWD
like the app's other state files) after every mutation via an atomic
tmp-file + os.replace write, so a crash never leaves a half-written file.

Display order (see `items()`): outgoing replies and incoming pit/info
messages are the "conversation" and sort newest-first among themselves.
Race-flag broadcasts (kind="flag") are already shown prominently via the
overlay banner / takeoverState elsewhere, so here they're just an audit
trail — always listed after the conversation, newest-flag-first.
"""
import json
import os
import time
import uuid


class Inbox:
    def __init__(self, path="inbox.json", max_items=50):
        self._path = path
        self._max_items = max_items
        self._items: list[dict] = self._load()

    # ---------- persistence ----------
    def _load(self) -> list[dict]:
        try:
            with open(self._path) as f:
                data = json.load(f)
        except (FileNotFoundError, ValueError, OSError):
            return []
        return data if isinstance(data, list) else []

    def _save(self) -> None:
        # Atomic write: dump to a temp file then os.replace, so a concurrent
        # reader can never observe a half-written, unparseable inbox.json.
        try:
            tmp = self._path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(self._items, f, indent=2)
            os.replace(tmp, self._path)
        except OSError as e:
            print("[inbox] save error:", e)

    def _append(self, entry: dict) -> None:
        self._items.append(entry)
        if len(self._items) > self._max_items:
            self._items = self._items[-self._max_items:]
        self._save()

    # ---------- mutation ----------
    def add_incoming(self, id, kind, text, ts=None) -> dict:
        for e in self._items:
            if e["id"] == id:
                return e
        entry = {
            "id": id,
            "ts": ts if ts is not None else time.time(),
            "kind": kind,
            "text": text,
            "acked": False,
            "ackedTs": None,
            "done": False,
            "outgoing": False,
        }
        self._append(entry)
        return entry

    def add_outgoing(self, text, ts=None) -> dict:
        entry = {
            "id": uuid.uuid4().hex,
            "ts": ts if ts is not None else time.time(),
            "kind": "message",
            "text": text,
            "acked": False,
            "ackedTs": None,
            "done": False,
            "outgoing": True,
        }
        self._append(entry)
        return entry

    def ack(self, id, ts=None) -> bool:
        for e in self._items:
            if e["id"] == id:
                e["acked"] = True
                e["ackedTs"] = ts if ts is not None else time.time()
                self._save()
                return True
        return False

    def mark_done(self, id) -> bool:
        for e in self._items:
            if e["id"] == id:
                e["done"] = True
                self._save()
                return True
        return False

    def clear(self) -> None:
        self._items = []
        self._save()

    # ---------- queries ----------
    def items(self) -> list[dict]:
        """Newest first — see module docstring for how flag entries are
        ranked relative to the conversation."""
        def sort_key(e):
            rank = 1 if e["kind"] == "flag" else 0
            return (rank, -e["ts"])
        return sorted(self._items, key=sort_key)

    def pending(self) -> dict | None:
        """Newest incoming message with kind in (info, pit) and done=False
        (acked or not — ack alone doesn't retire it)."""
        for e in self.items():
            if not e["outgoing"] and e["kind"] in ("info", "pit") and not e["done"]:
                return e
        return None
