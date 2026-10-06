"""stopdetect.py — pure state machine that decides when the car has stopped
in the pits/paddock (auto-enter Zjazd) and when it has driven off again
(auto-exit). No Qt, no clock of its own — the caller (`main.Dashboard.
update_data`) supplies `speed_kmh`/`stint_started`/`now` every tick and acts
on the returned transition. See task-11-brief.md / spec R38.
"""


def fresh_speed(values: dict, stamps: dict, now: float, stale_after: float):
    """`values["obd_vehicle_speed"]` if it's present *and* still fresh
    (its `stamps` entry no older than `stale_after` seconds), else `None`.

    `StateStore.get_sensor_values()` (what `Dashboard.update_data` reads
    every tick) never expires a key on its own — an OBD hiccup that stops
    updating `obd_vehicle_speed` would otherwise leave `StopDetector` seeing
    a frozen, possibly-nonzero last reading forever, so the car could sit at
    a real standstill and never auto-enter Zjazd. This applies the exact
    same per-key staleness rule `Dashboard.sensorValuesByKey`/`update_data`'s
    own `avail` computation already uses (`now - stamp <= stale_after`), just
    for this one key — `stale_after` is the caller's own
    `_sensor_stale_after("obd_vehicle_speed")`, not recomputed here, so this
    module stays a plain function of its arguments with no knowledge of
    main.py's per-key staleness table."""
    key = "obd_vehicle_speed"
    if key not in values:
        return None
    if now - stamps.get(key, 0.0) > stale_after:
        return None
    return values[key]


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
