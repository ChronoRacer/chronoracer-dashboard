# Lap compare na osi dystansu — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** *Analytics → Lap compare* ma odpowiadać na pytanie „gdzie straciłem czas", a nie tylko rysować dwie krzywe. Oś pozioma przestaje być czasem od przecięcia linii i staje się **dystansem wokół toru** liczonym z całki prędkości, nad wykresem kanału pojawia się **pas różnicy czasu** między okrążeniem odniesienia a porównywanym, zakręty są wykrywane i podpisywane, kursor czyta obie krzywe naraz, a pod wykresem trzy kafle nazywają odcinki, na których różnica narosła najbardziej. Dochodzi świadome dociąganie **pełnej rozdzielczości** dla wybranych okrążeń.

**Design (wiążący):** `docs/design/lap-compare-mockup.html` — interaktywna makieta zatwierdzona przez użytkownika 2026-09-11. Artefakt: https://claude.ai/code/artifact/4d0105ec-f804-41b6-8bda-8f43eed6143d

**Dlaczego oś dystansu:** dwa okrążenia o różnych czasach rozjeżdżają się na osi czasu z każdą sekundą — w połowie okrążenia porównuje się zakręt jednego z prostą drugiego. Prędkość jest w każdej próbce, więc dystans da się policzyć teraz; z GPS-em 25 Hz z RaceBoxa będzie dokładniejszy, ale kontrakt się nie zmieni.

**Architecture:** Cała matematyka ląduje w nowym, czystym module `src/modes/analytics/lapCompare.ts` (bez Reacta, bez DOM, w całości pokryta vitestem): całkowanie dystansu, wspólna siatka dystansu, różnica czasu, wykrywanie zakrętów, podsumowanie odcinkowe. Rysowanie przenosi się z SVG na `<canvas>` w nowym `LapDeltaChart.tsx` (dwa panele w jednym płótnie: delta u góry, kanał pod spodem, wspólna oś X), bo przy pełnej rozdzielczości idzie ~2000 punktów na okrążenie i ścieżka SVG przestaje być tania. `CompareTool.tsx` zostaje kontenerem: wybór okrążeń, kanał, pobieranie danych, stan kursora.

**Tech Stack:** React 18 + Vite + TS strict, vitest/jsdom, repo `~/electra-racing-frontend`, gałąź `production`, Node 20 (`~/.local/opt/node/bin`).

## Spec

- R1. **Dystans z prędkości.** `distanceSeries(samples)` całkuje trapezami `speedKmh` po znacznikach czasu próbek: `d(i) = d(i-1) + (v(i-1)+v(i))/2 * dt`, `v` w m/s, `d` w metrach, `d(0) = 0`. Zwraca `{ t: number; d: number; i: number }[]` (t = ms od początku okrążenia, i = indeks próbki źródłowej). Próbki bez `speedKmh` są pomijane przy całkowaniu, ale nie przerywają serii.
- R2. **Wspólna siatka.** `alignByDistance(ref, cmp, points = 600)` buduje siatkę `0..min(lapLength)` i interpoluje liniowo obie serie do tych samych punktów. Długość okrążenia to dystans ostatniej próbki okrążenia odniesienia; gdy okrążenia różnią się długością o więcej niż 3%, funkcja zwraca ostrzeżenie w wyniku (`lengthMismatchPct`), a UI pokazuje je jako zdanie pod wykresem — to sygnał, że jedno z okrążeń miało objazd albo ucięty pomiar.
- R3. **Różnica czasu.** `deltaSeries(refAligned, cmpAligned)` → `{ d, dt }[]`, gdzie `dt = t_cmp(d) − t_ref(d)` w sekundach. Na końcu siatki `dt` musi równać się różnicy czasów okrążeń z dokładnością 50 ms — **test to sprawdza**.
- R4. **Zakręty.** `findCorners(refAligned, { minGapM = 120, maxSpeedFrac = 0.75 })` → `{ d, v, index }[]`: lokalne minima prędkości poniżej `maxSpeedFrac × max(v)`, oddalone od siebie o co najmniej `minGapM`. Numeracja `T1..Tn` po dystansie rosnąco — to jedyne numerowanie w tym oknie i wolno je stosować, bo zakręty naprawdę są sekwencją.
- R5. **Podsumowanie odcinkowe.** `segmentDeltas(delta, corners)` → dla każdego odcinka (od poprzedniego zakrętu do bieżącego) przyrost `dt` na tym odcinku. UI pokazuje trzy odcinki o największym `|przyrost|` plus kafel „całe okrążenie" z sumą i oboma czasami. Suma przyrostów wszystkich odcinków (z domknięciem do mety) równa się delcie końcowej — **test**.
- R6. **Odniesienie i porównanie.** Pierwsze zaznaczone okrążenie jest odniesieniem (linia kość), drugie porównaniem (linia Electra). Pas delty i kafle pokazują się **tylko przy dokładnie dwóch zaznaczonych** okrążeniach; przy większej liczbie wykres kanału zostaje wielokrzywkowy, a nad nim zdanie: `Delta i podsumowanie wymagają dokładnie dwóch okrążeń.` Zaznaczenie jednego okrążenia rysuje samą krzywą kanału.
- R7. **Pełna rozdzielczość na żądanie.** Dziś `Telemetry.series(sessionId, 4000)` decymuje całą sesję (co N-tą próbkę, `N = ceil(total/4000)`). Gdy zaznaczone jest od 1 do 4 okrążeń, przycisk `Wczytaj te okrążenia w pełnej rozdzielczości` pobiera `Telemetry.series(sid, 4000, lapStart, lapEnd)` **per okrążenie** — okrążenie ma ~500 próbek, więc mieści się w budżecie bez decymacji — i podmienia dane tych okrążeń. Pasek nad wykresem mówi stan wprost: `N z M próbek tych okrążeń — co K.` albo `pełna rozdzielczość`. Przy więcej niż 4 zaznaczonych przycisk jest nieaktywny z wyjaśnieniem. Licznik per kanał (punkty z wartością dla wybranego kanału) już istnieje w `CompareTool` po commicie `784d88c` — zachować.
- R8. **Kursor.** Ruch myszą nad płótnem rysuje pionową linię i panel odczytu: dystans w metrach, najbliższy zakręt (`T7`) albo `prosta` gdy dalej niż 160 m, wartość kanału dla każdego zaznaczonego okrążenia i różnica czasu w tym punkcie (bursztyn = wolniej, Electra = szybciej). Opuszczenie płótna chowa jedno i drugie. Klawiatura: `←`/`→` przesuwają kursor o 1% okrążenia, `Home`/`End` na początek i koniec, gdy płótno ma focus.
- R9. **Rysowanie.** `<canvas>` skalowane przez `devicePixelRatio`, przerysowywane przez `ResizeObserver`. Górny panel: pas delty 128 px z wypełnieniem nad i pod zerem (bursztyn / Electra), linią i trzema poziomami siatki. Dolny: kanał z czterema poziomami siatki, etykietami wartości po lewej, `0 m` i długością okrążenia po bokach, pionowymi kreskami zakrętów i podpisami `T1..Tn` pod osią. Podpisy zakrętów rzedną, gdy dwa wypadają bliżej niż 28 px.
- R10. **Sesja bez prędkości** (import z arkusza, brak `speedKmh`): dystansu nie da się policzyć, więc wykres wraca na oś czasu i pokazuje zdanie `Brak prędkości w tej sesji — oś pozostaje czasem od przecięcia linii.` Nic się nie wywraca, delta jest ukryta.
- R11. **Język wizualny.** To okno idzie w stylu A (Barlow Semi Condensed + Barlow Condensed, paleta z `sessions.css`), tak jak Manage → Sessions — bez wersalików. Kolory: odniesienie `--bone`, porównanie `--electra-hi`, strata `--amber`, zysk `--electra-hi`, najszybsze okrążenie na liście fioletem (`--purple`, konwencja motorsportu, już w aplikacji).

## Global Constraints
- Commity prosto na `production`; trailer dokładnie:
  ```
  Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```
- `export PATH=$HOME/.local/opt/node/bin:$PATH`; `npm test` i `npm run build` zielone po każdym zadaniu. Zero `any`. Copy UI po polsku w tym oknie (reszta aplikacji jest po angielsku — to świadoma niespójność do rozstrzygnięcia osobno; **do czasu decyzji trzymać angielski**, tak jak w pozostałych narzędziach Analytics).
- Backendu nie ruszamy: `/telemetry/session/:id/series` z `from`/`to` i `/series/count` już istnieją i wystarczą.
- Nie zmieniać `ReplayTool` ani `AlignTool`; `seriesUtils.ts` współdzielone — zmiany tam muszą przejść testami obu narzędzi.

## File Structure
| plik | odpowiedzialność |
|---|---|
| `src/modes/analytics/lapCompare.ts` + `.test.ts` | `distanceSeries`, `alignByDistance`, `deltaSeries`, `findCorners`, `segmentDeltas` — czysta matematyka |
| `src/modes/analytics/LapDeltaChart.tsx` + `.test.tsx` | płótno (delta + kanał), kursor, klawiatura |
| `src/modes/analytics/CompareTool.tsx` | wybór okrążeń i kanału, pobieranie, pełna rozdzielczość, kafle podsumowania |

---

### Task 1: czysta matematyka porównania okrążeń

**Files:** Create `src/modes/analytics/lapCompare.ts`, `lapCompare.test.ts`.

Zakres: R1–R5. TDD: najpierw testy na syntetycznym profilu okrążenia (prosta–zakręt–prosta, znana długość i czas), potem implementacja. Testy obowiązkowe: dystans rośnie monotonicznie i zgadza się z całką analityczną dla stałej prędkości; brakujące `speedKmh` nie przerywa serii; `deltaSeries` kończy się różnicą czasów okrążeń (±50 ms); `findCorners` na profilu z trzema minimami znajduje trzy i numeruje po dystansie; dwa minima bliżej niż `minGapM` dają jeden zakręt; suma `segmentDeltas` równa się delcie końcowej; okrążenia różniące się długością o 5% zwracają `lengthMismatchPct`.

- [ ] **Step 1 (TDD):** testy → implementacja → zielone. **Step 2:** `npm test`, commit `"analytics: lap-compare maths — distance from speed, delta, corners, segment deltas"`.

---

### Task 2: płótno delty i kanału

**Files:** Create `src/modes/analytics/LapDeltaChart.tsx`, `LapDeltaChart.test.tsx`.

Zakres: R8, R9, R11. Komponent dostaje gotowe serie z Taska 1 i nic sam nie liczy poza skalowaniem do pikseli. Testy jsdom: płótno dostaje `role="img"` z `aria-label` opisującym, co jest na wykresie; ruch myszą ustawia odczyt (asercja na tekście panelu, nie na pikselach); `←`/`→` przesuwają kursor; `ResizeObserver` przerysowuje bez wycieku (cleanup na unmount). Rysowanie 2D testujemy przez wywołania kontekstu (mock `getContext('2d')`), nie przez porównywanie obrazów.

- [ ] **Step 1 (TDD):** testy → komponent. **Step 2:** `npm test`, `npm run build`, commit `"analytics: canvas chart with the delta strip, corner markers and a shared cursor"`.

---

### Task 3: przebudowa `CompareTool`

**Files:** Modify `src/modes/analytics/CompareTool.tsx`; touch `seriesUtils.ts` tylko jeśli konieczne.

Zakres: R6, R7, R10, R11 — spięcie całości i układ z makiety: lista okrążeń po lewej (numer, czas, pasek długości czasu, plakietki „odn."/„porów.", najszybsze fioletem), pasek wierności danych z przyciskiem pełnej rozdzielczości, płótno, kafle podsumowania pod wykresem. Testy: dwa zaznaczone okrążenia pokazują deltę i kafle; trzy — chowają deltę z wyjaśnieniem; sesja bez prędkości pokazuje zdanie o osi czasu i nie wywraca się; przycisk pełnej rozdzielczości woła `Telemetry.series` z oknem każdego zaznaczonego okrążenia i aktualizuje licznik; przy pięciu zaznaczonych jest nieaktywny.

- [ ] **Step 1 (TDD):** testy → przebudowa. **Step 2:** `npm test`, `npm run build`, commit `"analytics: rebuild Lap compare around distance, delta and full-resolution laps"`.

## Verification
1. `npm test` i `npm run build` zielone po każdym zadaniu.
2. Ręcznie po wdrożeniu, na sesji MOST 2026-09-03 (68 680 próbek, 130 okrążeń): wybór dwóch okrążeń rysuje deltę, która na mecie zgadza się z różnicą czasów z listy; `Wczytaj w pełnej rozdzielczości` zmienia licznik na pełny i zagęszcza krzywą; kursor pokazuje ten sam dystans dla obu okrążeń.
3. Sesja `MOST 2026` (162 okrążenia z arkusza, zero telemetrii) nie wywraca okna i tłumaczy, czego brakuje.
