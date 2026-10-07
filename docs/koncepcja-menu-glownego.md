# Koncepcja: menu główne, auta, tory, tryby jazdy i sesje

Data: 2026-10-07 · status: **koncepcja do wdrożenia później** (nic jeszcze nie zbudowane) ·
powiązane: issue #3 (nawigacja, menu, profile i układy)

## Skąd to się wzięło

Przy sprawdzaniu GPS w aucie wyszło, że ustawianie linii toru (START/S1/S2, SNAP GPS, SAVE)
jest schowane w ustawieniach, obok listy czujników i wiadomości, a część przycisków działa tylko
dotykiem. Konfiguracja toru, jazda i ustawienia są wymieszane. Kierowca chce jednego,
uporządkowanego menu głównego, w którym te rzeczy są rozdzielone.

## Wizja kierowcy (jego słowami, uporządkowane)

1. **Menu główne** — punkt wyjścia do wszystkiego.
2. **Zakładka „Samochód”** — wybór, jaki samochód jest podpięty.
3. **Zakładka „Tory”**:
   - **wgranie nowego toru** (trzeba zdefiniować, co jest do tego potrzebne);
   - **stworzenie toru przejazdem**: przejeżdżasz tor, a **dopiero po przejechaniu** wybierasz,
     ile ma być sektorów i gdzie, gdzie jest start, a gdzie meta;
   - w obu przypadkach **ta sama struktura toru**;
   - **tory są niezależne od samochodu**.
4. **Rozpoczęcie wyścigu**: samochód automatycznie ten wybrany w ustawieniach, wybierasz tor,
   **i dopiero wtedy** uruchamiają się zegary i wszystko, co związane z wyścigiem.
5. **Tryb „Jazda”**: uruchamia zegary, mapę i co sobie włączysz; można pojeździć po mieście
   i sprawdzić, czy wszystkie pomiary działają — tryb testowy.
6. **Wyjście z trybu** (Jazda albo Wyścig) z pytaniem, czy zachować dane z sesji.
   *Na razie zapisujemy wszystko; pytanie zrobimy później.*
7. **Przeglądanie zapisanych danych** — pomiary są zapisywane na Raspberry, ma być opcja
   zajrzenia w nie.
8. **Nie mieszać** trybu jazdy i wyścigów z konfiguracją torów itd.
9. **Nadawanie nazw** (torom i innym rzeczom) z klawiatury: **klawisze liter i znaków muszą
   działać**.

## Proponowana struktura

```
MENU GŁÓWNE
├── ▶ Jazda                (tryb testowy: zegary, mapa, pomiary; bez pomiaru okrążeń)
├── 🏁 Wyścig              (auto z ustawień → wybór toru → start: zegary + okrążenia + sektory)
├── 🗺 Tory
│   ├── lista torów        (nazwa, długość, liczba sektorów; podgląd na mapie)
│   ├── Wgraj tor          (z pliku / od pit-wallu — format niżej)
│   ├── Nagraj tor         (przejazd → potem start, meta, sektory)
│   └── Edytuj / zmień nazwę / usuń
├── 🚗 Samochód            (wybór profilu auta: cars/*.json; podgląd, co auto podaje)
├── 📂 Sesje               (lista zapisanych jazd i wyścigów; podgląd danych)
└── ⚙ Ustawienia           (profil kierowcy, układy zegarów, progi kanałów, ekran, łączność)
```

Zasada: **tryby (Jazda, Wyścig) tylko jeżdżą**, a **konfiguracja (Tory, Samochód, Ustawienia)
tylko konfiguruje**. W trybie nie ma edycji toru; w konfiguracji nie liczy się okrążeń.

### Tryb „Jazda”

- Start z menu; ekran jak dziś (układy zegarów), plus mapa jako jeden z modułów.
- Zapis sesji od wejścia do wyjścia (typ „jazda”, auto, czas).
- Bez linii toru, bez okrążeń.
- Wyjście → (później: pytanie „zachować sesję?”) → menu główne.

### Tryb „Wyścig”

1. Auto = wybrane w „Samochód” (pokazane, bez pytania).
2. Wybór toru z listy.
3. Ekran wyścigu: zegary, czas okrążenia, sektory, delta, zegar wyścigu/stintu.
4. Pomiar okrążeń i sektorów według linii wybranego toru.
5. Wyjście → (później: pytanie o zachowanie) → menu główne.

### Tor — jedna struktura dla obu sposobów tworzenia

```
Tor
  nazwa            (wpisana z klawiatury)
  start/meta       jedna linia (zawsze pętla: start = meta): punkt (lat, lon) + kierunek + szerokość
  sektory          lista N linii (N dowolne, 0..n), w kolejności jazdy
  ślad             zapisana trasa (lat, lon co ~0,04 s) — podgląd na mapie, długość
  notatki, data utworzenia, źródło (wgrany / nagrany)
```

- **Nagraj tor**: start nagrywania → przejazd okrążenia → stop → na zapisanym
  śladzie wybierasz miejsce linii start/meta i sektorów (np. przesuwając znacznik po śladzie
  strzałkami), liczbę sektorów → nazwa → zapis. Linie dostają kierunek z kierunku jazdy w danym
  punkcie śladu — nie trzeba niczego obracać ręcznie.
- **Wgraj tor**: dwa sposoby, za jednym interfejsem (patrz „Źródła torów” niżej): **pendrive**
  teraz, **API** (pit-wall / serwer) później.

### Źródła torów — interfejs z wieloma implementacjami

Wymóg kierowcy: poprawnie obiektowo, zgodnie z SOLID — tak jak źródła danych auta
(`backend/cars/sources.py`) i źródła sterowania (`backend/inputs/`).

```
Track                      wartość: nazwa, linia start/meta, sektory[], ślad, notatki, źródło
TrackSource (interfejs)    skąd biorę tory do wgrania
  ├── UsbTrackSource       pendrive: wykrywa podpięty nośnik, czyta pliki torów
  └── ApiTrackSource       później: tory od pit-wallu / serwera
TrackRecorder              tworzy Track z nagranego przejazdu + wybranych linii
TrackRepository            jedyne miejsce zapisu torów w aucie (dziś tracks/track_profiles.db)
TrackFormat                (de)serializacja pliku toru; jeden format dla pendrive i API
```

- **S**: każda klasa jedno zadanie — źródło nie zapisuje, repozytorium nie czyta pendrive'a,
  pomiar okrążeń dostaje gotowy `Track`.
- **O / L**: nowe źródło (np. Bluetooth, chmura) = nowa klasa `TrackSource`, bez zmian w menu,
  repozytorium i pomiarze okrążeń; każda implementacja zachowuje się tak samo dla wywołującego.
- **I**: `TrackSource` mały: `available() -> list[TrackInfo]`, `load(id) -> Track`.
- **D**: menu i pomiar okrążeń zależą od interfejsów (`TrackSource`, `TrackRepository`), a nie od
  pendrive'a czy SQLite.
- Wgrany i nagrany tor to ten sam `Track` — dalej (zapis, wybór w Wyścigu, pomiar) nie ma
  różnicy.

### Samochód

- Lista profili z `cars/*.json` (dziś: Corolla, Mazda MX-5).
- Wybór zmienia źródła danych i limity (już zbudowane 2026-10-06, dziś wybór tylko w
  `config.py`). Zmiana auta = ponowne uruchomienie źródeł danych.
- Podgląd: jakie kanały auto podaje, stan połączenia (OBD, RaceBox).

### Sesje (przeglądanie danych)

- Lista sesji: data, typ (jazda/wyścig), auto, tor, czas trwania, liczba okrążeń.
- Podgląd: okrążenia i sektory (wyścig), wykresy wybranych kanałów w czasie, ślad na mapie.
- Na początek na ekranie w aucie wystarczy lista + podstawowe liczby; pełna analiza raczej
  poza autem (eksport, później nowy serwer/aplikacja).

### Wpisywanie tekstu

- **Ekran w aucie nie jest dotykowy — wszystko musi działać z klawiatury.** Dziś SNAP GPS i
  SAVE na mapie są tylko dotykowe; w nowym menu każda akcja ma klawisz.
- Rozwijamy istniejący kontrakt wejścia (`backend/inputs/base.py`, `InputSource`): obok akcji
  nawigacji (Up/Down/Left/Right/OK/Cancel/Menu, `config:±1`) dochodzą akcje tekstowe
  (`text:<znak>`, `text:backspace`, `text:enter`). Klawiatura USB jest jedną implementacją;
  pit-wall (zdalnie) i ewentualne inne urządzenia to kolejne — ekran nie wie, skąd przyszedł
  znak.
- Klawiatura USB: litery, cyfry, spacja, Backspace, Enter — w polach nazw (tor, układ, profil,
  sesja). Dziś `backend/inputs/keyboard.py` mapuje tylko strzałki/OK/Esc/+ i cyfry.
- Pole tekstowe działa tylko gdy jest aktywne; poza nim litery nic nie robią (nie mogą
  przypadkiem przełączać ekranów w trakcie jazdy).
- Zgodnie z zasadą projektu: wszystko, co da się zrobić w aucie, ma się dać zrobić też zdalnie
  (np. nazwa toru od pit-wallu).

## Co już mamy, a czego brakuje

| element | dziś | brakuje |
|---|---|---|
| menu główne | brak; jest menu ustawień (`settings_menu.qml`) z mieszanką pozycji | całe |
| wybór auta | profile `cars/*.json`, wybór tylko w `config.py` | ekran wyboru, przełączanie w locie |
| tory | `tracks/track_profiles.db`: start + **dokładnie 2 sektory**, start = meta; edycja w `gps_map.qml` (SNAP/SAVE tylko dotykiem) | dowolna liczba sektorów, osobna meta, ślad, nagrywanie przejazdem, import, nazwy z klawiatury |
| pomiar okrążeń | `LapTimingService` (przecięcia linii, 25 Hz z RaceBoxa) | dostosowanie do N sektorów i odcinków start≠meta; działanie tylko w trybie Wyścig |
| tryby | brak — aplikacja po starcie od razu „jedzie” | Jazda / Wyścig jako stany z wejściem i wyjściem |
| zapis sesji | `drives.db`: jazda otwiera się sama przy połączeniu OBD, zamyka po 120 s bez auta | sesja = tryb (start/stop z menu), typ, tor; pytanie o zachowanie |
| przeglądanie danych | tylko `tools/drive_export.py` (CSV) | ekran „Sesje” |
| zegary wyścigu | timery wyścigu/stintu są, sterowane zdalnie | włączanie dopiero w trybie Wyścig |
| klawiatura | strzałki, OK, Esc, +, cyfry | litery i znaki w polach tekstowych |

## Ustalone (2026-10-07)

- **Tylko pętle**: start = meta, jedna linia. Torów-odcinków nie robimy.
- **Wgrywanie torów**: pendrive teraz, API później — interfejs `TrackSource` z implementacjami,
  napisane obiektowo zgodnie z SOLID.
- **Ekran nie jest dotykowy**: wszystko z klawiatury; rozwijamy kontrakt `InputSource` o tekst.
- Na razie **tylko zbieramy informacje**, bez wdrażania.

## Do ustalenia (zanim zaczniemy)

1. **Format pliku toru** na pendrive (własny JSON? czy też import GPX/KML jako sam ślad?) i
   gdzie na pendrive go szukać (katalog, nazwa).
2. **Ile sektorów** maksymalnie i czy „sektor” ma też nazwę (np. „Zakręt 1”)?
3. **Tryb po starcie aplikacji** — od razu menu główne, czy ostatnio używany tryb (np. po
   restarcie w trakcie wyścigu wraca do wyścigu)?
4. **Co widać w trybie Jazda poza zegarami** — mapa jako moduł slotu, czy osobny widok?
5. **Przeglądanie sesji w aucie** — jak głęboko (lista i okrążenia, czy też wykresy)?
6. **Zmiana auta w locie** czy dopiero po restarcie aplikacji?

Kolejność wdrażania (propozycja, do potwierdzenia): menu główne + tryby Jazda/Wyścig (bez
zmian w torach) → klawiatura tekstowa → tory w nowej strukturze (nagrywanie, N sektorów,
nazwy) → wybór auta z menu → ekran Sesje → pytanie o zachowanie sesji.
