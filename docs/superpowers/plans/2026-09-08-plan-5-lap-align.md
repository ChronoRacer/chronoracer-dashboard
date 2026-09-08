# Align laps — dopasowanie importowanych okrążeń do telemetrii — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Po zaimportowaniu okrążeń z arkusza (`source: 'import'`) ich `finishedAt` to moment importu, więc *Lap compare* / *Drivers telemetry* nie znajdują telemetrii dla okrążenia (obie liczą `start = finishedAt − lapTimeMs`). Potrzebne jest narzędzie, którym zespół ustawia **moment startu pierwszego okrążenia** względem zapisanej telemetrii sesji; serwer przelicza `finishedAt` każdego importowanego okrążenia kumulatywnie (`t0 + Σ lapTime_1..i`), a UI pokazuje ślad prędkości całej sesji z granicami okrążeń, żeby przesunięcie dało się dobrać „na oko” i zapisać. Po tym istniejące narzędzia porównania okrążeń działają bez zmian.

**Architecture:** Backend: jeden nowy endpoint `POST /api/sessions/:sessionId/laps/align { firstLapStartAt }` w istniejącym module `laps` — przelicza `finishedAt` dla okrążeń `source='import'` posortowanych po `lapNumber`, po czym woła istniejące `assignDrivers(sessionId)` (przypisanie kierowców zależy od pit-stopów po czasie); odpowiedź `{ aligned, firstLapStartAt, lastLapFinishedAt }`. Brak zmian w schemacie Prisma (`t0` jest wyprowadzalne: `lap1.finishedAt − lap1.lapTimeMs`). Frontend: nowe narzędzie Analytics **„Align laps”** (`src/modes/analytics/AlignTool.tsx`): pobiera `Laps.list` + `Telemetry.series(sid, 4000)`, rysuje własny SVG (jak `ReplayTool`) z prędkością w czasie i pionowymi liniami granic okrążeń liczonych z bieżącego `t0`, daje kontrolki `t0` (pole daty/czasu z ms, przyciski nudge ±0.1/±1/±10/±60 s, „Use first sample”, „Use recording start”, „Auto from car lap counter” gdy próbki mają `lapNumber`), zoom na wybrane okrążenie, i „Save alignment” → `Laps.align`. Czysta logika (granice, auto-sugestia z przejść `lapNumber`, parsowanie czasu) w `alignUtils.ts` z testami.

**Tech Stack:** NestJS 10 + Prisma 5 + jest (backend, `~/electra-racing-backend`, gałąź `production`); React 18 + Vite + TS strict + vitest/jsdom (frontend, `~/electra-racing-frontend`, gałąź `production`); Node 20 w `~/.local/opt/node/bin`.

**Spec (ten dokument jest specyfikacją):**
- R1. `finishedAt_i = firstLapStartAt + Σ_{k=1..i} lapTimeMs_k` dla okrążeń `source='import'` w kolejności `lapNumber`; okrążenia `live` nietknięte. Ponowne wywołanie nadpisuje (idempotentne).
- R2. Walidacja: `firstLapStartAt` = ISO 8601 (string) **lub** epoch ms (number); odrzucić brak/NaN (400); sesja nieistniejąca → 404; brak okrążeń importowanych → `{ aligned: 0 }` (200).
- R3. Frontend nie liczy `finishedAt` po swojemu poza podglądem — po zapisie przeładowuje `Laps.list` i rysuje z danych serwera; przed zapisem podgląd liczy tę samą formułę lokalnie (`alignUtils.lapBoundaries`).
- R4. Auto-sugestia: jeśli w telemetrii jest `lapNumber` i występuje pierwsze przejście `lapNumber` z `n` na `n+1`, to `t0 = czas tej próbki − Σ lapTime_1..n` (czyli koniec okrążenia `n` = próbka przejścia). Jeśli brak `lapNumber` — przycisk nieaktywny z tooltipem.
- R5. Chrome po angielsku (UI pit-wallu), identyfikatory po angielsku.

## Global Constraints
- Commity prosto na `production` w obu repo; trailer dokładnie:
  ```
  Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```
- `export PATH=$HOME/.local/opt/node/bin:$PATH` przed każdym node/npm. Backend: `npm test` (jest, `Logger.overrideLogger(false)` w specach) + `npm run build`. Frontend: `npm test` (vitest; komponenty z `// @vitest-environment jsdom`) + `npm run build` (raz, ~2 min).
- Zero zmian w `prisma/schema.prisma`. Zero `any`. Nie wdrażać.
- Oba zadania mogą iść równolegle (różne repo); kontrakt endpointu jest ustalony w tym pliku i nie podlega zmianie bez aktualizacji obu stron.

## File Structure
| plik | odpowiedzialność |
|---|---|
| backend `src/laps/laps.dto.ts` | `AlignLapsDto { firstLapStartAt: string \| number }` (walidacja: `@IsDefined()`, custom check w serwisie na poprawną datę) |
| backend `src/laps/laps.controller.ts` | `@Post('align') align(sessionId, dto)` |
| backend `src/laps/laps.service.ts` | `align(sessionId, firstLapStartAt: Date)`; czysta `computeAlignedFinishes(laps, t0)` eksportowana z `src/laps/align.ts` |
| backend `src/laps/align.ts` + `align.spec.ts` | czysta funkcja: `[{lapNumber, lapTimeMs}]`, `t0: Date` → `[{lapNumber, finishedAt: Date}]`, sortowanie po lapNumber, kumulacja; testy: 3 okrążenia, kolejność wejścia mieszana, pusta lista |
| backend `src/laps/laps.service.spec.ts` | `align()` z mockiem Prisma: `lap.findMany` (source import) → `lap.update` per lap z policzonym `finishedAt`, `assignDrivers` wywołane raz; 404 dla nieznanej sesji; `parseStartAt` odrzuca NaN → `BadRequestException` |
| frontend `src/lib/api.ts` | `Laps.align(sid, firstLapStartAt: string) → { aligned; firstLapStartAt; lastLapFinishedAt }`; `TelemetrySample.lapNumber?` już istnieje |
| frontend `src/modes/analytics/alignUtils.ts` + `.test.ts` | `lapBoundaries(laps, t0Ms) → {lapNumber, startMs, endMs}[]` (import laps sorted), `currentT0(laps) → number \| null` (lap1.finishedAt − lapTime), `suggestT0FromLapCounter(samples, laps) → number \| null` (R4), `parseT0(input: string) → number \| null` (ISO / `HH:MM:SS.mmm` w dniu pierwszej próbki), `fmtT0(ms) → string` |
| frontend `src/modes/analytics/AlignTool.tsx` + `AlignTool.test.tsx` | narzędzie: panel kontrolek (t0, nudge, use-first-sample, use-recording-start, auto, zoom lap N, Save/Reset), wykres SVG prędkości (cała sesja, `speedKmh` lub pierwszy dostępny sensor) z liniami granic i etykietami numerów okrążeń, tabela pierwszych/ostatnich 3 okrążeń z wyliczonym startem/końcem |
| frontend `src/modes/analytics/AnalyticsMode.tsx` | rejestracja `{ id: 'align', label: 'Align laps', el: AlignTool }` po `compare` |

---

### Task 1 (backend): `POST /sessions/:sessionId/laps/align`

**Files:** Create `src/laps/align.ts`, `src/laps/align.spec.ts`, `src/laps/laps.service.spec.ts`; Modify `src/laps/laps.dto.ts`, `src/laps/laps.controller.ts`, `src/laps/laps.service.ts`.

**Interfaces:**
```ts
// align.ts
export interface LapForAlign { lapNumber: number; lapTimeMs: number }
export function computeAlignedFinishes(laps: LapForAlign[], firstLapStartAt: Date): { lapNumber: number; finishedAt: Date }[]
export function parseStartAt(v: unknown): Date  // ISO string or epoch ms number; throws BadRequestException on NaN/missing
// laps.service.ts
async align(sessionId: string, firstLapStartAt: Date): Promise<{ aligned: number; firstLapStartAt: string; lastLapFinishedAt: string | null }>
// sequence: session exists? (404) → laps = findMany({sessionId, source:'import'}, select lapNumber/lapTimeMs/id) → computeAlignedFinishes → $transaction(updates) → assignDrivers(sessionId) → return
// controller
@Post('align') align(@Param('sessionId') sessionId, @Body() dto: AlignLapsDto) { return this.laps.align(sessionId, parseStartAt(dto.firstLapStartAt)) }
```
- [ ] **Step 1 (TDD):** `align.spec.ts` (RED) → `align.ts` (GREEN). **Step 2 (TDD):** `laps.service.spec.ts` z mockami (`PrismaService`: `session.findUnique`, `lap.findMany`, `lap.update`, `$transaction` = wykonanie tablicy promes; `RealtimeGateway`, `CommsService` puste mocki; `assignDrivers` zaspyowane) → implementacja + DTO + endpoint. **Step 3:** JSDoc w stylu pliku; `npm test`; `npm run build`; commit `"laps: POST /sessions/:id/laps/align — recompute imported laps' finishedAt from a first-lap start time"`.

---

### Task 2 (frontend): narzędzie Analytics „Align laps"

**Files:** Create `src/modes/analytics/alignUtils.ts`, `alignUtils.test.ts`, `AlignTool.tsx`, `AlignTool.test.tsx`; Modify `src/lib/api.ts`, `src/modes/analytics/AnalyticsMode.tsx`.

**Interfaces:** jak w File Structure. Szczegóły UI:
- Układ jak `CompareTool`: lewy panel kontrolek (16 rem), prawy panel wykresu.
- Kontrolki: pole tekstowe `First lap start` (wartość `fmtT0`: `YYYY-MM-DD HH:MM:SS.mmm` lokalnie), przyciski `−60s −10s −1s −0.1s | +0.1s +1s +10s +60s`, `Use first sample`, `Use recording start` (`session.startedAt`, jeśli dostępne przez `Sessions.get` — sprawdzić API; jeśli brak, pominąć przycisk), `Auto (car lap counter)` (disabled + `title` gdy `suggestT0FromLapCounter` zwraca null), `Zoom: lap [select]` (okno = to okrążenie ±20 s) / `Whole session`, `Save alignment` (disabled gdy `t0` nie zmienione lub brak importowanych okrążeń), `Reset` (wraca do `currentT0`).
- Wykres SVG (własny, bez MUI): oś X = czas sesji (od pierwszej do ostatniej próbki lub okno zoomu), Y = wartość sensora (domyślnie `speedKmh`, select z `availableSensors`), linia 1.5 px, pionowe linie granic okrążeń (`lapBoundaries(laps, t0)`) w kolorze accent z etykietą numeru na górze, obszar okrążenia wybranego w zoomie podświetlony; linie poza oknem nie rysowane.
- Tabela pod wykresem: `Lap · starts at · ends at · lap time` dla pierwszych 3 i ostatnich 3 okrążeń.
- Po `Save`: `Laps.align(sid, new Date(t0).toISOString())` → komunikat `Aligned N laps` → `Laps.list` ponownie.
- Testy: `alignUtils.test.ts` — granice kumulatywne (3 okrążenia, wejście nieposortowane), `currentT0` null bez importowanych, `suggestT0FromLapCounter` z próbkami `lapNumber` 3,3,4 → t0 = t(przejścia) − (lap1+lap2+lap3), null bez `lapNumber`, `parseT0` ISO i `HH:MM:SS.mmm`. `AlignTool.test.tsx` (jsdom, `vi.mock('@/lib/api')`): renderuje wykres z N liniami granic; klik `+1s` przesuwa etykietę; `Save` woła `Laps.align` z ISO równym `t0`.
- [ ] **Step 1 (TDD):** `alignUtils.test.ts` → `alignUtils.ts`. **Step 2:** `api.ts` `Laps.align` (+ mock-fetch test jak `api.console.test.ts`). **Step 3 (TDD):** `AlignTool.test.tsx` → `AlignTool.tsx` + rejestracja w `AnalyticsMode.tsx`. **Step 4:** `npm test`, `npm run build`, commit `"analytics: Align laps tool — set first-lap start against telemetry (imported laps)"`.

---

## Verification
1. Oba repo: testy + build zielone.
2. Kontrakt: body `{ firstLapStartAt }` (ISO) ↔ `AlignLapsDto`; odpowiedź `{ aligned, firstLapStartAt, lastLapFinishedAt }` ↔ typ w `api.ts`.
3. Ręcznie po wdrożeniu: Analytics → Align laps → sesja Le Most → ustawić start okr. 1 na pierwszy spadek prędkości po starcie → Save → Lap compare pokazuje ślady dla okrążeń 121 i 103.
