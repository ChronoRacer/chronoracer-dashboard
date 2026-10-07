#!/usr/bin/env python3
"""
export_channels.py — the Corolla's measurements as JSON (docs/corolla_channels.json),
the template for data sent on to an analysis server: per sensor a name (max 12
ASCII chars), unit, range and what it is. Built from the code (poll tables,
channel descriptions) plus the notes in META, so the file can't drift from what
the app reads — tests/test_export_channels.py checks it. META also keeps how
each value is decoded and how sure we are (for the docs, not in the JSON).

    ./venv/bin/python tools/export_channels.py            # rewrite the JSON
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.channels.definitions import BY_KEY  # noqa: E402
from backend.data_sources.toyota_poll_service import FAST, SLOW  # noqa: E402

OUT = ROOT / "docs" / "corolla_channels.json"

MODULES = {"7B0": "ABS / stabilizacja (VSC)", "7A1": "wspomaganie kierownicy (EPS)",
           "7C0": "zestaw wskaźników", "7DF": "OBD — zapytanie do wszystkich",
           "7E8": "sterownik silnika (ECM)", "7EA": "sterownik hybrydy (HPCM)",
           "7EE": "sterownik napędu elektrycznego (DMCM)"}
SERVICES = {"21": "usługa Toyoty 21 (blok danych)", "22": "UDS 22 (odczyt danej)",
            "01": "OBD Mode 01 (standard)"}

# confidence: "pewne" — sprawdzone na aucie albo standard OBD;
# "skala tymczasowa" — znaczenie pewne, przelicznik do potwierdzenia;
# "surowe" — działa, ale liczba bez jednostki fizycznej.
META = {
    "steering_angle": ("Kąt skrętu kierownicy; lewo = plus.", "bajty 2–3 (u16): (wartość − 32768) × 0,1 °", "pewne",
                       "skręt kierownicą 2026-10-03: środek ≈ +4,5°, krańce ≈ +495 / −465°"),
    "brake_pressure_raw": ("Ciśnienie hamulca, czujnik główny.", "bajt 3, bez przeliczenia", "surowe",
                           "0 puszczony, 10–70 wciśnięty; jednostka i górny zakres nieznane (brak mocnego hamowania)"),
    "brake_pressure_raw_b": ("Ciśnienie hamulca, drugi kanał.", "bajt 2, bez przeliczenia", "surowe",
                             "0–62 w jeździe 2026-10-07; rola drugiego kanału nieustalona"),
    "wheel_speed_fr": ("Prędkość koła przedniego prawego.", "bajt 0 × 1,27 km/h", "skala tymczasowa",
                       "porównanie z GPS 2026-10-07: lepiej (bajt + 0,5) × 1,29 — jeszcze nie wprowadzone"),
    "wheel_speed_fl": ("Prędkość koła przedniego lewego.", "bajt 1 × 1,27 km/h", "skala tymczasowa",
                       "jak wheel_speed_fr"),
    "wheel_speed_rr": ("Prędkość koła tylnego prawego.", "bajt 2 × 1,27 km/h", "skala tymczasowa",
                       "jak wheel_speed_fr"),
    "wheel_speed_rl": ("Prędkość koła tylnego lewego.", "bajt 3 × 1,27 km/h", "skala tymczasowa",
                       "jak wheel_speed_fr"),
    "accel_long": ("Przeciążenie wzdłużne: plus przyspieszanie, minus hamowanie.", "bajt 0: (wartość − 128) × 0,1 m/s²",
                   "skala tymczasowa", "porównanie z GPS 2026-10-07: krok ≈ 0,125 m/s² — jeszcze nie wprowadzone"),
    "accel_lat": ("Przeciążenie poprzeczne w zakręcie; lewo = plus.", "bajt 1: (wartość − 128) × 0,1 m/s²",
                  "skala tymczasowa", "porównanie z GPS 2026-10-07: krok ≈ 0,124 m/s² — jeszcze nie wprowadzone"),
    "accel_pedal": ("Wciśnięcie pedału gazu.", "bajt 0 przeskalowany z 40 (puszczony) … 171 (w podłogę) na 0–100 %",
                    "skala tymczasowa", "pełny gaz widziany raz (surowe 171 = 67 % normy OBD)"),
    "speed": ("Prędkość auta ze sterownika (OBD).", "bajt 0 = km/h", "pewne",
              "≈ 2,5 % niższa niż GPS i obcinana do pełnych km/h"),
    "rpm": ("Obroty silnika spalinowego; 0 przy jeździe na prądzie.", "bajty 0–1 (u16) / 4", "pewne", ""),
    "steering_torque_raw": ("Siła kierowcy na kierownicy (moment).", "bajty 0–1, liczba ze znakiem", "surowe",
                            "0 w spoczynku, ±300 przy skręcaniu; jednostka nieznana"),
    "hv_battery_soc": ("Naładowanie baterii hybrydowej.", "bajt 0 × 100 / 255 %", "pewne", ""),
    "coolant_temp": ("Temperatura płynu chłodzącego.", "bajt 0 − 40 °C", "pewne", ""),
    "oil_temp": ("Temperatura oleju silnika.", "bajt 0 − 40 °C", "pewne", ""),
    "intake_temp": ("Temperatura powietrza w dolocie.", "bajt 0 − 40 °C", "pewne", ""),
    "throttle": ("Otwarcie przepustnicy (ustawia sterownik, nie kierowca).", "bajt 0 × 100 / 255 %", "pewne", ""),
    "engine_load": ("Obciążenie silnika spalinowego.", "bajt 0 × 100 / 255 %", "pewne", "0 gdy silnik stoi"),
    "air_flow": ("Przepływ powietrza do silnika (MAF).", "bajty 0–1 (u16) / 100 g/s", "pewne", ""),
    "ignition_timing": ("Wyprzedzenie zapłonu.", "bajt 0 / 2 − 64 °", "pewne", "diagnostyka"),
    "fuel_trim_short": ("Korekta paliwa krótkoterminowa.", "(bajt 0 − 128) × 100 / 128 %", "pewne", "diagnostyka"),
    "fuel_trim_long": ("Korekta paliwa długoterminowa.", "(bajt 0 − 128) × 100 / 128 %", "pewne", "diagnostyka"),
    "lambda_target": ("Skład mieszanki, który sterownik chce uzyskać.", "bajty 0–1 (u16) / 32768", "pewne",
                      "diagnostyka"),
    "lambda": ("Skład mieszanki zmierzony sondą (1,0 = idealny).", "bajty 0–1 (u16) / 32768", "pewne", "diagnostyka"),
    "o2_current": ("Prąd sondy lambda.", "bajty 2–3 (u16) / 256 − 128 mA", "pewne", "diagnostyka"),
    "baro_pressure": ("Ciśnienie powietrza na zewnątrz.", "bajt 0 = kPa", "pewne", ""),
    "battery_voltage": ("Napięcie instalacji 12 V.", "bajty 0–1 (u16) / 1000 V", "pewne", ""),
    "ambient_temp": ("Temperatura na zewnątrz.", "bajt 0 − 40 °C", "pewne",
                     "brana ze sterownika hybrydy — sterownik silnika podaje ~34 °C zamiast 15"),
    "fuel_litres": ("Paliwo w baku.", "bajty 0–1 (u16) / 100 L, średnia z ostatnich 10 odczytów (~pół minuty)",
                    "pewne", "tankowanie 2026-10-06: 9,0 → 45,1 L po zatankowaniu 36 L; faluje ±5 L w jeździe"),
}


# Name on the wire: at most 12 ASCII characters, unique.
NAMES = {
    "steering_angle": "steer_angle", "brake_pressure_raw": "brake_prs", "brake_pressure_raw_b": "brake_prs_b",
    "wheel_speed_fr": "wheel_fr", "wheel_speed_fl": "wheel_fl", "wheel_speed_rr": "wheel_rr",
    "wheel_speed_rl": "wheel_rl", "accel_long": "accel_long", "accel_lat": "accel_lat",
    "accel_pedal": "accel_pedal", "speed": "speed", "rpm": "rpm", "steering_torque_raw": "steer_torque", "hv_battery_soc": "hv_soc", "coolant_temp": "coolant_temp",
    "oil_temp": "oil_temp", "intake_temp": "intake_temp", "throttle": "throttle",
    "engine_load": "engine_load", "air_flow": "maf", "ignition_timing": "ign_timing",
    "fuel_trim_short": "stft", "fuel_trim_long": "ltft", "lambda_target": "lambda_cmd",
    "lambda": "lambda", "o2_current": "o2_current", "baro_pressure": "baro",
    "battery_voltage": "batt_volt", "ambient_temp": "ambient_temp", "fuel_litres": "fuel_l",
    "gps_latitude": "gps_lat", "gps_longitude": "gps_lon", "gps_speed": "gps_speed",
    "gps_heading": "gps_heading", "gps_altitude": "gps_alt", "gps_sats": "gps_sats",
    "gps_hdop": "gps_pdop", "gps_fix_quality": "gps_fix",
}

# GPS (RaceBox Mini, ~25 Hz): range and description (unit from the channel description).
GPS = {
    "gps_latitude": (-90, 90, "Szerokość geograficzna (WGS84); tylko przy fixie."),
    "gps_longitude": (-180, 180, "Długość geograficzna (WGS84); tylko przy fixie."),
    "gps_speed": (0, 300, "Prędkość nad ziemią z GPS; tylko przy fixie."),
    "gps_heading": (0, 360, "Kierunek jazdy z GPS, 0 = północ, zgodnie z zegarem; tylko przy fixie."),
    "gps_altitude": (-500, 9000, "Wysokość nad poziomem morza; tylko przy fixie."),
    "gps_sats": (0, 40, "Liczba satelitów użytych do pozycji."),
    "gps_hdop": (0, 99.99, "PDOP: rozrzut satelitów na niebie, im mniej tym dokładniej (poniżej 2 dobrze)."),
    "gps_fix_quality": (0, 3, "Jakość pozycji: 0 brak, 2 = 2D, 3 = 3D (pełna)."),
}


def build() -> dict:
    """Measurement definitions for the server: name, unit, range, what it is."""
    rows = []
    for _, _, _, dec in FAST + SLOW:
        keys = list(dec([0] * 32).keys())
        if hasattr(dec, "reset"):
            dec.reset()
        for k in keys:
            d = BY_KEY[k]
            rows.append({"name": NAMES[k], "unit": d["unit"], "min": d["min"], "max": d["max"],
                         "description": META[k][0]})
    from backend.data_sources.racebox_service import RaceBoxService
    for k in sorted(RaceBoxService.channels(None), key=list(GPS).index):
        lo, hi, desc = GPS[k]
        rows.append({"name": NAMES[k], "unit": BY_KEY[k]["unit"], "min": lo, "max": hi, "description": desc})
    return {"car": "Toyota Corolla 2.0 Hybrid 2023", "sensors": rows}


def main():
    OUT.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    sys.exit(main())
