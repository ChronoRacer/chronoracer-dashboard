"""
profile.py — the car: which data sources to run (cars/<car>.json "sources")
and this engine's limits ("limits"), plus the driver's/pit wall's threshold
changes kept in car_limits.json (device state, not in git).
"""
import json
import os
import threading

_LIMIT_FIELDS = {"min", "max", "warning", "alarm", "warningHi", "alarmHi", "direction"}


class CarProfile:
    def __init__(self, car: str, data: dict, limits_path: str):
        self.car = car
        self.name = data.get("name", car)
        self.sources = list(data.get("sources", []))
        self._base = {k: dict(v) for k, v in data.get("limits", {}).items() if isinstance(v, dict)}
        self._limits_path = limits_path
        self._lock = threading.Lock()

    def _local_all(self) -> dict:
        try:
            with open(self._limits_path) as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            print(f"[car] car_limits file {self._limits_path} unreadable ({e}) — ignored")
            return {}

    def limits(self) -> dict:
        out = {k: dict(v) for k, v in self._base.items()}
        for key, vals in (self._local_all().get(self.car) or {}).items():
            if isinstance(vals, dict):
                out.setdefault(key, {}).update({f: v for f, v in vals.items() if f in _LIMIT_FIELDS})
        return out

    def set_limit(self, key: str, values: dict) -> None:
        with self._lock:
            data = self._local_all()
            data.setdefault(self.car, {}).setdefault(key, {}).update(
                {f: v for f, v in values.items() if f in _LIMIT_FIELDS})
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
