"""stopdetect.py — pure state machine that decides when the car has stopped
in the pits/paddock (auto-enter Zjazd) and when it has driven off again
(auto-exit). No Qt, no clock of its own — the caller (`main.Dashboard.
update_data`) supplies `speed_kmh`/`stint_started`/`now` every tick and acts
on the returned transition. See task-11-brief.md / spec R38.
"""


class StopDetector:
    """`update(speed_kmh, stint_started, now)` returns `"enter"` the instant
    the car has been continuously below `enter_below` km/h for `enter_after`
    seconds (only while `stint_started` is true — a car that has never
    started its stint, e.g. still on the trailer, never auto-enters),
    `"exit"` the instant it has been continuously above `exit_above` km/h for
    `exit_after` seconds after having entered, and `None` otherwise.

    Both "continuously" windows are real hysteresis: any reading that
    crosses back over the threshold resets that window's start time, so a
    single blip (a speed sensor glitch, a car creeping half a metre) doesn't
    let two separate sub-threshold windows add up to the required duration.

    `speed_kmh=None` (no fresh OBD reading this tick) is a pure no-op — it
    neither starts nor resets a window, on the theory that a transient
    missing reading shouldn't either fake a stop or erase real standstill
    time already accumulated.
    """

    def __init__(self, enter_below: float = 3.0, enter_after: float = 5.0,
                 exit_above: float = 20.0, exit_after: float = 3.0):
        self.enter_below = enter_below
        self.enter_after = enter_after
        self.exit_above = exit_above
        self.exit_after = exit_after

        self._stopped = False
        self._below_since: float | None = None   # driving state: window candidate
        self._above_since: float | None = None    # stopped state: window candidate
        self.stopped_since: float | None = None   # public: ts the car actually stopped

    def update(self, speed_kmh, stint_started: bool, now: float) -> "str | None":
        if speed_kmh is None:
            return None

        if not self._stopped:
            if stint_started and speed_kmh < self.enter_below:
                if self._below_since is None:
                    self._below_since = now
                elif now - self._below_since >= self.enter_after:
                    self.stopped_since = self._below_since
                    self._below_since = None
                    self._stopped = True
                    return "enter"
            else:
                self._below_since = None
            return None

        # stopped — watching for a sustained exit speed.
        if speed_kmh > self.exit_above:
            if self._above_since is None:
                self._above_since = now
            elif now - self._above_since >= self.exit_after:
                self._above_since = None
                self._stopped = False
                self.stopped_since = None
                return "exit"
        else:
            self._above_since = None
        return None
