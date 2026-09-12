# Zjazdy jako rejestr kosztów — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:subagent-driven-development.

**Goal:** *Analytics → Pit stops* ma mówić, **ile każdy zjazd kosztował** i jak wypadł na tle pozostałych. Czas postoju jest w danych (`PitStop.enteredAt`/`exitedAt`), ale dzisiejsza tabela pokazuje tylko godzinę wjazdu i nigdy nie liczy różnicy.

**Design (wiążący):** `docs/design/pitstops-mockup.html`, zatwierdzony 2026-09-12. Artefakt: https://claude.ai/code/artifact/2b127773-2a8e-4314-a572-094882696209

**Architecture:** `PitStopsTool` wyjeżdża z `RaceLogTool.tsx` do własnego pliku; czysta matematyka w `pitStops.ts`: `stopSeconds(stop)`, `stopCost(stop, laps)`, `pitSummary(stops, raceMs)`. Komponenty: `PitCostBanner`, `StopCompare` (paski), `PitLedger` (rejestr + pasek zgłoszenia).

## Spec
- R1. **Czas postoju** = `exitedAt − enteredAt`, w sekundach. Gdy brak któregokolwiek — `null`, **nie zero**: wiersz pokazuje `—`, pasek rysuje się w ukośne pasy o stałej szerokości, a zjazd **nie wchodzi** do średniej ani do sumy. Pod rejestrem zdanie: czego brakuje i co wpisać.
- R2. **Strata na zegarze** = nadwyżka okrążenia wjazdowego nad medianą stintu + nadwyżka okrążenia wyjazdowego nad medianą stintu (każda obcięta do zera). Czasu postoju **nie dodaje się osobno** — pętla pomiarowa mierzy okrążenia z postojem w środku, więc postój już jest w jednym z tych dwóch okrążeń i dodanie go liczyłoby go podwójnie (poprawka po review 2026-09-12; pierwotny zapis był błędny). Gdy brak liczonych okrążeń do mediany, koszt jest nieznany (`null`), nie równy postojowi.
- R3. **Baner kosztu:** w boksach razem (mm:ss), średni zjazd, najkrótszy (zielony), udział w czasie wyścigu w %, zatankowane litry, liczba zjazdów bez czasu (bursztyn gdy > 0).
- R4. **Porównanie zjazdów:** paski na wspólnej skali, najkrótszy zielony, brak danych w pasy; na pasku plakietki „kto wsiada" i „ile litrów"; po prawej czas. Skala podpisana pod paskami.
- R5. **Rejestr:** okrążenie, godzina wjazdu, czas postoju (duży, zielony gdy najkrótszy), **„co się stało"** jako plakietki zamiast dwóch kolumn z myślnikami (kierowca wsiadający, litry + „do pełna", a gdy dolewka nie była do pełna — plakietka `bilans paliwa otwarty`, bo wtedy dziennik nie policzy spalania stintu), powód, strata na zegarze, edycja i usunięcie.
- R6. **Pasek zgłoszenia** rozwijany przyciskiem, jeden rząd w kolejności radiowej: okrążenie, godzina, czas, zmiana kierowcy + kto, tankowanie + litry + do pełna, powód. Zachować `Pitstops.create/update/remove`.
- R7. Styl A, bez wersalików; zielony = najkrótszy zjazd, bursztyn = brak danych, fiolet = kierowca, świeży zielony = paliwo.

## Tasks
### Task 1: `pitStops.ts` + testy
- [ ] `stopSeconds` (brak wyjazdu → null, ujemny → null), `stopCost` (bez okrążeń → sam postój), `pitSummary` (pomija zjazdy bez czasu, procent czasu wyścigu).
### Task 2: `StopCompare` + `PitCostBanner`
- [ ] R3, R4; test: zjazd bez czasu nie zmienia skali i rysuje się w pasy.
### Task 3: `PitLedger` + przeniesienie `PitStopsTool`
- [ ] R5, R6; testy: plakietka `bilans paliwa otwarty` tylko gdy `refuel && !fullTank`; zgłoszenie woła `Pitstops.create` z poprawnym ciałem.

## Verification
Sesja MOST 2026-09-03 (3 zjazdy): czasy postojów zgadzają się z `enteredAt`/`exitedAt` w bazie; usunięcie `exitedAt` jednego zjazdu wyjmuje go ze średniej i pokazuje instrukcję; suma „w boksach razem" + procent zgadzają się z czasem sesji.
