"""
profile.py — the car: which data sources to run (cars/<car>.json "sources")
and this engine's limits ("limits"), plus the driver's/pit wall's threshold
changes kept in car_limits.json (device state in state/, not in git).
"""
import json
import os
import threading
import logging

log = logging.getLogger(__name__)

_LIMIT_FIELDS = {"min", "max", "warning", "alarm", "warningHi", "alarmHi", "direction"}


def _clean(vals) -> dict:
    """Keep only well-formed limit fields: numbers (or null = no limit) and
    direction high/low. A hand-edited "105" or a stray list is dropped."""
    if not isinstance(vals, dict):
        return {}
    out = {}
    for f, v in vals.items():
        if f == "direction":
            if v in ("high", "low"):
                out[f] = v
        elif f in _LIMIT_FIELDS and (v is None or (isinstance(v, (int, float)) and not isinstance(v, bool))):
            out[f] = v
    return out


class CarProfile:
    def __init__(self, car: str, data: dict, limits_path: str):
        self.car = car
        self.name = data.get("name", car)
        self.sources = list(data.get("sources", []))
        self._base = {k: _clean(v) for k, v in data.get("limits", {}).items() if isinstance(v, dict)}
        self._limits_path = limits_path
        self._lock = threading.Lock()

    def _read(self, strict: bool = False) -> dict:
        """car_limits.json as a dict. Unreadable: {} (strict: raise, so a save
        never overwrites — and loses — what could not be read)."""
        try:
            with open(self._limits_path) as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("not an object")
            return data
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            if strict:
                raise OSError(f"car_limits file {self._limits_path} unreadable ({e}) — not saved") from e
            log.warning(f"[car] car_limits file {self._limits_path} unreadable ({e}) — ignored")
            return {}

    def _local(self) -> dict:
        section = self._read().get(self.car)
        return {k: _clean(v) for k, v in section.items()} if isinstance(section, dict) else {}

    def limits(self) -> dict:
        out = {k: dict(v) for k, v in self._base.items()}
        for key, vals in self._local().items():
            out.setdefault(key, {}).update(vals)
        return out

    def set_limit(self, key: str, values: dict) -> None:
        """Merge `values` (only the fields given) into this car's entry for `key`."""
        with self._lock:
            data = self._read(strict=True)
            if not isinstance(data.get(self.car), dict):
                data[self.car] = {}
            entry = data[self.car].get(key)
            data[self.car][key] = {**(_clean(entry) if isinstance(entry, dict) else {}), **_clean(values)}
            tmp = self._limits_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
            os.replace(tmp, self._limits_path)


def load_profile(car: str, root: str = ".", limits_path: str = "car_limits.json") -> CarProfile:
    path = os.path.join(root, "cars", f"{car}.json")
    if not os.path.exists(path):
        raise SystemExit(f"[car] no profile cars/{car}.json")
    with open(path) as f:
        return CarProfile(car, json.load(f), limits_path)
