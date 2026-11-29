from backend.timing.base import LapResult, TimingSinks


class _Sink:
    def __init__(self):
        self.calls = []

    def reset(self, track):
        self.calls.append(("reset", track))

    def lap_started(self, lap, t):
        self.calls.append(("lap_started", lap, t))

    def sector_completed(self, lap, sector, sector_time, t):
        self.calls.append(("sector", lap, sector, sector_time))

    def lap_completed(self, result):
        self.calls.append(("lap", result.lap_number))

    def progress(self, lap, distance_m, fraction, delta_s):
        self.calls.append(("progress", lap, delta_s))


class _Broken(_Sink):
    def lap_completed(self, result):
        raise RuntimeError("boom")


def test_composite_calls_every_sink_and_survives_a_broken_one():
    a, broken, b = _Sink(), _Broken(), _Sink()
    sinks = TimingSinks([a, broken, b])
    sinks.reset(None)
    sinks.lap_started(1, 10.0)
    sinks.sector_completed(1, 1, 31.2, 41.2)
    sinks.lap_completed(LapResult(1, 90.0, (31.2, 58.8), True, 90.0, 10.0, 100.0))
    sinks.progress(2, 120.0, 0.1, None)
    for sink in (a, b):
        assert sink.calls == [("reset", None), ("lap_started", 1, 10.0), ("sector", 1, 1, 31.2),
                              ("lap", 1), ("progress", 2, None)]
