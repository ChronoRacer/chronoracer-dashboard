#!/usr/bin/env python3
"""
export_channels.py — the Corolla's channel list as JSON (docs/corolla_channels.json):
what each channel is, where it comes from, how the raw bytes become a number,
its scale, limits and how sure we are. Built from the code (poll tables, channel
descriptions, car profile) plus the hand-written notes in META, so the file
can't drift from what the app reads — tests/test_export_channels.py checks it.

    ./venv/bin/python tools/export_channels.py            # rewrite the JSON
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.cars.profile import load_profile  # noqa: E402
from backend.channels.definitions import BY_KEY  # noqa: E402
from backend.data_sources.toyota_poll_service import ECU_FOR, FAST, SLOW  # noqa: E402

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
    "brake_switch": ("Włącznik hamulca (światła stop): 0 / 1.", "bajt 0, bit 7", "pewne", ""),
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


def build() -> dict:
    limits = load_profile("corolla_hev", root=str(ROOT), limits_path="/nonexistent").limits()
    rows = []
    for rate, items in (("szybki (~9 razy/s)", FAST), ("wolny (co ~2 s)", SLOW)):
        for mod, req, frames, dec in items:
            keys = list(dec([0] * 32).keys())
            if hasattr(dec, "reset"):
                dec.reset()
            mod_hex = f"{mod:03X}"
            for k in keys:
                d = BY_KEY[k]
                desc, decode, confidence, notes = META[k]
                ecu = ECU_FOR.get(req)
                lim = limits.get(k, {})
                rows.append({
                    "key": k,
                    "name": d["short"],
                    "label": d["label"],
                    "description": desc,
                    "group": d["group"],
                    "unit": d["unit"],
                    "source": {
                        "module": mod_hex,
                        "module_name": MODULES[mod_hex],
                        "answering_ecu": ecu and f"{ecu} ({MODULES[ecu]})",
                        "service": SERVICES[req[:2]],
                        "request": req,
                        "reply_frames": frames,
                    },
                    "decode": decode,
                    "refresh": rate,
                    "scale": {"min": lim.get("min", d["min"]), "max": lim.get("max", d["max"])},
                    "limits": {f: lim.get(f) for f in ("warning", "alarm")},
                    "on_gauge": d["gauge"],
                    "confidence": confidence,
                    "notes": notes,
                })
    return {
        "car": "Toyota Corolla 2.0 Hybrid 2023",
        "generated_by": "tools/export_channels.py",
        "how_to_read": {
            "decode": "jak surowe bajty z odpowiedzi auta zamieniamy na liczbę; bajty liczone od 0, po powtórzonym numerze usługi",
            "confidence": "pewne = sprawdzone na aucie albo standard OBD; skala tymczasowa = znaczenie pewne, przelicznik do potwierdzenia; surowe = liczba bez jednostki",
            "limits": "progi ostrzeżenia/alarmu dla Corolli; null = brak alarmu",
        },
        "channels": rows,
    }


def main():
    OUT.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    sys.exit(main())
