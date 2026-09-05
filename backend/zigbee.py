import sys
import select

_KEY_MAP = {
    "L": "Left",
    "R": "Right",
    "U": "Up",
    "D": "Down",
    "O": "OK",
    "C": "Cancel",
    "M": "Menu",
}


def read_zigbee_buttons():
    """Non-blocking keyboard stand-in for Zigbee button presses.

    Returns a mapped button name when a line is available on stdin, or None
    when there is nothing to read (no input ready, or stdin is closed/EOF).
    Never blocks, so the caller's loop can poll safely.
    """
    try:
        ready, _, _ = select.select([sys.stdin], [], [], 0.1)
    except (ValueError, OSError):
        # stdin not selectable (e.g. detached / closed)
        return None
    if not ready:
        return None
    line = sys.stdin.readline()
    if not line:  # EOF — stdin closed
        return None
    return _KEY_MAP.get(line.strip().upper(), None)
