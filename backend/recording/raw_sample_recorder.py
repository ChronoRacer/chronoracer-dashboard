"""
RawSampleRecorder — every sensor value published on the bus, as it arrives,
to one CSV: sensor, timestamp (Pi clock, s), value. Nothing is skipped (the
drive store keeps an unchanged value at most once a second); meant for test
drives that check every channel really updates. Writes are buffered and
flushed about once a second by a writer thread, never on the publisher's
thread.
"""
import csv
import queue
import threading
import time


class RawSampleRecorder:
    def __init__(self, bus, path: str, clock=time.time):
        self._bus, self._path, self._clock = bus, path, clock
        self._q: queue.Queue = queue.Queue(maxsize=200_000)
        self._running = False
        self._thread = None
        self.dropped = 0

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run, name="raw-recorder", daemon=True)
        self._thread.start()
        self._bus.subscribe_prefix("sensor/", self._on_sample)
        print(f"[raw-recorder] every sensor sample → {self._path}")

    def stop(self) -> None:
        self._bus.unsubscribe_prefix("sensor/", self._on_sample)
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3)

    def _on_sample(self, topic, value) -> None:
        try:
            self._q.put_nowait((topic[len("sensor/"):], self._clock(), value))
        except queue.Full:
            self.dropped += 1

    def _run(self) -> None:
        with open(self._path, "a", newline="") as f:
            w = csv.writer(f)
            if f.tell() == 0:
                w.writerow(["sensor", "timestamp", "value"])
            last_flush = time.monotonic()
            while self._running or not self._q.empty():
                try:
                    key, ts, value = self._q.get(timeout=0.2)
                    w.writerow([key, f"{ts:.3f}", value])
                except queue.Empty:
                    pass
                if time.monotonic() - last_flush >= 1.0:
                    f.flush()
                    last_flush = time.monotonic()
