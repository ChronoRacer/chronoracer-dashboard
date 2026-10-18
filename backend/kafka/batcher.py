"""
SensorBatcher — groups bus readings per sensor into SensorBatch windows.

Every reading arrives with the absolute time it was published on the bus.
Per sensor one batch is open at a time: a reading joins it while it is no
later than `window_ns` after the batch's first reading; otherwise (or if the
clock went backwards, which would make a negative delta) the open batch is
closed and a new one starts. drain() hands out closed batches plus every open
one, oldest first per sensor, sensors in first-seen order, and leaves the
batcher empty — so one flush tick sends everything collected since the last.

The 2 s cap is the producer rule from chronoracer/docs/component-kafka.md;
Core rejects a negative delta and trusts the cap.
"""
import threading
from collections import OrderedDict

MAX_WINDOW_NS = 2_000_000_000

Batch = tuple[str, int, list[tuple[int, float]]]     # sensor_id, first ts ns, [(delta ns, value)]


class SensorBatcher:
    def __init__(self, window_ns: int = MAX_WINDOW_NS):
        if not 0 < window_ns <= MAX_WINDOW_NS:
            raise ValueError(f"window_ns must be in (0, {MAX_WINDOW_NS}]")
        self._window = int(window_ns)
        self._lock = threading.Lock()
        self._closed: list[Batch] = []
        self._open: "OrderedDict[str, tuple[int, list[tuple[int, float]]]]" = OrderedDict()
        self._pending = 0

    def add(self, sensor_id: str, ts_ns: int, value: float) -> None:
        with self._lock:
            cur = self._open.get(sensor_id)
            if cur is not None:
                first, readings = cur
                delta = ts_ns - first
                if 0 <= delta <= self._window:
                    readings.append((delta, value))
                    self._pending += 1
                    return
                self._closed.append((sensor_id, first, readings))
            self._open[sensor_id] = (ts_ns, [(0, value)])
            self._pending += 1

    def pending(self) -> int:
        with self._lock:
            return self._pending

    def drain(self) -> list[Batch]:
        with self._lock:
            out = self._closed
            out.extend((sid, first, readings) for sid, (first, readings) in self._open.items())
            self._closed, self._open, self._pending = [], OrderedDict(), 0
        # Closed batches are in arrival order and may interleave sensors; a
        # stable sort on first appearance groups each sensor's batches while
        # keeping them in the order they were closed (open ones last).
        order = {}
        for sid, _, _ in out:
            order.setdefault(sid, len(order))
        out.sort(key=lambda b: order[b[0]])
        return out
