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
| accel pedal | 7E2 `0149` | standard Mode 01 | |

Still open: calibrating brake pressure to real units, measuring the real poll rate on the car
(`tools/toyota_poll_probe.py`).
