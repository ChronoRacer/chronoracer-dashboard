# Toyota Corolla 2.0 hybrid (2023): OBD survey, 2026-10-03

Car: VIN SB1K53BE70E052740, stationary, READY mode. Adapter: vLinker FS (serial D3AVQ9KI).
Every request was read-only (Mode 01 / 09, Toyota service 0x21, UDS 0x22 F190).

| file | tool | what |
|---|---|---|
| `probe_corolla_2026-10-03.txt` | `tools/obd_probe.py` | protocol, Mode-01 PIDs per ECU, VIN, 10 s ATMA sniff |
| `uds_scan_corolla_2026-10-03.txt` | `tools/uds_scan.py` | modules answering on 0x700-0x7F7 |
| `scan21_corolla_2026-10-03.txt` | ad-hoc 0x21 sweep | local IDs on 7B0, 7A1, 7B3, 7D0, 7C4, 780 |
| `kwp21_rec*_corolla_2026-10-03.csv` | `tools/kwp21_record.py` | recordings while the driver moved the wheel and the pedals |

## Findings

- ISO 15765-4 CAN 11-bit / 500 kbps. The gateway blocks broadcast traffic: ATMA sees only ID 0x45A (~32 Hz).
  The MX-5 monitor mode doesn't work on this car.
- Mode 01: engine 7E0→7E8 (~40 PIDs), hybrid 7E2→7EA (incl. 5B HV battery, 49/4A pedal, A6 odometer), 7EE.
- ABS 7B0 and EPS 7A1 reject UDS 0x22 (NRC 0x11) but answer Toyota service 0x21:

| signal | request | decode | evidence |
|---|---|---|---|
| steering angle | 7B0 `2106` | bytes 2-3 u16, `(v − 0x8000) × 0.1°`, left = + | rec3: centre +4.5°, locks ≈ +495 / −465°, end state −364.5° confirmed by driver |
| brake pressure | 7B0 `2104` | bytes 2 and 3, raw (0 at rest, ~10-70 pressed) | rec2: pulses match brake pumping 42-57 s |
| brake switch | 7B0 `211F` | byte 0 bit 7 | rec2: 0x40 ↔ 0xC0 with the pedal |
| steering torque | 7A1 `210F` | s16 raw, 0 at rest | rec2: ±300 while steering |
| accel pedal | 7DF `0149` (functional; replies from 7EA) | standard Mode 01, 15.7 % at rest | |

## Test drive, 16:52-17:07 (`../drive/drive_2026-10-03_1652.csv`, `tools/drive_record.py`)

15 min of town driving, 0-57 km/h, 3916 cycles at 4.4 Hz, 31 328 replies.

- **Mode 01 must go to 7DF (functional).** Physical requests to 7E0/7E2 get NO DATA on this car.
  Each request takes ~16 ms once the reply-frame count is appended (2104: 125 ms → 22 ms with "2").
- **Wheel speeds, 7B0 `2103`**: bytes FR, FL, RR, RL. They differ in 17 % of samples, and
  byte0−byte1 / byte2−byte3 correlate +0.8 with steering (outer wheels faster). Scale: ~0.79 × OBD
  speed (5 km/h → 5, 55 km/h → 44). Provisionally ×1.27; calibrate against GPS.
- **G sensors, 7B0 `2105`**: byte 0 longitudinal (corr +0.86 with d(speed)/dt, 0.105 m/s² per bit,
  zero at 128.0), byte 1 lateral (corr +0.96 with a steering × speed² proxy, zero at 128.1). The same
  signals are repeated in `2147`.
- **Brake pressure**: byte 3 is the main channel (0-21 in this drive, mean 13 with the switch on and
  0.03 with it off); byte 2 stayed 0-1. No hard stop, so the top of the range is still unknown.
- **Accel pedal 0149**: 15.7 % at rest, max 36.1 % (no full throttle). 014A reads 2× pedal D.
- **RPM**: 0 in EV mode, ~1 800-2 400 with the engine running. HV battery 44-54 %.
- **Steering torque 7A1 `210F`** corr +0.72 with the lateral proxy, consistent with driver torque.
- `ToyotaPollService` measured on the car afterwards: 5.4 Hz for the 7 fast channels.

Still open: brake pressure units and top of range (hard stop), pedal at full throttle, wheel-speed and
lateral-G scale against GPS (RaceBox), 7B3 (yaw rate?) and 019A.

## Fuel level — confirmed 2026-10-06 (`../corolla_2026-10-06_fuel_watch.csv`, `tools/did_watch.py`)

No Mode-01 fuel PIDs (2F/5E not supported). The combination meter **7C0** answers UDS 0x22:

| signal | request | decode | evidence |
|---|---|---|---|
| fuel in tank | 7C0 `221022` | u16 / 100 = litres | 9.02 L with the tank low (meter range 71 km) → 45.12 L after refuelling ~36 L to full (range 742 km) |

- While driving the value sloshes ±5 L (40.8-45.1 L in the first minutes); smooth it before showing.
- 45.12 L (0x11A0) recurs as a ceiling — likely the sender's full scale.
- `221041` is not fuel: it tracks road speed (0 → 43 while pulling away).
- Meter range (km) is not exposed in any DID scanned.
