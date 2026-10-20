"""Pure parsers for lap/duration values arriving over the bus."""


def parse_lap_seconds(data):
    """Parse a lap time into float seconds from a number, a dict
    {seconds|ms|time|body}, or a 'M:SS.t' / 'SS.t' string. None if unparseable."""
    if isinstance(data, dict):
        for k in ("seconds", "time", "body"):
            if data.get(k) is not None:
                data = data[k]
                break
        else:
            if data.get("ms") is not None:
                try:
                    return max(0.0, float(data["ms"]) / 1000.0)
                except (TypeError, ValueError):
                    return None
            return None
    if isinstance(data, bool):
        return None
    if isinstance(data, (int, float)):
        return max(0.0, float(data))
    if isinstance(data, str):
        s = data.strip()
        try:
            if ":" in s:
                mm, rest = s.split(":", 1)
                return max(0.0, float(mm) * 60.0 + float(rest))
            return max(0.0, float(s))
        except (TypeError, ValueError):
            return None
    return None


def parse_signed_seconds(data):
    """Parse a SIGNED duration into float seconds: number, or '±M:SS' / '±SS'
    string (leading +/- honored). None if unparseable. Unlike parse_lap_seconds
    this keeps the sign (corrections can be negative)."""
    if isinstance(data, bool):
        return None
    if isinstance(data, (int, float)):
        return float(data)
    if isinstance(data, str):
        s = data.strip()
        neg = s.startswith("-")
        s = s.lstrip("+-").strip()
        try:
            if ":" in s:
                mm, rest = s.split(":", 1)
                v = float(mm) * 60.0 + float(rest)
            else:
                v = float(s)
            return -v if neg else v
        except (TypeError, ValueError):
            return None
    return None
