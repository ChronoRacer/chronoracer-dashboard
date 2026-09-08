# Dopasowanie okrążeń do telemetrii — Most, 2026-09-03 (sesja `cmtl8rj3x001k77lez04hn3wf`)

Skrypty w tym katalogu liczą wszystko z API produkcyjnego (`https://racing.23.88.63.245.sslip.io/api`),
dane robocze lądują w scratchpadzie sesji (`tlm.json`, `tlm.pkl`, `laps.json`, `fit.pkl`, `top.pkl`).
Kolejność: `extract.py` → `align_fit.py` → `align_fit2.py` → `verify.py` → `phase.py` (`profile.py` = przegląd sesji).

## Co już wiadomo (stan 2026-09-08, praca wstrzymana na prośbę użytkownika)
- Telemetria: 68 680 próbek 4 Hz, 08:06:48–13:31:09 UTC (10:06–15:31 CEST); **brak GPS i brak licznika okrążeń**;
  są `obd_rpm` i `obd_vehicle_speed` (87,7 % pokrycia sekundowego, kilka luk 1–6 min).
- **Zegar auta = zegar serwera**: wiadomość z pit-wallu „BAJO JAJO" wysłana 11:29:40.364Z pojawia się
  w telemetrii z czasem 11:29:40.470Z (0,1 s opóźnienia). Czyli znaczniki czasu telemetrii są wiarygodne.
- **Kolumna „Pora dnia" z arkusza (PDF Orbits) jest przesunięta o ok. +15 min 44 s** względem czasu
  rzeczywistego — użycie jej wprost daje korelację 0,09 i przejazdy przez S/F przy 0 km/h (bez sensu).
- Dopasowanie przez korelację profilu tempa (4219 m / czas okrążenia) z wygładzoną prędkością:
  **t0 (start okrążenia 1) ≈ 2026-09-03 08:00:36 UTC = 10:00:36 CEST**, r = 0,887 (pik szeroki: ±60 s zmienia r o 0,01).
- Walidacja kryterium użytkownika: przy tym dopasowaniu prędkość na przecięciach S/F ma medianę 113 km/h,
  IQR 109–117, a **wszystkie odstające przejazdy to okrążenia wolne/pit** (L33 35 km/h, L86 35, L31 52, L130 55, L80–82, L29–30, L35, L87).
- Długie okrążenia z arkusza pokrywają się z postojami w telemetrii: L33 (581 s) zawiera 340 s postoju,
  L86 (323 s) zawiera 146 s; L31/32 i L80–82 to wolne okrążenia (62–86 km/h średnio) — zgodnie z oczekiwaniem.

## Co zostało do ustalenia
- **Faza wewnątrz okrążenia** (gdzie dokładnie w okrążeniu leży linia S/F) — z samych danych auta jest
  niedookreślona (przesunięcie o δ przesuwa wszystkie granice tak samo). Profil okrążenia względem obecnej fazy:
  szczyt prędkości ~176–178 km/h przy **+14…+18 s**, minimum ~63 km/h przy +26 s. Jeśli S/F leży na prostej
  startowej krótko przed hamowaniem, t0 powinno być przesunięte o **ok. +10…+18 s** względem dopasowania
  (czyli ≈ 10:00:46–10:00:54 CEST). Do rozstrzygnięcia z układem toru albo na oko w narzędziu Align laps
  (linie podziału okrążeń + suwak zakresu — Plan 7).
- Postoje w boksie sugerują ewentualne przesunięcie o −1…−3 min (czas od wyjazdu z boksu do S/F), ale
  wokół drugiego postoju są luki w danych (26 s, 51 s, 250 s), więc to słaby dowód — sprawdzić po wdrożeniu.

## Rekomendacja do wpisania w Align laps (po wdrożeniu)
`First lap start = 2026-09-03 10:00:36.000` (czas lokalny CEST) i doprecyzowanie strzałkami ±1 s tak,
by linie podziału wypadały na początku prostej startowej.
