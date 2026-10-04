# Wyścig, Autodrom Most, 2026-09-03 (Mazda MX-5 NC, car-95)

Dane z aplikacji pokładowej z dnia wyścigu: lokalny log CSV, **jeden wiersz co 5 s**, wszystkie
kanały naraz (obroty, prędkość, przepustnica, pedał, temperatury, korekcje paliwa, lambda,
hamulec, kąt kierownicy, prędkości kół itd.). Czas w kolumnach `ts` (unix, s) i `iso` (czas lokalny).

| plik | zakres | wiersze | uwagi |
|---|---|---|---|
| `obd_2026-09-03_rano_do_0921.csv` | 08:33–09:21 | 435 | przed restartem loggera; 60 kolumn |
| `obd_2026-09-03_0921-1628.csv` | 09:21–16:28 | 4320 | cały wyścig (start ok. 10:00:36); 62 kolumny |
| `oryginaly/*.gz` | | | pliki źródłowe bez zmian, z innymi dniami (2.09, 5.09, 6.09, 15.07) |

Pliki robocze to wycinek dnia 2026-09-03 z oryginałów. Usunięto bajty zerowe (16 618 w sumie),
które zostały po zaniku zasilania w trakcie zapisu. W `obd_2026-09-03_0921-1628.csv` jeden wiersz
(linia 4217) ma przez to złą liczbę kolumn: przy analizie trzeba go pominąć.

Kolumny różnią się między plikami, bo logger dostał w międzyczasie dwa kanały diagnostyczne
(`obd_maf`, `obd_module_voltage`).

Powiązane:
- `../../diagnostics/2026-09-03_lean_misfire/`: diagnoza usterki z tego dnia (zubożona mieszanka,
  wypadanie zapłonów) i wycinek korekcji paliwa;
- `../../../docs/analysis/README-lap-align-most-2026-09-03.md`: wyrównanie okrążeń z oficjalnego
  pomiaru czasu (Orbits) z tymi danymi, start pierwszego okrążenia ≈ 10:00:36.
- Pełniejsza telemetria z tego wyścigu (~68 tys. próbek, 4 Hz) i 130 okrążeń są tylko na serwerze
  zespołu, nie w tym repo.
