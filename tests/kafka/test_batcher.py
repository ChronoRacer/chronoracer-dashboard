"""SensorBatcher: readings per sensor become SensorBatch records for the
Chronoracer `data` topic — one timestamp, deltas in nanoseconds, never more
than the 2 s window the schema allows."""
from backend.kafka.batcher import SensorBatcher, MAX_WINDOW_NS

S = 1_000_000_000          # 1 s in ns
T0 = 1_700_000_000 * S


def test_readings_of_one_sensor_form_one_batch_with_deltas():
    b = SensorBatcher()
    b.add("rpm", T0, 1000.0)
    b.add("rpm", T0 + S // 4, 1100.0)
    b.add("rpm", T0 + S // 2, 1200.0)
    assert b.pending() == 3
    assert b.drain() == [("rpm", T0, [(0, 1000.0), (S // 4, 1100.0), (S // 2, 1200.0)])]
    assert b.drain() == [] and b.pending() == 0


def test_sensors_are_batched_separately_in_first_seen_order():
    b = SensorBatcher()
    b.add("rpm", T0, 1.0)
    b.add("speed", T0 + 1, 2.0)
    b.add("rpm", T0 + 2, 3.0)
    assert [(s, len(r)) for s, _, r in b.drain()] == [("rpm", 2), ("speed", 1)]


def test_reading_past_the_window_closes_the_batch_and_opens_a_new_one():
    b = SensorBatcher()
    b.add("rpm", T0, 1.0)
    b.add("rpm", T0 + MAX_WINDOW_NS, 2.0)          # exactly 2 s still fits
    b.add("rpm", T0 + MAX_WINDOW_NS + 1, 3.0)      # one ns past: new batch
    out = b.drain()
    assert [(ts, r) for _, ts, r in out] == [(T0, [(0, 1.0), (MAX_WINDOW_NS, 2.0)]),
                                             (T0 + MAX_WINDOW_NS + 1, [(0, 3.0)])]


def test_clock_going_backwards_starts_a_new_batch_instead_of_a_negative_delta():
    b = SensorBatcher()
    b.add("rpm", T0, 1.0)
    b.add("rpm", T0 - 5, 2.0)
    out = b.drain()
    assert [ts for _, ts, _ in out] == [T0, T0 - 5]
    assert all(d >= 0 for _, _, r in out for d, _ in r)


def test_a_smaller_window_is_honoured():
    b = SensorBatcher(window_ns=S // 2)
    for i in range(5):
        b.add("rpm", T0 + i * S // 4, float(i))   # 0, .25, .5, .75, 1.0 s
    assert [len(r) for _, _, r in b.drain()] == [3, 2]
