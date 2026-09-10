# Manage → Sessions w nowym stylu (projekt A) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Przebudować okno **Manage → Sessions** w pit-wallu na zatwierdzony projekt A (artefakt „Sessions Log Book"): tabela z kolumnami zamiast kart, licznik statusów **będący** filtrem, jedna linia bazowa w wierszu (plakietka w slocie o stałej szerokości na lewo od nazwy), akcja **Open** zawsze widoczna a reszta pod menu „⋯", oraz **potwierdzenie archiwizacji z manifestem** (zawsze, także dla sesji bez danych). Nowy język wizualny jest **ograniczony do tego okna** — reszta aplikacji zostaje bez zmian; jeśli się obroni, przeniesiemy go dalej osobnym planem.

**Architecture:** Nowy arkusz `src/modes/manage/sessions.css` (importowany z `SessionsTool.tsx`), wszystkie reguły zagnieżdżone pod klasą `.sx` — dokładnie tak, jak `console.css` żyje pod `.console-mirror`, więc nic nie wycieka do pozostałych narzędzi. Tokeny i kroje deklarowane w `.sx`, nie w `:root`. `SessionsTool.tsx` przestaje używać `Card`/`Btn`/`Select` z `@/components/ui` (mają uppercase i skew-taby starego języka) i renderuje własną ramkę; logika danych (grupowanie scalonych sesji, filtr, sort, merge, archiwum, restore, create, rename) **zostaje bez zmian merytorycznych** — zmienia się warstwa prezentacji i sposób wywołania akcji. Kroje Barlow dochodzą do importu Google Fonts w `src/index.css` (globalny import, użycie tylko w `.sx`).

**Tech Stack:** React 18 + Vite + TS strict, Tailwind (tu użyty minimalnie — layout okna idzie z `sessions.css`), vitest + jsdom + @testing-library, repo `~/electra-racing-frontend`, gałąź `production`, Node 20 (`~/.local/opt/node/bin`).

## Spec — język wizualny (projekt A)

**Tokeny** (w `.sx`): `--panel #141922`, `--panel-2 #0E1219`, `--raised #1B222D`, `--bone #EDF1F5`, `--slate #7C8D9C`, `--slate-hi #9BAAB7`, `--electra: rgb(var(--accent))` (#0084C6, z `index.css`), `--electra-hi #41A9E0`, `--amber #FFA51F`, `--rule rgba(237,241,245,.10)`, `--rule-hi rgba(237,241,245,.20)`.
**Kroje**: tekst `"Barlow Semi Condensed"`, dane/liczby `"Barlow Condensed"` (`--sx-txt`, `--sx-num`); cyfry zawsze `font-variant-numeric: tabular-nums`. **Nigdzie w tym oknie nie ma wersalików** (to zerwanie ze starym `uppercase tracking-wider`).

- S1. **Ramka**: `background: var(--panel)`, `1px solid var(--rule-hi)`, `border-radius: 10px`, `overflow: hidden`, `box-shadow: inset 0 1px 0 rgba(237,241,245,.06)` (hairline światła na górnej krawędzi). Ramka zastępuje `Card` — własny pasek narzędzi jest jej nagłówkiem.
- S2. **Pasek (bench)**: `padding: 15px 18px`, `border-bottom: 1px solid var(--rule)`, `flex`, `gap: 14px`, `flex-wrap`. Kolejność: filtry → rozpychacz → szukajka (`min-width: 220px`) → sort → `New session` (przycisk primary: tło `--electra`, tekst `#F2F9FF`, `border-radius: 6px`, `padding: 8px 15px`, Barlow Condensed 600 14.5px).
- S3. **Licznik jest filtrem**: `role="tablist"` w pudełku `background: var(--panel-2); border: 1px solid var(--rule-hi); border-radius: 7px; padding: 2px`. Zakładki: `All 11`, `Recording 1`, `Finished 9`, `Planned 1` — etykieta `--sx-txt` 14.5px/500 `--slate-hi`, liczba `--sx-num` 600 16px; aktywna: `background: var(--raised)`, tekst `--bone`, liczba `--electra-hi`, `aria-selected="true"`. „Recording" ma przed etykietą pulsującą kropkę 6px `--amber` (animacja wyłączona przy `prefers-reduced-motion`). Zakładka ustawia `statusFilter`; stary `<Select>` statusu znika. Sort zostaje selectem.
- S4. **Siatka**: `grid-template-columns: 3px 26px minmax(240px,1fr) 168px 150px 66px 104px 92px 124px`, `gap: 0 16px`, `padding-right: 18px`. Nagłówek kolumn: tło `--panel-2`, `border-bottom: 1px solid var(--rule-hi)`, etykiety `--sx-num` 12px/500 `--slate-hi`: (pusto)(pusto) `Session`, `Track`, `Date`, `Laps`, `Samples`, `Duration`, (pusto); trzy liczbowe wyrównane do prawej.
- S5. **Wiersz**: `border-bottom: 1px solid var(--rule)`, hover `background: var(--raised)`, zaznaczony `background: rgba(0,132,198,.10)` i szyna `--electra`. Pierwsza kolumna (3px) to **szyna** `align-self: stretch`, domyślnie `--rule-hi`; `planned` — pionowy szlaczek (`repeating-linear-gradient(180deg, var(--rule-hi) 0 4px, transparent 4px 10px)`); `live` — `--amber` z `box-shadow: 0 0 14px rgba(255,165,31,.55)`, a cały wiersz dostaje `linear-gradient(90deg, rgba(255,165,31,.09), rgba(255,165,31,.02) 42%, transparent 68%)`, nazwę i liczby w `#FFF3DE`, a czas trwania w `--amber`.
- S6. **Tożsamość (jedna linia bazowa)**: `.ident { display:flex; align-items:center; gap:10px; padding:15px 0 16px }`; `.slot` o **stałej szerokości 92px** trzyma plakietkę (albo nic), więc każda nazwa startuje z tego samego x. Nazwa: `--sx-txt` 17px/600, `text-overflow: ellipsis`. Plakietki (`--sx-num` 11px/600, `padding:1px 7px`, `radius:3px`, `border:1px solid var(--rule-hi)`, kolor `--slate-hi`): `Recording` (obwódka i tekst `--amber` + pulsująca kropka), `Combined` (obwódka `rgba(65,169,224,.5)`, tekst `--electra-hi`), `From a sheet` (sesja z okrążeniami bez telemetrii), `Planned`.
- S7. **Track / Date**: kolumna toru — nazwa toru `--sx-txt` 15.5px/500 `--bone`, pod nią auto `--sx-num` 13px `--slate-hi`. Kolumna daty — data `--sx-num` 600 17px `--bone` (`3 Sep 2026`, dla sesji z dziś `Today`), pod nią druga linia 13px `--slate-hi`: `10:06 → 15:31` gdy są `startedAt`/`endedAt`, `started 14:17` dla nagrywanej, `imported laps` gdy są okrążenia bez próbek, `not started` dla zaplanowanej.
- S8. **Liczby**: `--sx-num` 600, `tabular-nums`, do prawej. `Laps` 22px, `Samples`/`Duration` 20px. Wartość zerowa/nieznana renderuje się jako `—` w `--slate` i wadze 400. Próbki formatowane `toLocaleString('en-US')` — czyli `68,680`, spójnie z resztą pit-wallu (makieta miała wąską spację; wygrywa spójność aplikacji). Czas przez istniejące `raceClock`.
- S9. **Akcje**: `Open` **zawsze widoczne** (przycisk z obwódką `--rule-hi`, `padding: 5px 12px`, hover obwódka `--electra`), obok kwadratowy przycisk „⋯" (28px, `aria-haspopup="menu"`, `aria-expanded`) otwierający menu (`background: var(--raised)`, `min-width: 170px`, `border-radius: 7px`, cień; pozycje 14.5px `--sx-txt`). Zawartość menu zależy od sesji: `Replay` (gdy `telemetrySamples > 0`), `Align laps` (gdy są okrążenia), `Rename`, `Finish recording` (gdy `status === 'live'`), `Archive` (gdy nie `live`). Menu zamyka klik poza nim i `Escape`; jednocześnie otwarte jest najwyżej jedno. **Nic nie chowa się już za hoverem.**
- S10. **Sesje scalone**: pod wierszem rodzica blok `--panel-2` z linią `Merged from N sessions` (`--sx-num` 12px `--slate-hi`), a w nim wiersze składowe: mniejsza nazwa (15px/500 `--slate-hi`), liczby 17px, zamiast szyny wcięta pionowa linia `border-left: 1px solid var(--rule-hi); margin-left: 44px`.
- S11. **Taca scalania** (gdy zaznaczone ≥2): pasek na dole ramki, `background: rgba(0,132,198,.08)`, `border-top: 1px solid var(--electra)`; nagłówek `Merge N sessions into a new one`, zdanie wyjaśniające, powód blokady w `--amber` gdy `mergeReason`, pole nazwy, `Merge N`, `Clear`.
- S12. **Szuflada archiwum**: `<details>` na dole ramki; `summary` bez markera: `Archived` + liczba w ramce, `--slate-hi`, hover `--bone`. Wiersz archiwalny: nazwa (`--sx-txt` 15px `--bone`), auto/tor/`archived 3d ago` (`--sx-num` 14.5px `--slate-hi`), `Restore` po prawej.
- S13. **Potwierdzenie archiwizacji — zawsze**: modal (overlay `rgba(0,0,0,.7)`, panel 520px, `--panel`, `1px solid var(--rule-hi)`, radius 10px). Nadlinia `Archive` (`--electra-hi` 12.5px), nagłówek `Archive this session?` (`--sx-num` 27px/600), zdanie `It leaves the list and keeps everything. You can restore it from the archived drawer at any time.`, potem **manifest** `<dl>` z wierszami `Session`, `Track and car`, `Recorded`, `Laps`, `Sensor samples`, `Pit stops` (etykieta `--slate-hi`, wartość `--sx-num`/`tabular-nums`, wartości tekstowe krojem `--sx-txt`), a na końcu `Cancel` i `Archive session` (primary). Brak dopisku o tym, że „nic nie jest kasowane" ponad zdanie wyżej. Modal zamyka `Escape`, klik w tło i `Cancel`; `Archive session` wywołuje `Sessions.archive` i zamyka po sukcesie, a błąd pokazuje w modalu i zostawia go otwartym.
- S14. **Puste stany**: gdy nie ma żadnej sesji — `padding: 46px 24px 50px`, wyśrodkowane: nagłówek `No sessions yet` (`--sx-num` 22px/600), zdanie `Record one in Race day, import a timing sheet, or plan one here.`, przycisk `New session`. Gdy filtr/szukajka nic nie zwraca — nagłówek `No sessions match`, zdanie z podpowiedzią i przycisk `Show all sessions` czyszczący filtr i szukajkę.
- S15. **Zmiana nazwy w wierszu**: nazwa zamienia się w `input` (`--sx-txt` 16px/600) plus `Save`/`Cancel`; `Enter` zapisuje, `Escape` anuluje; slot plakietki zostaje pusty, żeby wiersz nie skakał.
- S16. **Responsywność**: poniżej `1180px` znika kolumna `Samples`, poniżej `980px` także `Duration` i druga linia w kolumnie toru (siatka bez tych kolumn). Poziomy pasek przewijania nigdy nie pojawia się na stronie.
- S17. **Dostępność**: kontrast tekstu ≥ 4.5:1 na `--panel` (dlatego `--slate` to `#7C8D9C`, nie `#6B7C8B` — próg liczony na tle hoveru `--raised`, nie tylko na `--panel` — ta barwa niesie tylko myślniki `—` i placeholdery, ale i tak ma przechodzić próg); `:focus-visible` = `2px solid var(--electra-hi)` z `outline-offset: 2px` na każdym elemencie interaktywnym (`.sx` nadpisuje globalną regułę tylko kolorem); checkbox to `role="checkbox"` z `aria-checked`, obsługą `Enter`/`Space` i `aria-disabled` dla sesji nagrywanej; modal ma `role="dialog"`, `aria-modal`, `aria-labelledby` i pierwszy focus na `Cancel`.

## Global Constraints
- Commity prosto na `production`; trailer dokładnie:
  ```
  Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```
- `export PATH=$HOME/.local/opt/node/bin:$PATH`; `npm test` (vitest, czysty output) i `npm run build` muszą przechodzić po każdym zadaniu. Zero `any`, zero `dangerouslySetInnerHTML`. Copy UI po angielsku, **bez wersalików**.
- Nie zmieniać backendu, `src/lib/api.ts` ani kontraktów; nie ruszać innych narzędzi w `src/modes/manage/`.
- Nie zmieniać globalnego wyglądu aplikacji: jedyna zmiana poza plikami Sessions to dopisanie rodzin Barlow do istniejącego `@import url(...)` w `src/index.css`.
- Zachować dotychczasowe zachowanie danych: grupowanie składowych sesji, blokada scalania sesji z różnych torów/aut i nagrywanej, `Sessions.finish/merge/archive/restore/updateSettings/create`, nawigacja `openIn` do `/analytics?tool=…&session=…`.

## File Structure
| plik | odpowiedzialność |
|---|---|
| `src/modes/manage/sessions.css` | cały język wizualny okna, wszystko pod `.sx` |
| `src/modes/manage/SessionsTool.tsx` | przebudowana prezentacja + menu wiersza + modal archiwizacji |
| `src/modes/manage/SessionsTool.test.tsx` | testy jsdom (nowy plik) |
| `src/index.css` | dopisanie `Barlow Semi Condensed` (400;500;600) i `Barlow Condensed` (500;600;700) do importu fontów |

---

### Task 1: arkusz `.sx` + przebudowa listy

**Files:** Create `src/modes/manage/sessions.css`, `src/modes/manage/SessionsTool.test.tsx`; Modify `src/modes/manage/SessionsTool.tsx`, `src/index.css`.

Zakres: S1–S12, S15, S16, S17 (bez modala archiwizacji — Task 2). Stary `Card`, `Btn`, `Select`, `Empty` znikają z tego pliku (`Input`/`Select` można zostawić tylko jeśli wyglądem pasują — domyślnie własne pola w `.sx`). `renderRow` przechodzi na siatkę z S4; `Stat`, `STATUS_META` i stare ikony do wyrzucenia albo przepisania pod nowe plakietki. Menu wiersza jako lokalny komponent `RowMenu` (stan otwarcia trzymany w `SessionsTool` przez `openMenuId`, żeby jednocześnie było otwarte tylko jedno).

Testy (`// @vitest-environment jsdom`, `@/lib/api` zamockowane): (1) filtry pokazują liczby `All/Recording/Finished/Planned` policzone z danych, a klik w `Planned` zostawia w liście tylko sesję zaplanowaną; (2) wiersz nagrywanej sesji ma wyłączony checkbox (`aria-disabled="true"`) i klik w niego nic nie zaznacza; (3) `Open` jest w DOM dla każdego wiersza bez żadnego hovera, a `Rename`/`Archive` dopiero po kliknięciu „⋯" (`aria-expanded` przechodzi na `true`); (4) sesja scalona renderuje swoje składowe w bloku `Merged from 2 sessions`, a te składowe nie są wierszami najwyższego poziomu; (5) `Rename` zamienia nazwę na pole, `Enter` woła `Sessions.updateSettings` z nową nazwą.

- [ ] **Step 1:** `sessions.css` (S1–S12, S16, S17) + Barlow w `src/index.css`.
- [ ] **Step 2 (TDD):** testy z listy wyżej → przebudowa `SessionsTool.tsx` → zielone.
- [ ] **Step 3:** `npm test`, `npm run build`, commit `"manage: rebuild the Sessions window on the new visual language (tally filters, one baseline, visible actions)"`.

---

### Task 2: potwierdzenie archiwizacji, puste stany, żywy zegar

**Files:** Modify `src/modes/manage/SessionsTool.tsx`, `sessions.css`, `SessionsTool.test.tsx`.

Zakres: S13, S14 oraz odświeżanie czasu trwania nagrywanej sesji (`setInterval` 1 s, tylko gdy w liście jest sesja `live`, sprzątany w `useEffect`; przy `prefers-reduced-motion` zegar nadal tyka — wyłączone są tylko pulsujące kropki). Modal scalania przechodzi na ten sam styl co modal archiwizacji (wspólny lokalny komponent `Dialog`; bez wersalików, `Merge sessions` jako nadlinia).

Testy (dopisać): (6) `Archive` z menu otwiera dialog z nazwą sesji i wartościami `130` / `68,680` / `4` w manifeście, `Sessions.archive` **nie** jest wołane przed potwierdzeniem; (7) `Archive session` woła `Sessions.archive(id)` i zamyka dialog; (8) odrzucenie z serwera zostawia dialog otwarty z komunikatem błędu; (9) pusta lista pokazuje `No sessions yet`, a filtr bez trafień `No sessions match` z przyciskiem czyszczącym filtr.

- [ ] **Step 1 (TDD):** testy 6–9 → `Dialog` + manifest + puste stany.
- [ ] **Step 2:** żywy zegar dla sesji nagrywanej.
- [ ] **Step 3:** `npm test`, `npm run build`, commit `"manage: always confirm archiving with a manifest, restyle empty states, live duration in the Sessions list"`.

## Verification
1. `npm test` i `npm run build` zielone w obu zadaniach.
2. Wizualnie po wdrożeniu (Manage → Sessions): wiersze na jednej linii bazowej, `Open` widoczne bez hovera, filtr-licznik przełącza listę, nagrywana sesja świeci bursztynową szyną i tyka, archiwizacja pyta manifestem, szuflada archiwum przywraca.
3. Reszta aplikacji wygląda dokładnie jak dotąd (Race, Analytics, pozostałe narzędzia Manage) — nowy język nie wyciekł poza `.sx`.
