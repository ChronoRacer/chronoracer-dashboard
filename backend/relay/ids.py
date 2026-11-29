"""
The two ids Relay's start request needs, made in the car so the driver types
nothing. Relay takes 1 to 12 characters: lowercase letters, digits, '-' and
'_', starting with a letter or a digit (chronoracer/relay/app/service.py), and
a race id may be used once only.
"""
import re
import time
import unicodedata

MAX_LEN = 12
FALLBACK_DRIVER = "driver"
# NFKD leaves these alone: they are letters of their own, not a letter plus a mark.
_NO_DECOMPOSITION = str.maketrans({"ł": "l", "Ł": "l", "ø": "o", "Ø": "o", "ß": "ss"})


def race_id_at(now: float) -> str:
    """"r1124-1405" for a start on 24 November at 14:05 local time: new every
    minute, and it says when the race began wherever the id shows up."""
    return time.strftime("r%m%d-%H%M", time.localtime(now))


def driver_id_from(name: str) -> str:
    """The driver profile's name in Relay's alphabet: "Miłosz" → "milosz",
    "Jan Kowalski" → "jan-kowalski". "driver" when nothing of the name is left."""
    text = unicodedata.normalize("NFKD", name.translate(_NO_DECOMPOSITION))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^a-z0-9_]+", "-", text)
    text = text.strip("-_")[:MAX_LEN].rstrip("-_")
    return text or FALLBACK_DRIVER
