"""AckFlash — timed True/False flag backing `AlertsViewModel.takeoverAckFlash`
(R31's "po OK: 1,2 s pole fresh z POTWIERDZONE"). Framework-independent (no
Qt import) so it's unit-testable on its own, without wiring a real/Fake
AlertsViewModel: `trigger(now)` starts the window, `active(now)` reports whether
`now` still falls inside `duration` seconds of the most recent trigger.
`backend/viewmodels/alerts.py` wraps one instance as `AlertsViewModel.takeoverAckFlash`, calling
`trigger()` from `acknowledge_flag` and polling `active()` from the existing
100 ms-ish sensor timer (`update_data`) to know when to emit the property's
notify signal — no new timer is introduced for this.
"""


class AckFlash:
    def __init__(self, duration: float = 1.2):
        self._duration = duration
        self._trigger_ts: float | None = None

    def trigger(self, now: float) -> None:
        """Start (or restart) the window at `now`."""
        self._trigger_ts = now

    def active(self, now: float) -> bool:
        """True while `now` is within `duration` seconds of the last
        `trigger()` call; False before any trigger, or once the window has
        elapsed. The end of the window is exclusive (`now - trigger_ts >=
        duration` is already inactive) so `duration` reads as "active for
        exactly this long"."""
        if self._trigger_ts is None:
            return False
        return (now - self._trigger_ts) < self._duration
