# Konsola — Plan 3: serwer (NestJS) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nauczyć backend pit-wallu nowego kontraktu `display_state` z auta (pola Konsoli z R41) i dać pit-wallowi pięć nowych komend do auta — `view`, `tire_targets`, `fuel_per_lap`, `pit_target`, `night` — jako REST-owe endpointy `POST /api/cars/:carKey/…` publikujące na MQTT `electra/racing/<carKey>/command` z `id` do acka, z testami jednostkowymi (jest) i przechodzącym `npm run build`.

**Architecture:** Wszystko w istniejącym module `comms` (`src/comms/`): typ `DisplayState` w nowym pliku `display-state.types.ts`, DTO z `class-validator` w `comms.dto.ts`, metody serwisu w `comms.service.ts` wg wzorca `saveLayout` (lookup auta → 404, `randomUUID()` → `broker.publish({id, type, body, at})` → `{delivered: true, id, …}`), endpointy w `CarCommandController` (`cars/:carKey`). Serwer **nie** przechowuje tych ustawień — auto trzyma je w `race_config.json` i odsyła w `display_state`/telemetrii; serwis pamięta jedynie ostatnio wysłane wartości w mapie per auto (`consoleEcho`) i pokazuje je w `GET dash-state.console`, żeby formularze pit-wallu miały punkt startowy po odświeżeniu strony. Testy: `jest` + `ts-jest` + `@nestjs/testing`, serwis testowany z mockami `PrismaService`/`RealtimeGateway`/`BrokerService` (żadnej bazy ani brokera w testach).

**Tech Stack:** NestJS 10, TypeScript 5.6, class-validator 0.14, mqtt 5, Prisma 5 (tylko `car.findUnique`), jest 29 + ts-jest 29 + `@nestjs/testing` 10 (do dodania), Node 20 na Pi (`~/.local/opt/node/bin`), obraz produkcyjny `node:22-alpine` (Dockerfile robi `npm install` — devDependencies trafiają do obrazu, akceptowalne).

**Spec:** `~/dashboard_app/docs/superpowers/specs/2026-09-07-console-dash-design.md` §3.8 R33 (typy komend i ciała), §3.10 R41 (pola `display_state`), §4 R46–R48. Kontrakt po stronie auta: `~/dashboard_app/backend/commands.py` (`VIEWS = overview|pit|stint|stop|diag`, `_TIRE_KEYS = fl|fr|rl|rr`, `route_extra_command` przyjmuje `body` skalarny **lub** obiekt `{view}`, `{pct}`, `{seconds}`, `{night}`, `{fl,fr,rl,rr}`; auto acka `{type:"ack", ackId:id}` na `…/comm`) i `~/dashboard_app/backend/display_state.py::build_display_state` (pełna lista kluczy snapshotu).

## Global Constraints

- Repo: `/home/alpaca/electra-racing-backend`, gałąź `production`, commity prosto na `production` (decyzja użytkownika). **PATH:** każde polecenie node/npm poprzedzić `export PATH=$HOME/.local/opt/node/bin:$PATH`. Nie instalować niczego globalnie.
- `npm run build` (`nest build`) musi przechodzić po każdym zadaniu; `npm test` (jest) musi przechodzić po każdym zadaniu od Task 1. Output testów czysty (bez `console.warn`/`Logger` szumu — w testach `Logger.overrideLogger(false)` lub mock).
- Zero zmian w `prisma/schema.prisma` (żadnej migracji — Dockerfile robi `db push --accept-data-loss` na starcie; nowe kolumny to ryzyko dla produkcyjnej bazy i nie są potrzebne).
- Zero zmian w logice `handleDisplayState` (R46) — tylko typowanie i test.
- Kształt komend na MQTT (R33, dokładnie): `{ id, type: 'view', body: { view }, at }`, `{ id, type: 'tire_targets', body: { fl?, fr?, rl?, rr? }, at }`, `{ id, type: 'fuel_per_lap', body: { pct }, at }`, `{ id, type: 'pit_target', body: { seconds }, at }`, `{ id, type: 'night', body: { night }, at }` — `at: new Date()` jak w reszcie serwisu. `type` małymi literami z podkreśleniem (auto robi `.lower()`, ale trzymamy kanon).
- Walidacja (class-validator, `ValidationPipe` globalny — sprawdzić w `src/main.ts`, czy `whitelist`/`transform` są włączone i **nie zmieniać** ustawień globalnych): `view ∈ {overview, pit, stint, stop, diag}`; `fl/fr/rl/rr` opcjonalne liczby `0.5–5.0` bar, co najmniej jedna; `pct` liczba `0–100`; `seconds` liczba `0–3600`; `night` boolean. Odrzucenie → 400 (standardowe zachowanie `ValidationPipe`).
- Testy w `src/**/*.spec.ts` (obok kodu, konwencja Nest); `jest.config.js` w katalogu głównym; `tsconfig.build.json` wyklucza `**/*.spec.ts`, żeby `nest build` nie kompilował testów do `dist/`.
- Commit trailer (dokładnie):
  ```
  Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```
- Nie wdrażać na serwer (`docker compose`) w ramach tego planu — serwer produkcyjny nie jest osiągalny z Pi; wdrożenie to osobna decyzja użytkownika.

---

## File Structure

| plik | odpowiedzialność |
|---|---|
| `package.json` | skrypt `test` (`jest`), `test:watch`; devDependencies `jest`, `ts-jest`, `@types/jest`, `@nestjs/testing` |
| `package-lock.json` | dotąd nieśledzony — od Task 1 commitowany |
| `jest.config.js` | preset `ts-jest`, `rootDir: 'src'`, `testRegex: '.*\\.spec\\.ts$'`, `moduleFileExtensions: ['js','json','ts']`, `testEnvironment: 'node'` |
| `tsconfig.build.json` | `exclude` + `"**/*.spec.ts"` |
| `src/comms/display-state.types.ts` | `DisplayStateSlot`, `DisplayStateVerdict`, `DisplayStateTakeover`, `DisplayStateModule`, `DisplayState` (legacy pola wymagane jak dziś + pola Konsoli opcjonalne), `CarDisplayStateEvent { carKey, state: DisplayState, at }`, `CONSOLE_VIEWS` const + `ConsoleView` typ |
| `src/comms/comms.dto.ts` | `SetViewDto`, `TireTargetsDto`, `FuelPerLapDto`, `PitTargetDto`, `NightDto` |
| `src/comms/comms.service.ts` | `handleDisplayState` z typem; `setView`, `setTireTargets`, `setFuelPerLap`, `setPitTarget`, `setNight`; prywatna `publishConsoleCommand(carKey, type, body)`; `consoleEcho: Map<carKey, ConsoleEcho>`; `dashState().console` |
| `src/comms/comms.controller.ts` | pięć nowych `@Post` w `CarCommandController` |
| `src/comms/display-state.types.spec.ts` | test R46: payload z nowymi polami przechodzi do `emitCarDisplayState` niezmieniony |
| `src/comms/comms.dto.spec.ts` | testy walidacji DTO (`validate()` z class-validator po `plainToInstance`) |
| `src/comms/comms.service.spec.ts` | testy serwisu: kształt publikacji, 404, echo w `dashState` |
| `src/realtime/realtime.gateway.ts` | `emitCarDisplayState(payload: CarDisplayStateEvent)` (tylko typ) |

---

### Task 1: Uruchomienie jest + baseline builda

**Files:**
- Modify: `package.json`, `tsconfig.build.json`
- Create: `jest.config.js`, `src/comms/comms.dto.spec.ts` (test dymny — rozszerzany w Task 3)
- Commit: `package-lock.json`

**Interfaces:** `npm test` uruchamia jest przez ts-jest na `src/**/*.spec.ts`; `npm run build` ignoruje `*.spec.ts`.

- [ ] **Step 1: baseline** — `export PATH=$HOME/.local/opt/node/bin:$PATH; npm run build` na czystym drzewie **musi przejść** (jeśli `@prisma/client` nie ma wygenerowanego klienta, `npx prisma generate` — zapisać w raporcie, czy było potrzebne). `git status` — poza `package-lock.json` czysto.
- [ ] **Step 2: zależności** — `npm install --save-dev jest@^29 ts-jest@^29 @types/jest@^29 @nestjs/testing@^10.4.4`; skrypty `"test": "jest"`, `"test:watch": "jest --watch"`; `jest.config.js` wg File Structure; `tsconfig.build.json` `exclude: ["node_modules", "dist", "**/*.spec.ts"]`.
- [ ] **Step 3: test dymny (TDD infrastruktury)** — `src/comms/comms.dto.spec.ts`: `PressButtonDto` z `key: 'ok'` → `validate()` zwraca `[]`; z `key: 'bogus'` → jeden błąd `isIn`. Uruchomić `npm test` — oba przechodzą; output czysty.
- [ ] **Step 4: build + commit** — `npm run build` przechodzi (sprawdzić, że w `dist/` nie ma `*.spec.js`); commit `"backend: jest + ts-jest test harness, spec files excluded from build"` (z `package-lock.json`).

---

### Task 2: Typ `DisplayState` + test przelotu (R46)

**Files:**
- Create: `src/comms/display-state.types.ts`, `src/comms/display-state.types.spec.ts`
- Modify: `src/comms/comms.service.ts` (sygnatura `handleDisplayState(carKey: string, payload: { state?: unknown; ts?: number })` — logika bez zmian), `src/realtime/realtime.gateway.ts` (typ parametru)

**Interfaces:**
```ts
export const CONSOLE_VIEWS = ['overview', 'pit', 'stint', 'stop', 'diag'] as const;
export type ConsoleView = (typeof CONSOLE_VIEWS)[number];
export interface DisplayStateSlot { slot: number; module: number; moduleName: string; config: Record<string, unknown> & { style?: number } }
export interface DisplayStateVerdict { level: 'calm' | 'watch' | 'alarm' | 'call' | string; text: string }  // poziomy z backend/verdict.py::compute_verdict (watch = bursztyn, call = zielone potwierdzenie ≤2 s)
export interface DisplayStateTakeover { id: string; kind: string; text: string; state: 'pending' | 'acked' | 'none' }
export interface DisplayStateModule { id: number; name: string; styles: number }
export interface DisplayState {
  // legacy (dzisiejszy kontrakt, wymagane)
  driver: string; configIndex: number; configName: string; level: number; selectedSection: number;
  seq: number; ts: number; gaugeMenu: boolean[]; ui: unknown; panels: number[]; panelNames: string[];  // level: liczba (1 live · 2 section · 3 module menu · 25 settings …)
  panelSensors: (string | string[] | null)[]; slots: DisplayStateSlot[]; availableProfiles: string[]; availableConfigs: string[];
  // Konsola (R41, opcjonalne — starsze firmware ich nie wysyła)
  mode?: 'console' | string; view?: ConsoleView | string; verdict?: DisplayStateVerdict;
  takeover?: DisplayStateTakeover | null; night?: boolean; cycleOrder?: number[]; moduleRegistry?: DisplayStateModule[];
}
export interface CarDisplayStateEvent { carKey: string; state: DisplayState; at: number }
```
Test (`display-state.types.spec.ts`): `CommsService` z `Test.createTestingModule` i mockami (`PrismaService: {}`, `BrokerService: { publish: jest.fn(), subscribe: jest.fn() }`, `RealtimeGateway: { emitCarDisplayState: jest.fn() }`); payload `{ state: <pełny DisplayState z polami Konsoli: mode 'console', view 'pit', verdict {level:'warn', text:'…'}, takeover {…state:'pending'}, night true, cycleOrder [1..7], moduleRegistry [{id:1,name:'nadzor',styles:2}], slots[0].config.style 2>, ts: 123 }` → `emitCarDisplayState` wywołane raz z `{ carKey: 'car-95', state: <ten sam obiekt, toBe — referencja, nie kopia>, at: 123 }`; drugi test: `payload.state` brak/nie-obiekt → brak wywołania.

- [ ] **Step 1: RED** — napisać oba testy, `npm test` → fail (brak modułu typów / zły import).
- [ ] **Step 2: GREEN** — utworzyć typy, otypować `handleDisplayState` i `emitCarDisplayState` (bez zmiany zachowania), `npm test` → pass.
- [ ] **Step 3: build + commit** — `npm run build`; commit `"comms: DisplayState type for the console dash snapshot (R46) + pass-through test"`.

---

### Task 3: DTO + serwis + endpointy pięciu komend Konsoli (R47) — TDD

**Files:**
- Modify: `src/comms/comms.dto.ts`, `src/comms/comms.service.ts`, `src/comms/comms.controller.ts`, `src/comms/comms.dto.spec.ts`
- Create: `src/comms/comms.service.spec.ts`

**Interfaces:**
```ts
// comms.dto.ts
export class SetViewDto { @IsIn(CONSOLE_VIEWS as unknown as string[]) view!: ConsoleView }
export class TireTargetsDto { @IsOptional() @IsNumber() @Min(0.5) @Max(5) fl?: number; /* fr, rl, rr tak samo */ }
export class FuelPerLapDto { @IsNumber() @Min(0) @Max(100) pct!: number }
export class PitTargetDto { @IsNumber() @Min(0) @Max(3600) seconds!: number }
export class NightDto { @IsBoolean() night!: boolean }
// comms.service.ts
type ConsoleEcho = { view?: ConsoleView; tireTargets?: Partial<Record<'fl'|'fr'|'rl'|'rr', number>>; fuelPerLapPct?: number; pitTargetSecs?: number; night?: boolean; at: number }
private consoleEcho = new Map<string, ConsoleEcho>();
private async publishConsoleCommand(carKey: string, type: 'view'|'tire_targets'|'fuel_per_lap'|'pit_target'|'night', body: Record<string, unknown>): Promise<string> // lookup car → NotFoundException(`Unknown car ${carKey}`); id = randomUUID(); broker.publish(`electra/racing/${carKey}/command`, { id, type, body, at: new Date() }); return id
async setView(carKey, view): Promise<{ delivered: true; view; id }>
async setTireTargets(carKey, t: TireTargetsDto): Promise<{ delivered: true; tireTargets; id }>   // body = tylko obecne klucze; pusty obiekt → BadRequestException('at least one of fl, fr, rl, rr')
async setFuelPerLap(carKey, pct): Promise<{ delivered: true; pct; id }>
async setPitTarget(carKey, seconds): Promise<{ delivered: true; seconds; id }>
async setNight(carKey, night): Promise<{ delivered: true; night; id }>
// dashState(carKey) → dotychczasowe pola + `console: ConsoleEcho | null` (scalane: kolejne set* nadpisują tylko swoje pole, `tireTargets` scalane per klucz)
// comms.controller.ts (CarCommandController)
@Post('view') view(@Param('carKey') carKey, @Body() dto: SetViewDto)
@Post('tire-targets') tireTargets(…TireTargetsDto)   @Post('fuel-per-lap') fuelPerLap(…FuelPerLapDto)
@Post('pit-target') pitTarget(…PitTargetDto)         @Post('night') night(…NightDto)
```
Testy `comms.service.spec.ts` (mocki jak w Task 2; `PrismaService.car.findUnique` → `jest.fn()` zwracające `{ id: 'c1', key: 'car-95' }` lub `null`; `Logger.overrideLogger(false)`): (1) `setView('car-95','pit')` → `broker.publish` raz z topic `electra/racing/car-95/command` i payload `expect.objectContaining({ type: 'view', body: { view: 'pit' }, id: expect.any(String), at: expect.any(Date) })`, wynik `{ delivered: true, view: 'pit', id }` z tym samym `id` co w payloadzie; (2) `setTireTargets('car-95', { fl: 2.1, rr: 2.0 })` → body dokładnie `{ fl: 2.1, rr: 2.0 }` (bez `fr`/`rl`); `{}` → `BadRequestException`, brak publish; (3) `setFuelPerLap` → `body {pct: 3.2}`; `setPitTarget` → `body {seconds: 80}`; `setNight` → `body {night: true}`; (4) nieznane auto → `NotFoundException`, brak publish; (5) echo: po `setTireTargets({fl:2.1})`, `setTireTargets({rr:2.0})`, `setNight(true)` `dashState('car-95').console` = `{ tireTargets: {fl:2.1, rr:2.0}, night: true, at: expect.any(Number) }` (dashState — `prisma.car.findUnique` mock z `select` zwraca `{targetLapMs:null,gapMs:null,bestLapMs:null,stintStartedAt:null}`, `prisma.session.findFirst` → `null`); auto bez echa → `console: null`.
Testy `comms.dto.spec.ts` (`plainToInstance` + `validate`): `SetViewDto` `view:'diag'` ok, `'menu'` błąd; `TireTargetsDto` `{fl: 2.1}` ok, `{fl: 9}` błąd `max`, `{fl: '2.1'}` błąd (bez `transform` — string nie jest liczbą; jeśli `ValidationPipe` w `main.ts` ma `transform: true` i `enableImplicitConversion`, dostosować test do faktycznej konfiguracji i zapisać w raporcie); `FuelPerLapDto` `{pct: 101}` błąd; `PitTargetDto` `{seconds: -1}` błąd; `NightDto` `{night: 'yes'}` błąd.

- [ ] **Step 1: RED** — DTO + testy DTO i serwisu; `npm test` → fail na brakujących metodach/klasach.
- [ ] **Step 2: GREEN** — DTO, `publishConsoleCommand`, pięć metod, echo, `dashState.console`, endpointy; `npm test` → pass, output czysty.
- [ ] **Step 3: Swagger/doc** — komentarze JSDoc nad endpointami w stylu istniejących (`/** … */`), krótkie; brak nowych dekoratorów Swaggera poza tym, co robi reszta pliku.
- [ ] **Step 4: build + commit** — `npm run build`; commit `"comms: console commands view/tire-targets/fuel-per-lap/pit-target/night → car (R47)"`.

---

### Task 4: Weryfikacja końcowa i dokumentacja

**Files:**
- Modify: `CLAUDE.md` (sekcja „Comms → car: console commands” — pięć endpointów, kształt MQTT, `dash-state.console`), `README` jeśli istnieje (brak → pominąć)

- [ ] **Step 1:** `npm test` (wszystkie spec), `npm run build`; `ls dist/comms` — bez `*.spec.js`; `git status` czysty poza `.env`.
- [ ] **Step 2:** smoke bez brokera — `node -e "require('./dist/comms/comms.dto')"` ładuje się (dekoratory skompilowane); w raporcie: lista endpointów z przykładowym `curl` (nie wykonywać przeciw produkcji).
- [ ] **Step 3:** commit `"docs: console commands and DisplayState contract in CLAUDE.md"`.

---

## Verification (cały plan)

1. `npm test` — wszystkie spec zielone, bez ostrzeżeń.
2. `npm run build` — zielony; `dist/` bez plików spec.
3. Kontrakt z autem: dla każdej z pięciu komend ciało JSON w teście serwisu odpowiada gałęzi w `~/dashboard_app/backend/commands.py::route_extra_command` (obiektowe ciała `{view}`, `{fl,fr,rl,rr}`, `{pct}`, `{seconds}`, `{night}` — wszystkie akceptowane przez auto; test pytest `tests/test_commands.py` po stronie auta już to pokrywa).
4. Wdrożenie na serwer: poza planem (decyzja użytkownika; `docker compose build api && docker compose up -d api` na hoście).
