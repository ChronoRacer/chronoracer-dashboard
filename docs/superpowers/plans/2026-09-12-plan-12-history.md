# Historia sesji jako dziennik wyścigu — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development.

**Goal:** *Analytics → Lap history* przestaje być tabelą z dwoma wykresami i staje się **dziennikiem wyścigu** złożonym z czterech modułów: baner sesji, tempo, paliwo, stinty, a pod nimi log okrążeń grupowany po stintach.

**Design (wiążący):** `docs/design/history-mockup.html`, zatwierdzony 2026-09-12. Artefakt: https://claude.ai/code/artifact/3294c9f2-df60-48d8-b0e3-ee32b5a58dac

**Architecture:** `HistoryTool.tsx` (454 linie) rozpada się na kontener + `RaceBanner.tsx`, `PaceChart.tsx` (canvas), `FuelPanel.tsx` (canvas), `StintCards.tsx`, `LapLog.tsx`. Matematyka paliwa **zostaje w `stints.ts`** — `computeStints`/`deriveFuelLevels` są dobre i przetestowane; dochodzi tylko `fuelSummary(stints, tankLiters)` (suma spalonego ze znanych stintów, l/okrążenie, zasięg baku, najoszczędniejszy stint, lista stintów bez danych). `DriverPaceChart` (MUI BarChart) **usuwany** — dubluje okno Drivers; sprawdzić inne użycia przed usunięciem.

## Spec
- R1. **Cztery moduły, każdy z własnym nagłówkiem** (pionowy pasek akcentu + tytuł), plus plakietka „Historia sesji" na niebieskim tle w banerze. Baner: tożsamość sesji z akcentem po lewej, siedem liczb po prawej (czas wyścigu, okrążenia, dystans, najszybsze na fioletowo, mediana, paliwo, zjazdy).
- R2. **Tempo:** canvas 300 px. Oś Y w czasach okrążeń z podziałką, oś X numerami okrążeń co 10, linia na **stint** w kolorze kierowcy, kropka na okrążenie, linie odniesienia mediany zespołu i najszybszego okrążenia, zjazdy jako bursztynowe pasy podpisane wsiadającym. Przełącznik „pokaż okrążenia nieliczone" dorzuca wyjazdy z boksu jako puste kółka. Legenda niesie mediany kierowców. Kursor: odczyt okrążenia i kliknięcie przewija log.
- R3. **Paliwo** (nowy moduł): canvas 216 px, poziom w baku przez cały wyścig. Bak jako sufit z podpisem, **rezerwa 5 l** jako czerwony pas z linią, dolewki jako pionowe skoki z liczbą litrów i „do pełna", ręczne odczyty jako kropki. **Linia ciągła z wypełnieniem = zużycie znane; przerywana szara = nieznane.** Po prawej pięć liczb z `fuelSummary`. Pod spodem, gdy któryś stint nie ma zużycia — zdanie mówiące dokładnie, co uzupełnić (litry + „do pełna" przy zjeździe albo odczyt poziomu).
- R4. **Granice stintów paliwowych to tankowania, nie zmiany kierowcy** — moduł paliwa liczy po `computeStints`, karty stintów grupują po kierowcy. Gdy nie pokrywają się, karta pokazuje dane stintu paliwowego, w którym się zawiera, i mówi to wprost.
- R5. **Karty stintów:** kierowca, numer stintu, zakres okrążeń, mediana (duża), najszybsze, liczba okrążeń, czas za kierownicą, spalone z plakietką metody (`dokładne · do pełna` / `z odczytów` / `brak danych`), l/okrążenie, paliwo w baku na koniec (bursztyn gdy < 6 l), czym stint się skończył, pasek spadku tempa (pierwsze 5 okrążeń wobec ostatnich 5).
- R6. **Log okrążeń:** grupowany po stintach, nagłówek stintu **przyklejony** przy przewijaniu (`position: sticky`), kolumny: okrążenie, **kierowca** (kolor + imię), czas, delta, czas wyścigu, dystans z `km` w każdym wierszu, paliwo w baku z `l`, notatka, „liczy". Jednostki też w nagłówku kolumny. Pochodzenie liczby paliwa widoczne: **odczyt ręczny** jasny z kropką, **wyliczony** przygaszony, **brak** myślnik. Notatka: linia budząca się pod kursorem, niebieska przy pisaniu. Wyjazd z boksu zgaszony, delta `—`, domyślnie nie liczy się do średnich.
- R7. **Pit stop jako wiersz wydarzenia** w bursztynowym pasie: po którym okrążeniu, kto wsiada, ile litrów, czy do pełna, ile trwał.
- R8. Zachować całą edycję: notatki (`Laps.updateNote`), przełącznik `includeInStats`, odczyt paliwa (`fuelLevelL`), deklarowanie i edycję pit stopów.
- R9. Styl A, bez wersalików, kolor tylko jako stan.

## Tasks
### Task 1: `fuelSummary` + testy
- [ ] Czysta funkcja nad `Stint[]`; testy: wszystkie stinty znane; jeden bez metody; zero stintów; `tankLiters` brak → zasięg `null`.
### Task 2: `PaceChart.tsx` + `FuelPanel.tsx`
- [ ] R2, R3 na canvasie, `ResizeObserver`, kursor, testy na mocku `getContext('2d')`.
### Task 3: `RaceBanner` + `StintCards`
- [ ] R1, R4, R5.
### Task 4: `LapLog` + przebudowa `HistoryTool`
- [ ] R6–R9, usunięcie `DriverPaceChart`, spięcie kliknięcia z wykresu.

## Verification
Sesja MOST 2026-09-03: bilans paliwa zgadza się z ręcznym liczeniem z pit stopów; stint bez „do pełna" i bez odczytów pokazuje „brak danych" z instrukcją; sticky nagłówek działa przy 130 wierszach; `MOST 2026` (arkusz, brak telemetrii) nie wywraca okna.
