"""
stintstats — pure arithmetic for Stint's "tempo" column (average lap,
best lap, lap-time spread), spec R37/task-10-brief.md Interfaces.

Not wired into `main.py`/`main.Dashboard` (nor the archived console's fake backend)
(task-10-brief.md carried item 8 puts both off limits for this task, and
neither declares a slot QML could call this through) — `StintView.qml`
reimplements the same three reductions directly in QML JS against
`dashboard.gpsLapTimes`, since that property is already in `DASHBOARD_API`
and needs no new backend surface. This module exists so the arithmetic
itself has a pure, unit-tested reference implementation (see
tests/test_stintstats.py) independent of the QML runtime, and is available
to wire in later once a slot/prop exists to expose it.
"""
import statistics


def lap_stats(times):
    """{"avg", "best", "spread"} over a list of lap times in seconds.

    `None` entries (an in-progress lap not yet closed out, as
    `dashboard.gpsLapTimes` may carry) are dropped before any reduction.
    All three keys are `None` when no numeric lap time remains. `spread` is
    the population standard deviation (this is the *entire* set of laps
    completed so far this stint, not a sample drawn from a larger
    population) — 0.0 for a single lap.
    """
    laps = [t for t in times if t is not None]
    if not laps:
        return {"avg": None, "best": None, "spread": None}
    return {
        "avg": statistics.fmean(laps),
        "best": min(laps),
        "spread": statistics.pstdev(laps) if len(laps) >= 1 else None,
    }
