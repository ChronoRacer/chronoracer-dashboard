# Reszta historii sesji: alarmy, ustawienia, eksport, import — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development.

**Goal:** Cztery mniejsze okna modułu *Sessions History* w stylu A, ze wspólnym wątkiem: **każde mówi, co robi z danymi, zanim naciśniesz**.

**Design (wiążący):** `docs/design/history-rest-mockup.html`, zatwierdzony 2026-09-12. Artefakt: https://claude.ai/code/artifact/2f5112c3-0340-4977-b217-44914d2b701b

**Architecture:** Czysta logika alarmów w nowym `src/modes/analytics/alarmStats.ts`. Komponenty: `SessionAlarmsTool.tsx` przebudowane, `SessionSettings.tsx` (wyjęte z `RaceLogTool.tsx`), `ExportTool.tsx` i `ImportTool.tsx` przebudowane. `xlsx` zostaje tam, gdzie jest (tylko w `ImportTool`, lazy z `AnalyticsMode`).

## Spec

### Alarmy (R1–R5)
- R1. **Epizody grupowane po kanale.** Kanał, który wyszedł z zakresu N razy, to jeden wiersz rozwijalny, nie N wierszy. Nagłówek kanału: nazwa, liczba epizodów, liczba niepotwierdzonych, próg (z informacją czy górny czy dolny), **największe przekroczenie**, wartość szczytowa, łączny czas poza zakresem. Sortowanie: alarmy przed ostrzeżeniami, potem po czasie poza zakresem.
- R2. **Przekroczenie, nie wartość.** Główną liczbą jest `peak − bound` (dla `dir: 'below'` — `bound − peak`), bo „108,9 °C" nic nie znaczy bez progu. Wartość szczytowa zostaje jako liczba wtórna.
- R3. **Pas czasu** nad listą: pas na kanał, epizod jako prostokąt umieszczony wg `startedAt` i rozciągnięty wg czasu trwania, bursztyn dla `warn`, redline dla `alarm`, oś podpisana godzinami sesji. Epizod trwający sekundy ma minimalną szerokość, żeby nie zniknął.
- R4. **Liczby sesji:** epizody, alarmy, ostrzeżenia, niepotwierdzone (zielone gdy zero), łączny czas poza zakresem, największe przekroczenie w procentach progu.
- R5. **Potwierdzanie** bez zmian funkcjonalnych (`Alarms.ack`, `Alarms.ackAll`): pojedynczy epizod dostaje przycisk, potwierdzony pokazuje stan; filtr `wszystkie / tylko alarmy / niepotwierdzone` jako segmentowany przełącznik z licznikami.

### Ustawienia sesji (R6–R8)
- R6. **Trzy grupy pól** zamiast jednej ściany: *Tożsamość* (nazwa, data, stan), *Tor i pogoda* (tor z długością okrążenia w opcji, pogoda, przycisk pobrania z archiwum z komunikatem stanu), *Warunki startowe* (kierowca startowy, paliwo na starcie, godzina startu).
- R7. **Każde pole mówi, co zasila** — jednym zdaniem pod polem: tor → dystans w dzienniku i oś dystansu w porównaniu okrążeń; paliwo na starcie → bilans paliwa (bez tego pierwszy stint nie ma punktu zerowego); kierowca startowy → podział na stinty do pierwszej zmiany; godzina startu → czas wyścigu i dopasowanie zaimportowanych okrążeń.
- R8. Zapis i komunikat „Zapisano" jak dziś (`Sessions.updateSettings`), pobieranie pogody jak dziś (`Weather.get`, wymaga toru z `latitude`/`longitude` — gdy brak, przycisk nieaktywny z wyjaśnieniem).

### Eksport (R9–R10)
- R9. **Dwie karty zamiast dwóch przycisków.** Każda mówi: co jest w pliku (jeden wiersz na co), liczbę wierszy, nazwę pliku, szacowany rozmiar, listę kolumn jako plakietki. Liczby liczone z danych, nie zaszyte.
- R10. **Zdanie o rozdzielczości:** wykresy w module rysują serię przerzedzoną przez serwer, a eksport telemetrii bierze **każdą** próbkę — dlatego plik jest duży i pokazuje piki, których na wykresie nie ma. To wyjaśnia różnicę, która inaczej wygląda jak błąd.

### Import (R11–R13)
- R11. **Strefa upuszczania** z listą rozpoznawanych nagłówków Orbits (`Okr.`, `Czas okr. (s)`, `Kierowca`, `Godzina`).
- R12. **Mapowanie kolumn widoczne:** wiersz na kolumnę źródłową → pole docelowe → stan (`rozpoznane` / `N nie dopasowane` / `pomijane`), z powodem przy pomijanych. `Godzina dnia` jest pomijana **i mówi dlaczego**: zegar systemu pomiaru bywa przesunięty (na Moście było 15 min 44 s).
- R13. **Podgląd pięciu pierwszych wierszy** ze stanem każdego (dodane / pusty wiersz pomijany / kierowca nieznany) oraz zdanie, co się stanie po kliknięciu: ile okrążeń powstanie, że będą oznaczone jako „z arkusza", że telemetrii to nie dotyka i że zestrojenie robi się w *Dopasowaniu okrążeń*.

### Wspólne (R14)
- R14. Styl A: nagłówek modułu z pionowym paskiem akcentu, plakietka „Historia sesji" na niebieskim tle, Barlow, brak wersalików, kolor tylko jako stan (redline = alarm, bursztyn = ostrzeżenie i brak danych, zielony = potwierdzone/w porządku, Electra = akcja).

## Global Constraints
Commity na `production`, trailer jak w planach 10–13. `npm test` + `npm run build` zielone. Zero `any`. Nie ruszać `HistoryTool`, `CompareTool`, `DriversTool`, `ReplayTool` (osobne plany, część w robocie).

## Tasks
### Task 1: `alarmStats.ts` + testy
- [ ] `byChannel(events)`, `overshoot(event)` (kierunek `above`/`below`), `sessionAlarmSummary(events)`, `timelineBars(events, from, to)`. Testy: `below` liczy w drugą stronę; epizod bez `endedAt` (trwający) ma czas do końca sesji; wszystkie potwierdzone → zielone zero; pusta lista.
### Task 2: `SessionAlarmsTool` przebudowa
- [ ] R1–R5 na tych funkcjach, pas czasu, rozwijanie kanału, filtr z licznikami.
### Task 3: `SessionSettings` + `ExportTool`
- [ ] R6–R10; wyjęcie formularza z `RaceLogTool.tsx`; liczby w kartach eksportu liczone z `Laps.list`/`Telemetry.seriesCount`.
### Task 4: `ImportTool` przebudowa
- [ ] R11–R13; mapowanie i podgląd przed importem; zachować dotychczasowe parsowanie i `Laps.import`.

## Verification
Sesja MOST 2026-09-03: alarmy grupują się po kanale, a suma czasu poza zakresem zgadza się z sumą epizodów; eksport telemetrii podaje 68 680 wierszy i tyle ich zapisuje; import tego samego arkusza Orbits pokazuje 162 okrążenia i dwóch nierozpoznanych kierowców przed kliknięciem.
