# Discard guard — blokada kasowania sesji z danymi — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Jedyna ścieżka twardego kasowania sesji to *Stop recording → Discard* (`POST /api/cars/:carKey/record/discard` — kasuje sesję na żywo razem z telemetrią, okrążeniami, komunikacją i pit-stopami). Ma być niedostępna, gdy sesja ma **co najmniej 5 okrążeń** lub **co najmniej 20 minut zapisanych danych czujników**. Serwer odmawia (409), a pit-wall w ogóle nie pokazuje przycisku *Discard* i tłumaczy dlaczego (taką sesję można tylko zapisać; później zarchiwizować w Manage → Sessions — archiwizacja jest odwracalna i zostaje bez zmian).

**Architecture:** Backend: czysta reguła `discardBlockedReason({ laps, telemetryMinutes })` w `src/recording/discard-guard.ts` (progi jako stałe `MIN_LAPS_TO_KEEP = 5`, `MIN_TELEMETRY_MINUTES_TO_KEEP = 20`); `RecordingService.guardFor(sessionId)` liczy `laps` (`prisma.lap.count`) i `telemetryMinutes` = `(max(time) − min(time))/60000` z jednego `$queryRaw` (`SELECT MIN(time), MAX(time) FROM "Telemetry" WHERE "sessionId" = …`; 0 gdy brak próbek); `discard()` woła `guardFor` przed kasowaniem i rzuca `ConflictException(reason)`; `status()` (`GET /cars/:carKey/recording`) dokłada do zwracanej sesji pole `guard: { laps, telemetryMinutes, discardable, reason: string | null }` (addytywnie; `null` sesja bez zmian). Frontend: typ `Session.guard?`; `StopRecordingModal` dostaje `guard` z `useRace().session`; gdy `guard && !guard.discardable` → brak przycisku *Discard*, zamiast niego zdanie z powodem; gdy `guard` brak (stary backend) → jak dotąd. `discardRecording` w `RaceContext` przestaje połykać błąd — 409 z serwera trafia do modala jako komunikat.

**Tech Stack:** NestJS 10 + Prisma 5 + jest (backend `~/electra-racing-backend`, `production`); React 18 + vitest/jsdom (frontend `~/electra-racing-frontend`, `production`); Node 20 w `~/.local/opt/node/bin`.

**Spec (ten plik):**
- R1. Sesja jest *niekasowalna*, gdy `laps ≥ 5` **lub** `telemetryMinutes ≥ 20`. `telemetryMinutes` = rozpiętość czasu próbek sesji (nie liczba próbek).
- R2. `POST /cars/:carKey/record/discard` na sesji niekasowalnej → 409 z komunikatem `reason` w stylu `Session has 37 laps and 72 min of sensor data — it can only be saved.` (liczby aktualne; gdy tylko jeden warunek, zdanie wymienia tylko go). Nic nie jest kasowane. Gdy brak sesji na żywo → jak dotąd `{ discarded: false }`.
- R3. `GET /cars/:carKey/recording` → `Session & { guard }` dla sesji na żywo; `guard.discardable = !reason`.
- R4. Pit-wall: modal *Stop recording* bez przycisku *Discard* i z tekstem powodu, gdy `guard.discardable === false`; przy 409 (np. dane doszły między odświeżeniem a kliknięciem) modal pokazuje komunikat serwera i zostaje otwarty.
- R5. Archiwizacja (Manage → Sessions) bez zmian.

## Global Constraints
- Commity prosto na `production` w obu repo; trailer dokładnie:
  ```
  Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```
- `export PATH=$HOME/.local/opt/node/bin:$PATH`; backend `npm test` (jest, `Logger.overrideLogger(false)`) + `npm run build`; frontend `npm test` (vitest; komponenty `// @vitest-environment jsdom`) + `npm run build` raz.
- Zero zmian w `prisma/schema.prisma`; zero `any`; nie wdrażać.

## File Structure
| plik | odpowiedzialność |
|---|---|
| backend `src/recording/discard-guard.ts` + `.spec.ts` | `MIN_LAPS_TO_KEEP`, `MIN_TELEMETRY_MINUTES_TO_KEEP`, `discardBlockedReason({laps, telemetryMinutes}) → string \| null`, `buildGuard({laps, telemetryMinutes}) → { laps, telemetryMinutes, discardable, reason }` |
| backend `src/recording/recording.service.ts` + `recording.service.spec.ts` | `guardFor(sessionId)`, `status()` dokłada `guard`, `discard()` sprawdza guard → `ConflictException` |
| frontend `src/lib/api.ts` | `Session.guard?: { laps: number; telemetryMinutes: number; discardable: boolean; reason: string \| null }` |
| frontend `src/modes/race/RaceContext.tsx` | `discardRecording` rzuca dalej błąd serwera (nie `catch(() => {})`) |
| frontend `src/modes/race/PitWallHeader.tsx` + `PitWallHeader.test.tsx` | `StopRecordingModal` z prop `guard`; brak *Discard* + powód; obsługa błędu z `onDiscard` |

---

### Task 1 (backend): guard w `RecordingService`

**Files:** Create `src/recording/discard-guard.ts`, `discard-guard.spec.ts`, `recording.service.spec.ts`; Modify `src/recording/recording.service.ts`.

**Interfaces:**
```ts
export const MIN_LAPS_TO_KEEP = 5; export const MIN_TELEMETRY_MINUTES_TO_KEEP = 20;
export interface DiscardGuard { laps: number; telemetryMinutes: number; discardable: boolean; reason: string | null }
export function discardBlockedReason(m: { laps: number; telemetryMinutes: number }): string | null
export function buildGuard(m: { laps: number; telemetryMinutes: number }): DiscardGuard
// RecordingService
private async guardFor(sessionId: string): Promise<DiscardGuard>  // lap.count + $queryRaw MIN/MAX(time) → minutes (rounded to 1 decimal)
async status(carKey): Promise<(Session & { guard: DiscardGuard }) | null>
async discard(carKey): 409 ConflictException(reason) when !discardable (checked BEFORE any deleteMany)
```
Tests: `discard-guard.spec.ts` — (4 laps, 19.9 min) → null; (5, 0) → reason mentions laps only; (0, 20) → minutes only; (37, 72) → both; `buildGuard` shape. `recording.service.spec.ts` (mocks: `PrismaService` with `car.findUnique`, `session.findFirst`, `lap.count`, `$queryRaw`, `telemetry.deleteMany`, `session.delete`; `CommsService.onSessionEnded` mock; cache) — discard blocked → `ConflictException`, no deletes, `onSessionEnded` not called; discard allowed (2 laps, 5 min) → deletes as before; `status()` returns `guard` with computed numbers; no live session → `{discarded:false}` and no guard query.
- [ ] **Step 1 (TDD)** guard spec → impl. **Step 2 (TDD)** service spec → impl. **Step 3** `npm test`, `npm run build`, commit `"recording: refuse to discard a session with ≥5 laps or ≥20 min of telemetry; expose guard in recording status"`.

---

### Task 2 (frontend): modal bez *Discard* dla sesji z danymi

**Files:** Create `src/modes/race/PitWallHeader.test.tsx`; Modify `src/lib/api.ts`, `src/modes/race/RaceContext.tsx`, `src/modes/race/PitWallHeader.tsx`.

**Interfaces:** `StopRecordingModal({ defaultName, guard, onSave, onDiscard, onCancel })`; `onDiscard: () => Promise<void>` — modal łapie odrzucenie i pokazuje `error` (tekst z `Error.message`; `apiPost` rzuca z komunikatem serwera — sprawdzić jak `api()` formatuje błąd 409 i wyciągnąć `message`). Gdy `guard?.discardable === false`: zamiast przycisku *Discard* tekst `guard.reason` + `Archive it later from Manage › Sessions if you don't need it.` (styl: `text-xs uppercase tracking-wider text-slate-400`). Eksport `StopRecordingModal` do testu (named export).
Tests (jsdom): modal z `guard {discardable:false, reason:'…'}` → brak przycisku „Discard", widoczny powód; z `guard {discardable:true}` → przycisk jest; bez `guard` → przycisk jest; `onDiscard` odrzucony `new Error('Session has 5 laps…')` → tekst błędu widoczny, modal nadal otwarty.
- [ ] **Step 1 (TDD)** test → zmiany. **Step 2** `npm test`, `npm run build`, commit `"pit-wall: hide Discard for sessions with ≥5 laps or ≥20 min of data; surface server refusal"`.

---

## Verification
1. Oba repo: testy + build zielone.
2. Kontrakt: `guard` w odpowiedzi `GET /cars/:carKey/recording` ↔ `Session.guard` w `api.ts`; 409 body `message` ↔ tekst w modalu.
3. Ręcznie po wdrożeniu: nagrać > 5 okrążeń → Stop → brak *Discard*, powód widoczny; krótka sesja testowa → *Discard* działa jak dotąd.
