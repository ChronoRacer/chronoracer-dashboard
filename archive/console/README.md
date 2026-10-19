# Konsola — zarchiwizowany projekt zegarów

Drugi projekt dashu zegarów (wrzesień 2026, spec `SPEC.md` w tym katalogu):
pasek werdyktu, widoki Przegląd / Boks / Stint / Zjazd / Diagnostyka, 7 modułów slotów
w natywnym 425×334 ze stylami, menu modułu w trzech krokach, ekran przejęcia (Takeover).
Nigdy nie był wpięty do `frontend/DashWindow.qml`; w aucie działa `frontend/dash/DashView.qml`.
Leży tu na przyszłość: elementy będą przenoszone do działającego kodu po jednym.

| katalog | co |
|---|---|
| `qml/` | dawne `frontend/console/`: `Console.qml`, `views/`, `modules/`, komponenty, `dev/` (harnessy) |
| `tools/` | `render_console.py` (render QML do PNG) i `fake_backend.py` (udawane `dashboard`/`admin` ze scenariusza JSON) |
| `scenarios/` | scenariusze JSON dla `fake_backend.py` |
| `assets/` | `mx5_top.svg` dla modułu Opony |
| `SPEC.md` | specyfikacja wdrożenia z 2026-09-07 (dawne `docs/specs/2026-09-07-console-dash-design.md`) |
| `console-mockup.html` | makieta HTML, z której powstał projekt |

## Co trzeba wiedzieć, żeby coś stąd ożywić

- `Theme.qml` (kolory, fonty, wymiary) został w użyciu: jest w `frontend/menu/Theme.qml`,
  moduł QML `menu 1.0`. Pliki tutaj importują go jeszcze jako `console 1.0`.
- Moduły czytają czujniki **po kluczu** przez singleton `SensorFeed` (`dashboard.sensorValuesByKey()`,
  `thresholdFor(key)`, `channelStats`), nie po indeksie jak legacy.
- Rejestr modułów `backend/dash/modules.py` wskazywał tu kolumną `file`
  (`console/modules/Nadzor.qml` itd.); dziś `file` to plik legacy.
- Po stronie Pythona zostało wszystko, co konsola wołała: `Dashboard.currentView`/`set_view`,
  werdykt (`backend/dash/verdict.py`), inbox, `display_state` (pola `mode/view/verdict/takeover`),
  wykrywanie postoju (`backend/stint/stopdetect.py`). Sterowanie `view` jest odrzucane
  (`unavailable`), bo nic go nie pokazuje.
- `tools/render_console.py` wymaga `tools/fake_backend.py` obok i importu `tools.`; po przeniesieniu
  tu nie jest uruchamiany ani testowany.

## Python i testy konsoli

- `backend/` — moduły Pythona, których jedynym odbiorcą była konsola: `projection.py`
  (trend i ETA do progu dla modułu Nadzór; `slope_per_min`/`median_slope` zostały w
  `backend/dash/chart_service.py`, bo werdykt z nich korzysta), `diag.py` (wiersze
  panelu Diagnostyka; `Dashboard.diagRows` usunięte, kropka `serverConnected` została),
  `stintstats.py` (tempo stintu; nigdy nie podpięty, `StintView.qml` liczył to samo w JS).
- `tests/` — ich testy. Importują `backend.dash.projection` itd., więc po przeniesieniu
  tu nie są uruchamiane.
