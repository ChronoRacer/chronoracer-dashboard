#!/usr/bin/env python3
"""
racebox_probe.py — connect to a RaceBox Mini / Mini S / Micro over BLE and print its
25 Hz data stream. Diagnostic tool: proves the link works and shows what the device
reports (fix, position, speed, g-forces) before wiring it into the dash.

    ./venv/bin/python tools/racebox_probe.py --scan
    ./venv/bin/python tools/racebox_probe.py --address C4:31:08:6A:C9:B8 --seconds 10

Protocol (published by RaceBox): Nordic UART Service, UBX-framed packets
0xB5 0x62 | class 0xFF | id 0x01 | len 80 | payload | 2-byte Fletcher checksum.
The 80-byte payload carries GNSS time, fix, lat/lon (1e-7 deg), altitude (mm),
speed (mm/s), heading (1e-5 deg), accuracies, battery and the IMU (milli-g,
centi-deg/s). Notifications arrive at 25 Hz while connected.
"""
import argparse
import asyncio
import struct
import time

NUS_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"   # device -> host (notify)
DATA_CLASS, DATA_ID, DATA_LEN = 0xFF, 0x01, 80


def decode(p: bytes) -> dict:
    """One RaceBox Data Message payload -> plain dict in human units."""
    year, month, day, hh, mm, ss = struct.unpack_from('<HBBBBB', p, 4)
    fix, _fixflags, _dtflags, sv = p[20], p[21], p[22], p[23]
    lon, lat, _walt, malt = struct.unpack_from('<iiii', p, 24)
    hacc, _vacc = struct.unpack_from('<II', p, 40)
    speed, heading = struct.unpack_from('<ii', p, 48)
    pdop, = struct.unpack_from('<H', p, 64)
    batt = p[67]
    gx, gy, gz, rx, ry, rz = struct.unpack_from('<hhhhhh', p, 68)
    return dict(utc=f"{year:04d}-{month:02d}-{day:02d} {hh:02d}:{mm:02d}:{ss:02d}",
                fix=fix, sats=sv, lat=lat / 1e7, lon=lon / 1e7, alt_m=malt / 1000,
                speed_kmh=speed * 0.0036, heading=heading / 1e5, hacc_m=hacc / 1000,
                pdop=pdop / 100, batt_pct=batt & 0x7F, charging=bool(batt & 0x80),
                g=(gx / 1000, gy / 1000, gz / 1000), rot=(rx / 100, ry / 100, rz / 100))


class Framer:
    """Reassembles BLE notification chunks into whole UBX frames."""
    def __init__(self, on_packet): self._buf, self._on = bytearray(), on_packet

    def feed(self, data: bytes) -> None:
        self._buf.extend(data)
        while True:
            i = self._buf.find(b'\xb5\x62')
            if i < 0 or len(self._buf) - i < 8: return
            if i: del self._buf[:i]
            cls, mid = self._buf[2], self._buf[3]
            ln, = struct.unpack_from('<H', self._buf, 4)
            if len(self._buf) < 6 + ln + 2: return
            payload = bytes(self._buf[6:6 + ln]); del self._buf[:6 + ln + 2]
            if (cls, mid, ln) == (DATA_CLASS, DATA_ID, DATA_LEN): self._on(payload)


async def scan(seconds: float) -> None:
    from bleak import BleakScanner
    for d in await BleakScanner.discover(timeout=seconds):
        if d.name and 'racebox' in d.name.lower(): print(f'{d.address}  {d.name}')


async def stream(address: str, seconds: float, every: int) -> None:
    from bleak import BleakClient, BleakScanner
    got = []
    framer = Framer(lambda p: got.append((time.time(), p)))
    dev = await BleakScanner.find_device_by_address(address, timeout=15.0)
    async with BleakClient(dev or address, timeout=25.0) as c:
        print(f'connected to {address}')
        await c.start_notify(NUS_TX, lambda _h, d: framer.feed(d))
        seen = 0
        end = time.time() + seconds
        while time.time() < end:
            await asyncio.sleep(0.25)
            while seen < len(got):
                if seen % every == 0:
                    d = decode(got[seen][1])
                    print(f"  {d['utc']} fix={d['fix']} sats={d['sats']:2d} "
                          f"{d['lat']:.6f},{d['lon']:.6f} {d['speed_kmh']:6.1f} km/h "
                          f"hdg {d['heading']:5.1f} hacc {d['hacc_m']:.1f} m "
                          f"g={d['g'][0]:+.2f}/{d['g'][1]:+.2f}/{d['g'][2]:+.2f} "
                          f"batt {d['batt_pct']}%{'+' if d['charging'] else ''}")
                seen += 1
        await c.stop_notify(NUS_TX)
    if len(got) > 1:
        span = got[-1][0] - got[0][0]
        print(f'\n{len(got)} packets in {span:.1f} s -> {len(got) / span:.1f} Hz')


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--scan', action='store_true', help='list nearby RaceBox devices and exit')
    ap.add_argument('--address', default=None, help='BLE address of the RaceBox')
    ap.add_argument('--seconds', type=float, default=10.0)
    ap.add_argument('--print-every', type=int, default=25, help='print one of every N packets')
    a = ap.parse_args()
    if a.scan or not a.address: asyncio.run(scan(a.seconds if a.scan else 10.0))
    else: asyncio.run(stream(a.address, a.seconds, max(1, a.print_every)))


if __name__ == '__main__':
    main()
