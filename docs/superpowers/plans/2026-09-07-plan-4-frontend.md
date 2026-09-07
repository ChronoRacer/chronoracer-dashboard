# Konsola — Plan 4: pit-wall (React) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Pit-wall ma pokazywać **1:1 to, co widzi kierowca na Konsoli** (pas werdyktu, belka widoków, trzy sloty z siedmioma modułami w dwunastu stylach, przejęcie ekranu, widoki Boks/Stint/Zjazd/Diagnostyka/Menu) na podstawie `display_state` z auta i wartości z telemetrii, oraz dawać zespołowi pięć nowych sterowań auta (widok, cele opon, zużycie paliwa, cel postoju, tryb nocny) z potwierdzeniem acka — bez naruszania dotychczasowego mirrora dla starszego firmware.

**Architecture:** Nowy katalog `src/modes/race/console/` z własnym arkuszem `console.css` (CSS przeniesiony z `docs/design/console-mockup.html`, jednostka `--u` z container queries: `.screen{--u:0.078125cqw}` dla ekranu 1280×400, `.slotc{--u:0.235111cqw}` dla slotu 425×334 — mirror skaluje się do dowolnej szerokości panelu jak makieta). `ConsoleMirror` jest **czystym renderem** `DashDisplayState` + `TelemetrySample` + `CarDefinitions` + historii: nie liczy własnego werdyktu (tekst/poziom przychodzą z auta, R52), nie wnioskuje o stanie nawigacji (tylko to, co auto raportuje). `DashMirrorTab` przełącza się na `ConsoleMirror` gdy `displayState.mode === 'console'`, w przeciwnym razie zostaje stary mirror (R49). Wartości: `sample.extra[sensorKey]` (klucze auta 1:1 — `obd_coolant_temp`, `tire_pressure_fl`…), a dla kanałów top-level (`coolantTempC`…) przez `resolveSensor`; progi z `definitions.sensors[key]` (`min/warning/alarm/max/alarmDirection`) — **te same liczby, które auto publikuje w `definitions`**, więc mirror koloruje tak jak auto. Historia do śladów/dryfu z `history` w `RaceContext` (1200 próbek ≈ 5 min przy 4 Hz — okno „20 min" w Nadzorze rysuje to, co jest, z podpisem realnego zakresu). Sterowania: `Cars.setView/setTireTargets/setFuelPerLap/setPitTarget/setNight` (endpointy z Planu 3), ack przez `lastButtonAck.ackId === id` (ten sam kanał `carButtonAck`, którego używa `save view`). Testy: vitest + jsdom + `@testing-library/react` (do dodania) dla `Band`, `verdict` (mirror pokazuje tekst z auta), `ConsoleMirror` (3 sloty, takeover), `consoleFormat` (precyzja per jednostka — identyczna z `backend/verdict.py::format_value` auta).

**Tech Stack:** React 18, Vite 5, TypeScript 5.6 (`strict`), Tailwind 3.4 (tylko chrome wokół mirrora — wnętrze mirrora używa klas z `console.css`, żeby CSS makiety przenieść dosłownie), vitest 2 (+ `jsdom`, `@testing-library/react`, `@testing-library/jest-dom` — devDependencies do dodania), Node 20 (`~/.local/opt/node/bin`), fonty Saira/Saira Condensed z Google Fonts (`index.css` już importuje Google Fonts; dodać Saira do tego samego `@import`).

**Spec:** `~/dashboard_app/docs/superpowers/specs/2026-09-07-console-dash-design.md` §3.2 (powłoka), §3.5 (wstęga), §3.6 (moduły R20–R26), §3.8 (przejęcie), §3.9 (widoki), §3.10 R41 (pola `display_state`), §5 R49–R52. Wizualny spec: `~/dashboard_app/docs/design/console-mockup.html` — CSS w `<style>` (linie ~40–630), sekcje HTML: `MESSAGE ALERT` (l. 636), `BOKS VIEW` (747), `SLOT GRID` (859), fragmenty modułów `<!-- 0 single_gauge -->` (1049, Nadzór s1), `0b`/`0c` (calm / chart = Nadzór s2), `7C digital`/`7D ladder`/`7E typo` (1135/1203/1252 — Jeden s1–3), `8 two_slot` (1283, Dwa s1), `3b two_slot columns` (1316, Dwa s2), `6 four_gauges` (1348), `3 six_data` (1366, Sześć s1), `3b six_data list` (1388, Sześć s2), `1 tire_pressure` (1415, Opony — zawiera SVG sylwetki NC), `5 race_info` (1467, Wyścig), `CONFIG FLOW` (1522, menu modułu), `STINT` (1721), `ZJAZD` (1782), `DIAGNOSTYKA` (1825), `MENU` (1866). Kontrakt auta: `~/dashboard_app/backend/display_state.py` (klucze snapshotu), `~/dashboard_app/backend/modules.py` (`MODULES` id 1–7, `name`, `styles`, `configKind`), `~/dashboard_app/backend/verdict.py::format_value` (precyzja), `~/dashboard_app/car/console/Band.qml` (gramatyka wstęgi po stronie auta — pozycje bramek liczone identycznie).

## Global Constraints

- Repo: `/home/alpaca/electra-racing-frontend`, gałąź `production`, commity prosto na `production`. **PATH:** każde polecenie node/npm poprzedzić `export PATH=$HOME/.local/opt/node/bin:$PATH`. `node_modules` instalowane przez kontrolera przed Task 1 (log w scratchpadzie); jeśli brak — `npm install --no-audit --no-fund`.
- Po każdym zadaniu: `npm test` (vitest) zielone z czystym outputem i `npm run build` (`tsc && vite build`) zielone. Zero `any` poza granicą z socketem (jak dotąd w `RaceContext`).
- **Identyfikatory w kodzie po angielsku; tekst widoczny dla użytkownika może być po polsku** (CLAUDE.md repo). Napisy wewnątrz mirrora są **dokładnie** tymi, które pokazuje auto (polskie: „Wszystko w normie", „Przegląd · Boks · Stint · Zjazd · Diagnostyka", „20 min temu", „tempo zmiany"…) — to lustro ekranu, nie UI pit-wallu. Chrome wokół mirrora (nagłówki, przyciski, tooltipy) po angielsku jak reszta aplikacji.
- Mirror nie zgaduje: werdykt (`displayState.verdict`), widok (`displayState.view`), takeover (`displayState.takeover`), noc (`displayState.night`), sloty (`displayState.slots[].module/config`) — wyłącznie z `display_state`. Gdy pola brak (stare firmware) → `DashMirrorTab` zostaje przy starym mirrorze. Wartości czujników i progi — z telemetrii/definicji; mirror **koloruje** wartości sam (auto nie wysyła koloru per kanał), tą samą regułą co auto: `calm` bez koloru, `warn` bursztyn, `alarm` czerwień, kierunek z `alarmDirection`, dwustronne progi opon (`warningHi/alarmHi` jeśli auto je publikuje w `definitions`; jeśli nie — bramki dolne tylko).
- CSS makiety przenosić **dosłownie** do `console.css` (te same nazwy klas, wartości `calc(N * var(--u))`, kolory `--asphalt/--panel/--bone/--slate/--amber/--redline/--fresh`), bez Tailwinda wewnątrz `.screen`. Klasy makiety są zakresowane pod `.console-mirror` (prefiks w selektorach lub wrapper), żeby nie kolidowały z resztą aplikacji (`.band`, `.slot`, `.rail` to nazwy ogólne).
- Nazwy plików komponentów modułów po polsku wg spec R50 (`Nadzor.tsx, Jeden.tsx, Dwa.tsx, Cztery.tsx, Szesc.tsx, Opony.tsx, Wyscig.tsx`) — to nazwy modułów z rejestru auta (`moduleRegistry[].name`), świadomy wyjątek od reguły angielskich identyfikatorów; mapowanie `name → komponent` w `modules/index.ts`.
- Formatowanie liczb: `consoleFormat.ts::fmtValue(v, unit)` — `V` 1 miejsce, `bar` 2, `λ` 2, `%` ze znakiem 0, inaczej `|v|<10` → 1, `≥10` → 0 (identycznie z autem; test).
- Testy komponentów: `vitest` z `environment: 'jsdom'` **tylko dla plików `*.test.tsx`** (przez `// @vitest-environment jsdom` na górze pliku — nie zmieniać globalnego `environment: 'node'`, bo istniejące testy libów go nie potrzebują); `include` w `vitest.config.ts` rozszerzony o `tsx`.
- Nie wdrażać (`docker compose`) w ramach planu; nie commitować `.env*`.
- Commit trailer (dokładnie):
  ```
  Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```

---

## File Structure

| plik | odpowiedzialność |
|---|---|
| `package.json` / `package-lock.json` | devDependencies `jsdom`, `@testing-library/react`, `@testing-library/jest-dom`; skrypty bez zmian |
| `vitest.config.ts` | `include: ['src/**/*.{test,spec}.{ts,tsx}']`, `setupFiles: ['src/test/setup.ts']` |
| `src/test/setup.ts` | `import '@testing-library/jest-dom/vitest'` |
| `src/index.css` | `@import` Google Fonts rozszerzony o `Saira:wght@400;500;600` i `Saira+Condensed:wght@400;500;600;700` |
| `src/lib/api.ts` | `DashDisplayState` + pola R41 (`mode, view, verdict, takeover, night, cycleOrder, moduleRegistry, slots`), `ConsoleView`, `DashState.console?`; `Cars.setView/setTireTargets/setFuelPerLap/setPitTarget/setNight` |
| `src/modes/race/console/console.css` | CSS makiety (tokeny, `.screen`, `.strip`, `.rail`, `.band`, `.slots/.slot-live/.slotc`, moduły `.sg .tk .ld .ty .two .cols .four .six .tp .ri`, `.boks`, `.stint`, `.zjazd`, `.diag`, `.menu`, `.alert`, `.breathe`) zakresowany pod `.console-mirror` |
| `src/modes/race/console/consoleFormat.ts` (+ `.test.ts`) | `fmtValue`, `fmtRace`, `fmtLap3`, `stateOf(value, thr)`, `bandGeometry(thr, value, target)` → pozycje % bramek/wypełnienia/celu (czysta funkcja; test) |
| `src/modes/race/console/useConsoleData.ts` | hook: `valueOf(key)`, `thresholdOf(key)` (z `definitions`), `statsOf(key, secs)` (z `history`: first/last/min/max/slope per min — ten sam algorytm co `backend/services/chart_service.py::stats` w uproszczeniu: regresja liniowa), `seriesOf(key, secs)` |
| `src/modes/race/console/Band.tsx` (+ `Band.test.tsx`) | wstęga: `value, thr, target?, drift?, dense?` → `.band` z `.track/.fill/.gw/.ga/.tgt/.drift` (pozycje z `bandGeometry`) |
| `src/modes/race/console/NameBar.tsx` | pasek nazwy czujnika 28 px (`.gname`) |
| `src/modes/race/console/modules/{Nadzor,Jeden,Dwa,Cztery,Szesc,Opony,Wyscig}.tsx`, `modules/index.ts` | moduły; każdy przyjmuje `{ config, style, data }`; `index.ts`: `MODULE_COMPONENTS: Record<string, FC<ModuleProps>>` po `name` z rejestru + `moduleNameById(ds, id)` |
| `src/modes/race/console/Trace.tsx` | wykres SVG (ślad + próg przerywany + prognoza kropkowana) dla Nadzoru |
| `src/modes/race/console/ConsoleSlots.tsx` | siatka trzech slotów (`.slots`), `picked` = `selectedSection`, menu modułu (`ui.slotN`) jako `.cfg` z `CONFIG FLOW` |
| `src/modes/race/console/views/{OverviewView,PitView,StintView,StopView,DiagView,MenuView}.tsx` | widoki — Overview = `ConsoleSlots`; Pit z `displayState.ui.driver_messages`/`inbox`? → **tylko to, co auto wysyła**: Boks renderuje `takeover`+ostatnie wiadomości z `comms` (RaceContext), Stint z `laps/stats` + `extra.*`, Zjazd/Diagnostyka z `extra`/`definitions` (pola jak w `DiagTab`), Menu z `ui.settings` |
| `src/modes/race/console/Takeover.tsx` | pełnoekranowe przejęcie (`.alert` pole/ramka nocna/flaga) wg `takeover.state` |
| `src/modes/race/console/ConsoleMirror.tsx` (+ `ConsoleMirror.test.tsx`) | `.console-mirror > .screen`: `Strip` (werdykt), obszar widoku (`view` → komponent), `Rail`, `Takeover` na wierzchu; props: `ds, sample, history, definitions, comms, laps, stats, now` |
| `src/modes/race/console/ConsoleControls.tsx` | panel sterowań: widok (5 przycisków), noc (toggle), cele opon (4 pola + „send"), zużycie/okrążenie, cel postoju — każdy z ackiem (`pending → ✓ acked / no ack`) |
| `src/modes/race/tabs/DashMirrorTab.tsx` | gałąź `mode === 'console'` → `<ConsoleMirror …/>` w tej samej ramce (aspect 1280/400) + `<ConsoleControls/>` pod spodem; reszta bez zmian |
| `src/modes/race/tabs/PitTab.tsx` | sekcja „Car settings" z `ConsoleControls` (opony/paliwo/postój) — ten sam komponent, inny wybór sekcji |

---

### Task 1: Narzędzia testowe, typy, klient API, fonty

**Files:**
- Modify: `package.json`, `package-lock.json`, `vitest.config.ts`, `src/index.css`, `src/lib/api.ts`
- Create: `src/test/setup.ts`, `src/lib/api.console.test.ts`

**Interfaces:**
```ts
// api.ts
export type ConsoleView = 'overview' | 'pit' | 'stint' | 'stop' | 'diag';
export interface DashSlot { slot: number; module: number; moduleName: string; config: { sensorKey?: string; sensors?: string[]; sensorKeyA?: string; sensorKeyB?: string; style?: number; window?: number } & Record<string, unknown> }
export interface DashVerdict { level: 'calm' | 'watch' | 'alarm' | 'call' | string; text: string }  // poziomy z backend/verdict.py::compute_verdict (watch = bursztyn, call = zielone potwierdzenie ≤2 s)
export interface DashTakeover { id: string; kind: string; text: string; state: 'pending' | 'acked' | 'none' }
export interface DashModuleDef { id: number; name: string; styles: number }
export interface DashDisplayState { …istniejące…; mode?: 'console' | string; view?: ConsoleView | string; verdict?: DashVerdict; takeover?: DashTakeover | null; night?: boolean; cycleOrder?: number[]; moduleRegistry?: DashModuleDef[]; slots?: DashSlot[] }
export interface ConsoleEcho { view?: ConsoleView; tireTargets?: Partial<Record<'fl'|'fr'|'rl'|'rr', number>>; fuelPerLapPct?: number; pitTargetSecs?: number; night?: boolean; at: number }
export interface DashState { …; console?: ConsoleEcho | null }
Cars.setView(carKey, view) → apiPost<{delivered: boolean; view: ConsoleView; id: string}>(`/cars/${carKey}/view`, { view })
Cars.setTireTargets(carKey, t: Partial<Record<'fl'|'fr'|'rl'|'rr', number>>) → `/cars/${carKey}/tire-targets`
Cars.setFuelPerLap(carKey, pct) → `/cars/${carKey}/fuel-per-lap` {pct};  Cars.setPitTarget(carKey, seconds) → `/cars/${carKey}/pit-target` {seconds};  Cars.setNight(carKey, night) → `/cars/${carKey}/night` {night}
```
Test `api.console.test.ts`: `fetch` zamockowany (`vi.stubGlobal('fetch', vi.fn(...))`) — `Cars.setTireTargets('car-95', {fl: 2.1})` woła `POST /api/cars/car-95/tire-targets` z body `{"fl":2.1}`; `setView('car-95','pit')` → `{"view":"pit"}` (sprawdzić, jak `apiPost` buduje URL/prefiks — dostosować oczekiwania do faktycznego `api()`).

- [ ] **Step 1:** `npm install --save-dev jsdom@^25 @testing-library/react@^16 @testing-library/jest-dom@^6`; `vitest.config.ts` (`include` z tsx, `setupFiles`); `src/test/setup.ts`. `npm test` — istniejące 6 plików testów nadal zielone.
- [ ] **Step 2 (TDD):** test API → RED; typy + metody `Cars.*` → GREEN.
- [ ] **Step 3:** `index.css` — fonty Saira; `npm run build`.
- [ ] **Step 4:** commit `"pit-wall: console display_state types, car console commands, DOM test setup"`.

---

### Task 2: `console.css`, `consoleFormat`, `useConsoleData`, `Band`, `NameBar`

**Files:**
- Create: `src/modes/race/console/console.css`, `consoleFormat.ts`, `consoleFormat.test.ts`, `useConsoleData.ts`, `Band.tsx`, `Band.test.tsx`, `NameBar.tsx`

**Interfaces:**
```ts
// consoleFormat.ts
export type ChanState = 'calm' | 'warn' | 'alarm';
export interface Thr { label?: string; unit?: string; min?: number; max?: number; warning?: number; alarm?: number; warningHi?: number; alarmHi?: number; direction?: 'high' | 'low' }
export function fmtValue(v: number | undefined | null, unit: string): string   // "—" gdy brak
export function stateOf(v: number | undefined, thr: Thr | null): ChanState     // high: v≥alarm→alarm, v≥warning→warn; low: v≤alarm→alarm, v≤warning→warn; dwustronne: dodatkowo v≥alarmHi/warningHi
export interface BandGeom { fillPct: number; gates: { pos: number; level: 'warn' | 'alarm' }[]; targetPct?: number; drift?: { fromPct: number; toPct: number; rose: boolean } }
export function bandGeometry(thr: Thr | null, v: number | undefined, target?: number, drift?: { from: number; to: number }): BandGeom  // pozycje % w [0,100] po (x−min)/(max−min); bramki poza zakresem pomijane (nie parkowane); drift tylko gdy |to−from| ≥ 4 % zakresu
export function fmtRace(secs: number): string   // "3:41:07"
export function fmtLap3(secs: number): string   // "2:09.812"
// useConsoleData.ts
export interface ConsoleData { valueOf(key: string): number | undefined; thresholdOf(key: string): Thr | null; labelOf(key: string): string; unitOf(key: string): string; statsOf(key: string, secs: number): { first: number; last: number; min: number; max: number; slopePerMin: number; n: number } | null; seriesOf(key: string, secs: number): [number, number][]; now: number }
export function useConsoleData(sample, history, definitions, now): ConsoleData  // useMemo po (sample, history, definitions); valueOf: `extra[key]` liczbowo, inaczej `resolveSensor(key)?.get(sample)`; thresholdOf: definitions.sensors.find(key) → Thr (label = dashLabel ?? label; direction = alarmDirection ?? 'high'); statsOf/seriesOf: próbki z `history` z `Date.parse(time) ≥ now − secs·1000`, slope = regresja liniowa (jednostki/min)
```
Testy: `consoleFormat.test.ts` — `fmtValue(13.9,'V')==='13.9'`, `(1.712,'bar')==='1.71'`, `(0.987,'λ')==='0.99'`, `(22,'%')==='+22'`, `(104,'°C')==='104'`, `(7.25,'°C')==='7.3'`, `undefined → '—'`; `stateOf` dla high/low/dwustronnych; `bandGeometry` coolant 60–120/102/111 przy 104 → `fillPct≈73.3`, bramki `[{70,'warn'},{85,'alarm'}]`; opony 1.5–3.0 z `warning 1.8 alarm 1.6 warningHi 2.4 alarmHi 2.6` → 4 bramki; brak `max` → bramki puste, `fillPct 0`. `Band.test.tsx` (jsdom): renderuje `.gw` na `left: 70%` i `.ga` na `85%`, klasa stanu na `.fill` (`warn`), `.tgt` gdy `target`, brak `.drift` gdy dryf < 4 %.

- [ ] **Step 1:** `console.css` — przenieść z makiety blok tokenów (`:root` → `.console-mirror` scope), `.screen/.strip/.rail/.band/.slots/.slot-live/.slotc/.gname` i wspólne typograficzne klasy (`.num`, `.lbl`, `.sm`, `.unit`); moduły dochodzą w Task 3–4 (każde zadanie dopisuje swój blok CSS z makiety).
- [ ] **Step 2 (TDD):** testy `consoleFormat` → implementacja; testy `Band` → `Band.tsx` + `NameBar.tsx`.
- [ ] **Step 3:** `npm test`, `npm run build`; commit `"pit-wall console: mockup CSS, value formatting, band grammar, data hook"`.

---

### Task 3: Moduły Nadzór, Jeden, Dwa (+ `Trace`)

**Files:**
- Create: `modules/Nadzor.tsx`, `modules/Jeden.tsx`, `modules/Dwa.tsx`, `Trace.tsx`, `modules/index.ts`, `modules/modules.test.tsx`
- Modify: `console.css` (bloki `.sg`, `.tk`, `.ld`, `.ty`, `.two`, `.cols` z makiety)

**Interfaces:**
```ts
export interface ModuleProps { config: DashSlot['config']; style: number; data: ConsoleData }
// index.ts
export const MODULE_COMPONENTS: Record<string, React.FC<ModuleProps>>  // 'nadzor','jeden','dwa','cztery','szesc','opony','wyscig' (nazwy z backend/modules.py — sprawdzić `name` w MODULES)
export function moduleFor(slot: DashSlot, registry?: DashModuleDef[]): React.FC<ModuleProps> | null  // po slot.moduleName, fallback po registry.find(id).name
```
- `Nadzor` (s1 = fragment `0 single_gauge`/`0b`: cyfra 118 u, kolumna „tempo zmiany"/„do progu", `Trace` z prognozą kropkowaną `futureSecs 480`, oś „20 min temu · teraz · +8 min"; s2 = `0c`: nagłówek „okno 20 min · 5 · 60", pełny ślad). ETA do progu: `(threshold − last)/slopePerMin` gdy zmierza do progu i `|slope| ≥ 0.02·span/min`… (jak `backend/projection.py::eta_minutes` — skopiować reguły: brak gdy próg brak, nachylenie w złą stronę, `|slope|` poniżej progu istotności, ETA > 120 min).
- `Jeden` (s1 `7C` łuk 240° 48 segmentów SVG, s2 `7D` drabina 30 segmentów, s3 `7E` typograficzny) — kolory segmentów: zapalone do wartości w kolorze stanu, strefy warn/alarm stałe bursztyn/czerwień przygaszone; oba progi podpisane.
- `Dwa` (s1 `8 two_slot` wiersze: cyfra 84 u + kolumna nazwa/margines/tempo + wstęga; s2 `3b two_slot columns`: kolumny z drabiną segmentową na całą szerokość kolumny).
- Test `modules.test.tsx` (jsdom): dla każdego modułu render z `ConsoleData`-stubem (obiekt z funkcjami) i sprawdzenie: nazwa czujnika z `labelOf`, wartość sformatowana (`104`), klasa stanu `warn` na cyfrze, oba progi w DOM (`102`, `111`), `style` 1..N daje inny główny element (`.sg`/`.tk`/`.ld`/`.ty`).

- [ ] **Step 1 (TDD):** testy → RED; komponenty + CSS → GREEN.
- [ ] **Step 2:** `npm run build`; commit `"pit-wall console: Nadzor, Jeden, Dwa modules"`.

---

### Task 4: Moduły Cztery, Sześć, Opony, Wyścig

**Files:**
- Create: `modules/Cztery.tsx`, `modules/Szesc.tsx`, `modules/Opony.tsx`, `modules/Wyscig.tsx`, `modules/mx5Top.tsx` (SVG sylwetki NC z `1 tire_pressure` jako komponent; koła jako `<rect>` kolorowane stanem)
- Modify: `modules/index.ts`, `console.css` (`.four`, `.six`, `.tp`, `.ri`), `modules/modules.test.tsx`

- `Cztery` (2×2 kafle, `.slotc.tiled` 3 u marginesy, cyfra 66 u, wstęga z dryfem); `Szesc` (s1 2×3 kafle 42 u gęste; s2 lista sześciu wierszy `3b six_data list`); `Opony` (`1 tire_pressure`: siatka 1fr|118u|1fr × 2, sylwetka NC, wstęgi dwustronne z celem z `dashState.console?.tireTargets` **lub** `extra.tire_targets_*` jeśli auto je publikuje — sprawdzić w `~/dashboard_app/main.py` co trafia do telemetrii; jeśli nic — cel z echa serwera, a gdy brak → bez trójkąta); `Wyscig` (`5 race_info`: sześć sekcji — do mety z `raceEndMs`, cel/najlepsze z `targetLapMs/bestLapMs`, pozycja z `displayPosition` + pasek świeżości, przewaga z `gapS`, stint z `stintStartMs/stintCorrMs`, okrążenia do flagi/paliwo z `extra.laps_to_flag`/`extra.fuel_laps_left` jeśli auto je publikuje — inaczej „—").
- Testy jak w Task 3 (+ Opony: cztery koła z klasami stanu, tylne prawe `warn` przy 1.71 z progami dwustronnymi; Wyścig: „do mety" sformatowane, ✓ gdy `|best−target| ≤ 0.3 s`).

- [ ] **Step 1 (TDD)**, **Step 2:** build; commit `"pit-wall console: Cztery, Szesc, Opony (NC top view), Wyscig modules"`.

---

### Task 5: Powłoka — `ConsoleMirror`, `ConsoleSlots`, widoki, `Takeover`, przełączenie w `DashMirrorTab`

**Files:**
- Create: `ConsoleMirror.tsx`, `ConsoleMirror.test.tsx`, `ConsoleSlots.tsx`, `Takeover.tsx`, `views/OverviewView.tsx`, `views/PitView.tsx`, `views/StintView.tsx`, `views/StopView.tsx`, `views/DiagView.tsx`, `views/MenuView.tsx`
- Modify: `console.css` (`.alert`, `.boks`, `.stint`, `.zjazd`, `.diag`, `.menu`, `.cfg`), `src/modes/race/tabs/DashMirrorTab.tsx`

**Interfaces:**
```tsx
export interface ConsoleMirrorProps { ds: DashDisplayState; sample: TelemetrySample | null; history: TelemetrySample[]; definitions: CarDefinitions | null; comms: CommMessage[]; laps: Lap[]; stats: LapStats | null; now: number; anchors: { raceEndMs, stintStartMs, stintCorrMs, targetLapMs, bestLapMs, gapS, displayPosition } }
export function ConsoleMirror(p: ConsoleMirrorProps): JSX.Element  // .console-mirror > .screen[data-night]: Strip(verdict) · view · Rail(view, hints) · Takeover(ds.takeover, ds.night)
```
- `Strip`: `ds.verdict.text` w kolorze `ds.verdict.level` (klasy `.strip.warn/.alarm`), po prawej zegar „do mety" (jak makieta) z `raceEndMs`.
- `Rail`: pięć zakładek, aktywna = `ds.view` (domyślnie `overview`), podpowiedzi przycisków jak makieta.
- `ConsoleSlots`: `ds.slots` (3) → `.slot-live` (+`.picked` gdy `selectedSection === i` i `level ∈ {2,3}`) → `.slotc` (klasa `tiled` dla `cztery`/`szesc` s1, `bare` dla `wyscig`? — wg makiety `.slotc.ri-pad`) → `moduleFor(slot)`; menu modułu otwarte (`gaugeMenu[i]` + `ui.slotN`) → nakładka `.cfg` z `CONFIG FLOW` (lista kanałów z kursorem, wskaźnik stylu ◀ 2/3 ▶).
- `Takeover`: `takeover.state === 'pending'` → pełne pole bursztynowe (`kind === 'flag'` → czerwone, `night` → ramka zamiast pola) z kickerem `BOKS`/`FLAGA`, tekstem 64 u, `.breathe`; `'acked'` → zielone potwierdzenie (mirror pokazuje dopóki auto raportuje `acked`); `null`/`'none'` → nic.
- Widoki: Overview = sloty; Pit (`BOKS VIEW`): bieżąca wiadomość = `takeover` (lub ostatnia `to_car` z `comms`), historia = `comms` (do 6, `sent`/`acked` klasy); Stint (`STINT`): tempo z `laps/stats`, zużycie z `extra.fuel_*`, kolumna „teraz" z wartościami; Stop (`ZJAZD`): lista kontrolna z `extra`/`definitions` (temperatury, ciśnienia, napięcie) z zielenią/czerwienią; Diag (`DIAGNOSTYKA`): wiersze `{name, state, detail}` — **z `ds.diagRows` jeśli auto je publikuje w `display_state`** (sprawdzić `backend/display_state.py`; jeśli nie — z `extra.obd`/`definitions.sources` jak `DiagTab`); Menu (`MENU`): `ui.settings` lista z kursorem.
- `DashMirrorTab`: `const console = displayState?.mode === 'console'` → w ramce `aspectRatio 1280/400` renderuje `<ConsoleMirror …/>` zamiast bloku `panels.map`; flaga/overlay legacy nie renderowane w trybie console (auto pokazuje to jako takeover); `ProfileRail` zostaje.
- Test `ConsoleMirror.test.tsx` (jsdom): `ds` z 3 slotami (`nadzor` s1, `cztery`, `wyscig`), `verdict {warn, 'Temperatura cieczy 104 °C · próg za ≈3 min'}`, `view 'overview'` → 3 `.slot-live`, tekst werdyktu **dokładnie** z `ds` (mirror nie liczy własnego — test podaje sprzeczną telemetrię 92 °C i oczekuje tekstu z `ds`), aktywna zakładka „Przegląd"; z `takeover {state:'pending', kind:'msg', text:'BOX IN 3 LAPS'}` → `.alert` widoczny z tekstem i kickerem `BOKS`; `night: true` → `.screen[data-night="true"]`.

- [ ] **Step 1 (TDD)**, **Step 2:** build + ręczny podgląd: `npm run dev` nie ma dostępu do produkcyjnego backendu z Pi — zamiast tego **strona Storybook-lite**: `src/dev/ConsolePreview.tsx` (opcjonalnie, gdy tanie: trasa `/dev/console` tylko w `import.meta.env.DEV`) renderująca `ConsoleMirror` ze stałym `ds`/`sample` — zrzut ekranu przez headless Chromium (`chromium --headless=new --screenshot`) z `vite preview` **jeśli** Chromium jest dostępne na Pi (jest — używane do makiet); PNG do `docs/`? nie — do scratchpadu, opisać w raporcie, porównać z makietą `SLOT GRID`.
- [ ] **Step 3:** commit `"pit-wall: ConsoleMirror — verdict strip, views, slots, takeover; DashMirrorTab switches on mode=console"`.

---

### Task 6: Sterowania Konsoli (`ConsoleControls`) w Dash mirror i Pit

**Files:**
- Create: `src/modes/race/console/ConsoleControls.tsx`, `ConsoleControls.test.tsx`
- Modify: `src/modes/race/tabs/DashMirrorTab.tsx` (pod mirrorem: sekcja „Console controls": view + night), `src/modes/race/tabs/PitTab.tsx` (panel „Car settings": tire targets, fuel per lap, pit target)

**Interfaces:**
```tsx
export function ConsoleControls({ sections }: { sections: ('view' | 'night' | 'tires' | 'fuel' | 'pit')[] }): JSX.Element
// wewnątrz: useRace() → carKey, displayState, lastButtonAck; useAck(): { send(fn: () => Promise<{id: string}>): void; status: 'idle' | 'pending' | 'acked' | 'noack'; } — acked gdy lastButtonAck.ackId === id; noack po 4 s (jak RemoteTab ACK_TIMEOUT_MS)
```
- Widok: pięć przycisków (Przegląd/Boks/Stint/Zjazd/Diagnostyka — etykiety jak na aucie, tooltip angielski), aktywny = `displayState.view`; klik → `Cars.setView`; stan acka przy przycisku.
- Noc: toggle, stan z `displayState.night`.
- Opony: 4 inputy (bar, krok 0.05) wstępnie z `Cars.dashState().console?.tireTargets` (pobranie przy montażu), „Send targets" → `setTireTargets` tylko z wypełnionymi polami.
- Paliwo/okrążenie: input % (0–100, krok 0.1) → `setFuelPerLap`; cel postoju: input s → `setPitTarget`.
- Test (jsdom, `Cars.*` zamockowane `vi.mock('@/lib/api')`, `useRace` zamockowane): klik „Boks" woła `setView('car-95','pit')`, przycisk pokazuje „sending…", po podaniu `lastButtonAck {ackId: id}` → „✓"; formularz opon wysyła tylko wypełnione pola.

- [ ] **Step 1 (TDD)**, **Step 2:** build; commit `"pit-wall: console controls — view, night, tyre targets, fuel per lap, pit target (car-acked)"`.

---

### Task 7: Weryfikacja końcowa i dokumentacja

- [ ] `npm test`, `npm run build`; `CLAUDE.md` — sekcja „Console mirror" (co renderuje, skąd dane, że werdykt/nawigacja tylko z auta, gdzie CSS makiety, jak dodać moduł); commit `"docs: console mirror in CLAUDE.md"`.

---

## Verification (cały plan)

1. `npm test` — wszystkie testy (stare 6 + nowe) zielone, output czysty; `npm run build` zielony.
2. Kontrakt z autem: nazwy modułów w `MODULE_COMPONENTS` = `name` z `~/dashboard_app/backend/modules.py::MODULES`; pola `DashDisplayState` = klucze z `backend/display_state.py::build_display_state`; `fmtValue` = `backend/verdict.py::format_value` (te same przypadki testowe).
3. Wizualnie: zrzut `ConsoleMirror` (Task 5) obok `SLOT GRID` z makiety — te same proporcje, fonty Saira, brak koloru w spokoju.
4. Wdrożenie: poza planem (`docker compose build && up -d` na hoście przez użytkownika).
