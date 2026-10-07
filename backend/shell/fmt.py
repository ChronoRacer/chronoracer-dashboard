"""
How numbers read on the car's screen (Polish conventions, racing lap times).

  lap_time(102.31)  -> "1:42.31"     lap_time(42.3) -> "42.30"     None -> "—"
  lap_time(83.47, 1) -> "1:23.4"   (a running clock: tenths, never rounded up)
  delta(-0.42)      -> "−0.42"       delta(0.31)    -> "+0.31"
  duration(1421)    -> "23:41"       duration(3725) -> "1:02:05"
  distance(850)     -> "850 m"       distance(4083) -> "4,08 km"
  date_time(ts)     -> "07.10 14:05"
  plural(5, ("okrążenie", "okrążenia", "okrążeń")) -> "5 okrążeń"
"""
import math
import time
from typing import Optional, Sequence

NONE = "—"


def _missing(x) -> bool:
    return x is None or (isinstance(x, float) and math.isnan(x))


def lap_time(secs: Optional[float], decimals: int = 2) -> str:
    """Lap/sector time; decimals=1 for a running clock (tenths read calmly at 10 Hz)."""
    if _missing(secs) or secs < 0:
        return NONE
    scale = 10 ** decimals
    units = int(secs * scale) if decimals == 1 else round(secs * scale)   # a running clock never rounds up
    minutes, units = divmod(units, 60 * scale)
    seconds, frac = divmod(units, scale)
    tail = f".{frac:0{decimals}d}" if decimals else ""
    if minutes:
        return f"{minutes}:{seconds:02d}{tail}"
    return f"{seconds}{tail}"


def delta(secs: Optional[float]) -> str:
    if _missing(secs):
        return NONE
    cs = round(abs(secs) * 100)
    sign = "" if cs == 0 else ("−" if secs < 0 else "+")
    return f"{sign}{cs // 100}.{cs % 100:02d}"


def duration(secs: Optional[float]) -> str:
    if _missing(secs) or secs < 0:
        return NONE
    total = int(round(secs))
    hours, rest = divmod(total, 3600)
    minutes, seconds = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{seconds:02d}"
    return f"{minutes}:{seconds:02d}"


def distance(metres: Optional[float]) -> str:
    if _missing(metres) or metres < 0:
        return NONE
    if metres < 1000:
        return f"{round(metres)} m"
    return f"{metres / 1000:.2f}".replace(".", ",") + " km"


def date_time(ts: Optional[float]) -> str:
    if _missing(ts) or not ts:
        return NONE
    return time.strftime("%d.%m %H:%M", time.localtime(ts))


def plural(n: int, forms: Sequence[str]) -> str:
    """Polish plural: forms = (1, 2–4, 5+) e.g. ("okrążenie", "okrążenia", "okrążeń")."""
    one, few, many = forms
    if n == 1:
        word = one
    elif 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        word = few
    else:
        word = many
    return f"{n} {word}"
