# Analytics → Drivers wokół osi zmian — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Okno *Drivers* ma odpowiadać na trzy pytania zespołu długodystansowego — **kto jechał kiedy**, **kto jest szybki**, **kto trzyma tempo**. Dziś odpowiada tylko na drugie, i to dwa razy (tabela + słupki w innej bibliotece), a pierwsze nie jest pokazane w ogóle.

**Design (wiążący):** `docs/design/drivers-mockup.html`, zatwierdzony 2026-09-12. Artefakt: https://claude.ai/code/artifact/e5bd39a3-0d19-4cec-9dbc-517c4b783df6

**Architecture:** Statystyki przenoszą się do czystego `src/modes/analytics/driverStats.ts` (+ test): grupowanie okrążeń po kierowcy, kwantyle, wykrywanie stintów z ciągów okrążeń i luk po boksach. Oś zmian i rozrzut rysują `<canvas>` w `StintTimeline.tsx` i `PaceSpread.tsx`. `DriversTool.tsx` zostaje kontenerem. `DriverPaceChart` (MUI BarChart) **znika** — sprawdzić, czy nie jest używany gdzie indziej, zanim się go usunie.

## Spec
- R1. **Oś zmian.** Pas na kierowcę, X = numer okrążenia 1..N sesji. Kreska na okrążenie: wysokość i kolor od straty do najszybszego okrążenia sesji (`< 1 s` Electra, `1–3 s` bursztyn, `> 3 s` redline, najszybsze fioletem, boks `#2A3541`). Okrążenia innych kierowców jako ledwie widoczne tło `rgba(237,241,245,.03)`, żeby pas nie wisiał w próżni. Po prawej mediana kierowcy.
- R2. **Stinty z danych, nie z konfiguracji.** Stint = ciąg kolejnych okrążeń tego samego kierowcy; przerywa go zmiana kierowcy albo okrążenie z pit stopem. Liczba stintów trafia do tabeli.
- R3. **Mediana zamiast średniej.** Ranking i „strata do najszybszego" liczą się od mediany. Średnia znika z okna — jedno okrążenie w ruchu przesuwa ją o sekundę.
- R4. **Rozrzut ma kształt.** Pas kierowcy: kropka na okrążenie na osi czasu okrążenia, pas połowy środkowej (P25–P75), kreska mediany. Odchylenie standardowe znika; w tabeli zostaje rozrzut środkowy (IQR) w sekundach.
- R5. **Okrążenia bez kierowcy** dostają własny pas na osi zmian i **nie** wchodzą do rankingu w tabeli.
- R6. **Tabela:** kierowca (z próbką koloru), okrążenia, najszybsze (fiolet gdy to najszybsze sesji), mediana, strata do najszybszej mediany, rozrzut środkowy, liczba stintów. Sortowanie po medianie.
- R7. **Kliknięcie kreski** wybiera to okrążenie w panelu porównania telemetrii pod spodem (`DriverTelemetryCompare` zostaje, dostaje prop `selectedLap`).
- R8. **Puste stany:** sesja bez okrążeń — jedno zdanie, co zrobić; sesja z okrążeniami bez przypisanych kierowców — oś zmian pokazuje jeden pas „bez kierowcy" i zdanie, że przypisania robi się w *Manage → Squad*.
- R9. Styl A (Barlow, paleta jak w `sessions.css`), bez wersalików, kolor tylko jako stan.

## Global Constraints
Commity na `production`, trailer jak w planie 10. `npm test` + `npm run build` zielone. Zero `any`. Nie ruszać `ReplayTool`, `AlignTool`, `CompareTool` (ten ostatni przebudowuje plan 10 — uwaga na kolizje w `seriesUtils.ts`).

## Tasks
### Task 1: `driverStats.ts` + testy
Czyste funkcje: `byDriver(laps)`, `quantiles(times)`, `stintsOf(laps, driverId)`, `rankByMedian(...)`. Testy: mediana odporna na jeden wyskok; stint przerwany pit stopem; okrążenia nieprzypisane poza rankingiem; sesja z jednym okrążeniem.
- [ ] Step 1 (TDD) → Step 2 commit `"analytics: driver stats — medians, quantiles, stints from laps"`.

### Task 2: `StintTimeline.tsx` + `PaceSpread.tsx`
Płótna wg R1 i R4, `ResizeObserver`, hover z odczytem (okrążenie, czas, strata), klik → `onPickLap`. Testy jsdom na mocku `getContext('2d')` + odczycie hovera.
- [ ] Step 1 (TDD) → Step 2 commit `"analytics: stint timeline and pace spread canvases"`.

### Task 3: przebudowa `DriversTool.tsx`
R5–R9, usunięcie `DriverPaceChart`, spięcie kliknięcia z `DriverTelemetryCompare`.
- [ ] Step 1 (TDD) → Step 2 commit `"analytics: rebuild Drivers around the stint timeline"`.

## Verification
Na sesji MOST 2026-09-03 (130 okrążeń): oś zmian pokazuje ciągłość stintów i boksy w miejscach pit stopów z `_count.pitStops`; mediany zgadzają się z ręcznym liczeniem na eksporcie CSV; sesja `MOST 2026` (okrążenia z arkusza, bez kierowców) pokazuje pas „bez kierowcy" i zdanie o Manage → Squad.
