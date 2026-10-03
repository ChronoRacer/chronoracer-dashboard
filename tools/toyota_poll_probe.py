#!/usr/bin/env python3
"""
toyota_poll_probe.py — run ToyotaPollService on its own (no dash, no MQTT) and
print what it publishes plus the real fast-cycle rate. The on-car check for the
Corolla profile.

    ./venv/bin/python tools/toyota_poll_probe.py --seconds 20
"""
import argparse, pathlib, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "backend"))
from services.toyota_poll_service import ToyotaPollService  # noqa: E402


class PrintBus:
    def __init__(self):
        self.last, self.counts = {}, {}

    def publish(self, topic, value):
        self.last[topic] = value
        self.counts[topic] = self.counts.get(topic, 0) + 1
        if topic.startswith("event/"):
            print(topic, value)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="", help="default: any vLinker on USB")
    ap.add_argument("--seconds", type=float, default=20)
    a = ap.parse_args()

    bus = PrintBus()
    svc = ToyotaPollService(bus, a.port)
    svc.start()
    t0 = time.time()
    try:
        while time.time() - t0 < a.seconds:
            time.sleep(2)
            vals = {k[7:]: v for k, v in bus.last.items() if k.startswith("sensor/")}
            print(f"{time.time() - t0:5.1f}s  "
                  + "  ".join(f"{k}={v:.1f}" for k, v in sorted(vals.items())
                              if k in ("steering_angle", "brake_pressure_raw", "brake_switch",
                                       "obd_accel_pos", "obd_vehicle_speed", "obd_rpm")))
    finally:
        svc.stop()
    dt = time.time() - t0
    print("\nupdates per second:")
    for k, n in sorted(bus.counts.items()):
        if k.startswith("sensor/"):
            print(f"  {k[7:]:22s} {n / dt:6.1f} Hz   last={bus.last[k]:.2f}")


if __name__ == "__main__":
    sys.exit(main())
