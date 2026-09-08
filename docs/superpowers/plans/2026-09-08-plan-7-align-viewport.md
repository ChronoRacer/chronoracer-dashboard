# Align laps — linie podziału okrążeń i sterowanie widocznym zakresem — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** W narzędziu *Analytics → Align laps* wykres telemetrii ma pokazywać **linię w każdym miejscu przeskoku okrążenia** (start okrążenia N) z **numerem okrążenia**, a zakres widoczny ma być sterowany **przeciąganym paskiem zakresu** takim samym jak w *Replay* (przeciągnij krawędź = zoom, środek = przesuwanie), zamiast wyłącznie listy „zoom na okrążenie”. Pasek pokazuje też znaczniki okrążeń, więc widać strukturę całej sesji.

**Architecture:** `RangeBrush` z `ReplayTool.tsx` wyciągnięty do wspólnego `src/modes/analytics/RangeBrush.tsx` (bez zmian zachowania: `t0/t1/win/onChange`, `cursorT` staje się opcjonalny, dochodzi opcjonalne `ticks?: number[]` — cienkie kreski granic okrążeń w tle paska); `ReplayTool` importuje go zamiast lokalnej definicji (usunąć lokalną kopię). `AlignTool` dostaje stan `view: [fromMs, toMs]` (domyślnie pełny zakres telemetrii) sterowany paskiem; lista „Zoom: lap N” ustawia `view` na okrążenie ± `ZOOM_PAD_MS`, „Whole session” resetuje do pełnego zakresu; zmiana `t0` (nudge/auto/pole) **nie** rusza `view`. `AlignChart` rysuje wszystkie granice z okna: pionowa linia + etykieta numeru okrążenia, z prostym odgęszczaniem etykiet (etykieta tylko gdy odległość w pikselach od ostatniej narysowanej ≥ `LABEL_MIN_PX`), plus wyróżnienie okrążenia wskazanego przez zoom. Logika odgęszczania i wyboru widocznych granic — czysta funkcja w `alignUtils.ts` (testowana).

**Tech Stack:** React 18 + Vite + TS strict, vitest/jsdom, repo `~/electra-racing-frontend`, gałąź `production`, Node 20 (`~/.local/opt/node/bin`).

**Spec:**
- R1. Linia dla **każdej** granicy okrążenia (start okrążenia N) w widocznym oknie; kolor `--accent` (`rgb(var(--accent))`) z przezroczystością ~0.45, 1 px; okrążenie wskazane przez zoom — linie startu i końca pełnym `--accent` + podświetlone tło pasma (jak dziś).
- R2. Etykieta = sam numer okrążenia, 10 px `JetBrains Mono`, u góry linii; rysowana tylko gdy od ostatniej narysowanej etykiety jest ≥ 26 px (przy pełnej sesji etykiety rzedną, linie zostają wszystkie). Etykieta pierwszej i ostatniej widocznej granicy ma pierwszeństwo (zawsze rysowana, o ile mieści się w obszarze wykresu).
- R3. Pasek zakresu pod wykresem: `RangeBrush` z `ticks` = pozycje startów okrążeń; pod paskiem, jak w Replay, czas początku/końca okna, `window <czas>` i przycisk `full` gdy okno węższe niż pełny zakres.
- R4. `view` klamrowany do zakresu telemetrii; minimalne okno 2 s; przy zmianie sesji lub pierwszym wczytaniu telemetrii `view` = pełny zakres.
- R5. `ReplayTool` zachowuje dotychczasowe zachowanie (import wspólnego komponentu, `cursorT` przekazywany dalej).

## Global Constraints
- Commity prosto na `production`; trailer dokładnie:
  ```
  Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```
- `export PATH=$HOME/.local/opt/node/bin:$PATH`; `npm test` (vitest, czysty output) + `npm run build` (raz, ~1–2 min) muszą przechodzić. Zero `any`. Copy UI po angielsku.
- Nie zmieniać backendu ani kontraktu `Laps.align`.

## File Structure
| plik | odpowiedzialność |
|---|---|
| `src/modes/analytics/RangeBrush.tsx` | wspólny pasek zakresu (przeniesiony z `ReplayTool`), `cursorT?`, `ticks?: number[]` |
| `src/modes/analytics/ReplayTool.tsx` | import `RangeBrush`, usunięcie lokalnej kopii |
| `src/modes/analytics/alignUtils.ts` + `.test.ts` | `visibleBoundaries(boundaries, win)`, `labelledBoundaries(visible, xOf, minPx)` → `{ boundary, showLabel }[]` |
| `src/modes/analytics/AlignTool.tsx` + `AlignTool.test.tsx` | stan `view`, pasek, linie + etykiety, zoom/reset |

---

### Task 1: linie okrążeń + pasek zakresu w Align laps

**Files:** Create `src/modes/analytics/RangeBrush.tsx`; Modify `src/modes/analytics/ReplayTool.tsx`, `alignUtils.ts`, `alignUtils.test.ts`, `AlignTool.tsx`, `AlignTool.test.tsx`.

**Interfaces:**
```ts
// RangeBrush.tsx
export function RangeBrush({ t0, t1, win, onChange, cursorT, ticks }: {
  t0: number; t1: number; win: [number, number]; onChange: (w: [number, number]) => void;
  cursorT?: number; ticks?: number[];
}): JSX.Element
// alignUtils.ts
export function visibleBoundaries(bs: LapBoundary[], win: [number, number]): LapBoundary[]   // startMs w [from, to]
export function labelledBoundaries(bs: LapBoundary[], xOf: (ms: number) => number, minPx = 26):
  { boundary: LapBoundary; showLabel: boolean }[]   // pierwsza i ostatnia zawsze true; kolejne gdy |x − ostatni_x| ≥ minPx
```
Testy `alignUtils.test.ts`: `visibleBoundaries` odcina spoza okna; `labelledBoundaries` przy gęstym rozstawie (x co 5 px, 20 granic) → etykiety tylko pierwsza, ostatnia i te co ≥ 26 px; przy rzadkim (x co 100 px) → wszystkie `true`; jedna granica → `true`.
Testy `AlignTool.test.tsx` (dopisać do istniejących): przy pełnym oknie liczba linii granic = liczba okrążeń importowanych, a liczba etykiet ≤ liczba linii; pasek zakresu jest w DOM (`data-testid="range-brush"` na kontenerze `RangeBrush`), a klik `full`/„Whole session” przywraca pełne okno (asercja na tekście czasu okna lub liczbie widocznych etykiet).

- [ ] **Step 1:** wydzielić `RangeBrush.tsx` (1:1 kod z `ReplayTool`, `cursorT` opcjonalny — kreska rysowana tylko gdy podany; `ticks` = cienkie kreski `bg-slate-500/40` w tle), podmienić użycie w `ReplayTool`, `npm test` (Replay bez regresji).
- [ ] **Step 2 (TDD):** testy `alignUtils` → `visibleBoundaries` / `labelledBoundaries`; `AlignChart` używa ich zamiast własnego `filter`.
- [ ] **Step 3 (TDD):** testy `AlignTool` → stan `view` + `RangeBrush` pod wykresem + pasek info (czasy, `window`, `full`), zoom-select ustawia `view`, „Whole session” resetuje, zmiana `t0` nie rusza `view`.
- [ ] **Step 4:** `npm test`, `npm run build`, commit `"analytics: lap split lines with numbers and a draggable viewport in Align laps"`.

## Verification
1. `npm test` + `npm run build` zielone; brak regresji w `ReplayTool` (jego testy, jeśli są, oraz ręczne sprawdzenie importu).
2. Ręcznie po wdrożeniu: Align laps → widać linię na każdym starcie okrążenia z numerem; przeciągnięcie krawędzi paska zawęża okno, środek przesuwa; „full” wraca do całej sesji.
