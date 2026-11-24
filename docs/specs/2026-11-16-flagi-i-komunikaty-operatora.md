# Flagi i komunikaty operatora na ekranie kierowcy: specyfikacja funkcjonalna

Data: 2026-11-16. Status: część pokładowa wdrożona (gałąź `feat/operator-messages`); panel operatora
zrobiony w Telemetrii (repo `chronoracer`, PR #37).

Decyzje podjęte przez autora dokumentu bez konsultacji są oznaczone "Mój wybór" i zebrane na końcu.

## Po co

Operator wyścigu ma pokazywać kierowcy flagi i krótkie komunikaty na ekranie w kokpicie i sam
decydować, jak długo są widoczne. Kierowca prowadzi auto, więc niczego nie potwierdza. Flaga
obowiązuje tak długo, jak chce operator: to on ją zapala i on ją gasi, pojedynczo albo wszystkie
naraz. Kierowca może komunikat schować, jeśli mu przeszkadza.

## Zakres

- **W tym zadaniu:** aplikacja pokładowa (`electra-racing-dashboard`): odbiór z Kafki, logika
  komunikatów, ekran kierowcy.
- **Poza zadaniem:** panel operatora i wysyłka do Kafki. Zrobił je autor telemetrii według
  kontraktu `chronoracer/docs/component-kafka.md#driver-display-records`. Reguły R1–R8 i widok panelu
  w tym dokumencie opisują, czego auto od panelu oczekuje.
- Auto musi dać się sprawdzić bez panelu: rekordami wysłanymi ręcznie na temat `event`.

## Stan wyjściowy (przed tą zmianą)

- **Panel telemetrii** (gałąź `telemetry--improve-data-loading`, PR #37 w repo `chronoracer`) ma
  szufladę "DRIVER RADIO": rodzaj (`MSG`, `BOX`, `FLAG`, `PACE`), tekst do 200 znaków, gotowe
  komunikaty, historia ze statusem. Wysyła rekord na temat Kafki `event`: klucz = rodzaj,
  wartość = goły tekst. Nie ma czasu wyświetlania, koloru flagi ani zdejmowania.
- **Auto** (`electra-racing-dashboard`) ma pełnoekranową nakładkę na flagi
  (`backend/dash/overlay_manager.py`, `frontend/dash/DashView.qml`): typ wyznacza kolor tła, jedna
  flaga naraz (nowa kasuje starą), znika po 30 s albo po potwierdzeniu przez kierowcę. Nic jej nie
  zasila: auto nie czyta tematu `event`.
- Temat `event` ma jedną partycję, więc auto dostaje rekordy w kolejności wysłania.

## Pojęcia

- **Komunikat**: flaga albo wiadomość wysłana przez operatora do kierowcy.
- **Typ**: jedna pozycja z tabeli poniżej. Typ wyznacza kolor tła.
- **Czas**: jak długo komunikat ma być u kierowcy. Liczba sekund albo "do odwołania".
- **Aktywny**: wysłany, jeszcze niezdjęty, czas nie minął.

## Typy komunikatów

Kolory to typy, które nakładka w aucie już zna. Lista typów: Mój wybór.

| typ         | grupa     | tło                 | tekst     | uwagi |
|-------------|-----------|---------------------|-----------|-------|
| `yellow`    | flaga     | żółte               | opcjonalny | |
| `red`       | flaga     | czerwone            | opcjonalny | |
| `green`     | flaga     | zielone             | opcjonalny | |
| `blue`      | flaga     | niebieskie          | opcjonalny | |
| `safety`    | flaga     | jaskrawożółte       | opcjonalny | bez tekstu pokazuje "SAFETY CAR", bo kolor jest prawie taki jak żółtej flagi (Mój wybór) |
| `checkered` | flaga     | szachownica         | opcjonalny | koniec wyścigu |
| `box`       | wiadomość | brązowe             | wymagany  | zjazd do boksu |
| `pace`      | wiadomość | granatowe           | wymagany  | tempo jazdy |
| `msg`       | wiadomość | ciemne              | wymagany  | wszystko inne |

## Reguły biznesowe

### Operator

- **R1.** Operator wysyła komunikat: typ, tekst (dla flag opcjonalny, do 200 znaków, jedna linia)
  i czas.
- **R2.** Czas to liczba sekund albo `-1`, czyli "do odwołania". Domyślnie 5 s.
  Zakres 1–3600 s: Mój wybór (pomysł wyjściowy: od 0 do największej liczby całkowitej; zero nic by
  nie pokazało, a bardzo duże liczby znaczą w praktyce to samo co `-1`).
- **R3.** Naraz może być aktywny najwyżej jeden komunikat danego typu. Wysłanie typu, który już jest
  aktywny, zastępuje go: nowy tekst, czas liczony od nowa, komunikat jest traktowany jak nowy
  (druga połowa zdania: Mój wybór).
- **R4.** Operator może zdjąć jeden wybrany komunikat w dowolnej chwili, niezależnie od ustawionego
  czasu. Wskazuje go typem (wynika z R3).
- **R5.** Operator może zdjąć wszystkie komunikaty jednym przyciskiem.
- **R6.** Flagi w panelu działają jak przyciski z zatrzaskiem: kliknięcie zapala flagę (wysyła ją),
  ponowne kliknięcie ją gasi (zdejmuje).
- **R7.** Panel pokazuje jako aktywne to, co operator wysłał i czego nie zdjął, dopóki nie minie
  czas. Auto niczego nie odsyła, więc panel nie wie, czy auto komunikat odebrało (Mój wybór; patrz
  Ograniczenia). Kierowca nie może komunikatu usunąć (R10), więc poza tym lista zgadza się z autem.
- **R8.** Wszyscy zalogowani operatorzy widzą ten sam stan i każdy może zdjąć komunikat wysłany
  przez innego (Mój wybór, zgodne z dzisiejszą wspólną historią w panelu).

### Kierowca

- **R9.** Kierowca niczego nie potwierdza.
- **R10.** Kierowca nie może komunikatu usunąć. Może tylko schować komunikaty przyciskiem (dziś OK
  albo ESC): jedno naciśnięcie przenosi do paska wszystkie aktywne komunikaty i odsłania zegary.
  Schowany komunikat zostaje w pasku, dopóki nie minie jego czas albo operator go nie zgasi, i sam
  na cały ekran już nie wraca. Komunikat, który przyjdzie później, zajmuje cały ekran jak zwykle.
- **R11.** Na ekranie nie ma napisu z nazwą flagi ("ŻÓŁTA FLAGA"). Kolor mówi, jaka to flaga;
  widać tylko tekst operatora. Flaga bez tekstu to samo pole koloru. Wiadomości (`box`, `pace`,
  `msg`) mają nad tekstem mały podpis rodzaju, bo ich kolory same nic nie mówią (Mój wybór).
  Ekran kierowcy nie pokazuje, ile czasu komunikatowi zostało; czas widzi tylko operator w panelu
  (Mój wybór).

### Ekran przy kilku komunikatach

- **R12.** Najnowszy komunikat zajmuje cały ekran zegarów. W trybie Wyścig pasek okrążeń u góry
  zostaje widoczny.
- **R13.** Gdy przychodzi nowy komunikat, dotychczasowy z całego ekranu przechodzi do paska u góry.
- **R14.** Pasek dzieli się po równo na tyle części, ile jest aktywnych komunikatów poza tym na
  całym ekranie. Najstarszy jest po lewej, nowsze dochodzą z prawej. Część paska ma kolor typu
  i tekst komunikatu.
- **R15.** Gdy komunikat z całego ekranu się kończy (minął czas albo operator go zdjął), na cały
  ekran wraca najnowszy z paska, którego kierowca nie schował. Komunikaty zachowują się jak stos:
  ostatni, który zszedł do paska, wraca pierwszy. Jeśli w pasku są tylko schowane, widać zegary.
- **R16.** Gdy operator zdejmuje komunikat z paska albo jego czas mija, pasek dzieli się na nowo.
- **R17.** Zegary widać, gdy nie ma żadnego aktywnego komunikatu albo gdy wszystkie aktywne
  kierowca schował do paska. Pasek zostaje wtedy nad zegarami.
- **R18.** Czas komunikatu liczy się od chwili, gdy dotarł do auta, także wtedy, gdy komunikat
  siedzi w pasku (Mój wybór).
- **R19.** Alarmy samego auta (przekroczony próg czujnika) są zawsze nad komunikatami operatora.
  Tak jest dziś i tak zostaje.

Z R12 i R15 wynika, że **dopóki aktywny jest choć jeden nieschowany komunikat, zegary są
zasłonięte**; odsłania je tylko kierowca, chowając komunikat do paska (R10). To świadoma decyzja
autora pomysłu (wariant A w sekcji Rozważone warianty).

### Zdejmowanie

- **R20.** "Zdejmij typ X" usuwa komunikat tego typu z całego ekranu albo z paska.
- **R21.** "Zdejmij wszystkie" czyści cały ekran i pasek. Zostają zegary i ewentualne alarmy auta.
- **R22.** Zdjęcie typu, którego w aucie już nie ma (wygasł), nic nie robi.

### Łącze i restart

- **R23.** Komunikat czasowy, który dotarł do auta z opóźnieniem większym niż 10 s, jest pomijany
  (Mój wybór). Komunikat "do odwołania" jest pokazywany mimo opóźnienia.
- **R24.** Po restarcie aplikacji w aucie ekran jest czysty. Auto nie odtwarza wcześniejszych
  komunikatów (Mój wybór; patrz Ograniczenia).

## Jedno miejsce: co się dzieje z komunikatem

Wszystkie reguły powyżej sprowadzają się do jednej tabeli: zdarzenie i to, co robi z komunikatem.

| zdarzenie | komunikat na całym ekranie | komunikat w pasku |
|-----------|----------------------------|-------------------|
| przychodzi nowy komunikat innego typu | schodzi do paska, może wrócić | bez zmian |
| przychodzi komunikat tego samego typu | zastąpiony nowym | usunięty; nowy trafia na cały ekran |
| mija czas komunikatu | usunięty | usunięty |
| operator gasi ten typ | usunięty | usunięty |
| operator gasi wszystkie | usunięty | usunięty |
| kierowca naciska "schowaj" | schodzi do paska, sam nie wraca | zostaje w pasku, sam już nie wraca |

Po każdym zdarzeniu ekran układa się od nowa według R12–R17.

**Decyzja autora pomysłu co do implementacji: wzorzec strategia.** Tabela jest w kodzie jednym
słownikiem, `RULES` w `backend/dash/operator_messages.py`: zdarzenie → których komunikatów dotyczy
i jaka strategia się do nich stosuje. Strategie są dwie: `Remove` (komunikat się kończy) i `Hide`
(do paska na stałe). "Schodzi do paska, może wrócić" i "zastąpiony" nie potrzebują własnych:
o tym, co jest na całym ekranie, a co w pasku, decyduje sam układ listy (najnowszy nieschowany na
ekranie), a zastąpienie to `Remove` starego i dodanie nowego.

## Widoki

Makiety w przeglądarce: `.superpowers/brainstorm/57230-1794852150/content/` (poza gitem).
Prawdziwe ekrany z aplikacji: `./venv/bin/python tools/walk_menu.py OUT_DIR`, kroki `operator_*`.

### Panel operatora

Propozycja dla autora panelu; poza zakresem tego zadania.

```
RADIO KIEROWCY                                              [ ZDEJMIJ WSZYSTKIE ]

FLAGI      [ŻÓŁTA ●] [CZERWONA] [ZIELONA] [NIEBIESKA] [SAFETY CAR] [META]
           tekst do flagi (opcjonalnie): [ Wypadek w zakręcie 3            ]
CZAS       (5 s)  (10 s)  (30 s)  (do odwołania)   inny: [    ] s
WIADOMOŚĆ  (BOX) (TEMPO) (INNA)   [ tekst ........................ ] 0/200  [ WYŚLIJ ]
           gotowe: [BOX BOX — zjedź w tym okrążeniu] [Zostań na torze] [Atakuj] ...

AKTYWNE U KIEROWCY
  ■ żółta flaga   Wypadek w zakręcie 3              do odwołania   14:02:10   [ ZDEJMIJ ]
  ■ TEMPO         Oszczędzaj paliwo                 do odwołania   14:03:20   [ ZDEJMIJ ]
  ■ BOX           BOX BOX — zjedź w tym okrążeniu   jeszcze 4 s    14:03:22   [ ZDEJMIJ ]

HISTORIA   (jak dziś: godzina, rodzaj, tekst, kto wysłał, status)
```

- Przycisk flagi zapalony (●) = flaga aktywna. Kliknięcie go gasi (R6).
- Wybrany czas dotyczy następnego wysłanego komunikatu.
- Lista "Aktywne u kierowcy" jest ułożona od najstarszego, czyli tak jak pasek w aucie.

### Ekran kierowcy (1280×400, tryb Wyścig)

Jeden komunikat:

```
┌ pasek okrążeń ─────────────────────────────────────────────┐
│                                                            │
│                  WYPADEK W ZAKRĘCIE 3          (żółte tło) │
│                                                            │
└────────────────────────────────────────────────────────────┘
```

Trzy komunikaty (najnowszy na ekranie, dwa starsze w pasku, najstarszy po lewej):

```
┌ pasek okrążeń ─────────────────────────────────────────────┐
│ Wypadek w zakręcie 3 (żółty) │ TEMPO Oszczędzaj paliwo     │
│                              BOX                           │
│            BOX BOX — ZJEDŹ W TYM OKRĄŻENIU     (brąz)      │
└────────────────────────────────────────────────────────────┘
```

## Przykładowy przebieg

| czas | zdarzenie | cały ekran | pasek (od lewej) |
|------|-----------|------------|------------------|
| 0:00 | operator zapala żółtą flagę, `-1` | żółta | pusty |
| 1:10 | operator wysyła TEMPO "Oszczędzaj paliwo", `-1` | TEMPO | żółta |
| 1:12 | operator wysyła BOX, 5 s | BOX | żółta, TEMPO |
| 1:17 | BOX wygasa | TEMPO (najnowszy z paska) | żółta |
| 1:30 | operator gasi żółtą flagę (jest w pasku) | TEMPO | pusty |
| 1:45 | kierowca chowa TEMPO przyciskiem | zegary | TEMPO (schowane) |
| 2:00 | operator zapala czerwoną flagę bez tekstu, `-1` | czerwona | TEMPO (schowane) |
| 2:05 | operator klika "zdejmij wszystkie" | zegary | pusty |

## Wiadomość między panelem a autem

Właścicielem kontraktu jest `chronoracer/docs/component-kafka.md#driver-display-records` (po
angielsku, w repo, w którym pracuje autor panelu). Poniżej skrót; przy rozbieżności obowiązuje
tamten plik. Na tym samym temacie piszą też analiza (alerty i predykcje jako JSON, klucz =
identyfikator alertu) i Relay (dowolne bajty), więc auto rozpoznaje rekord operatora po kluczu.

Format (Mój wybór): klucz = typ wielkimi literami, wartość = JSON.

```
pokaż:               klucz "YELLOW"   wartość {"action": "show", "text": "Wypadek w zakręcie 3", "duration_s": -1}
pokaż bez tekstu:    klucz "RED"      wartość {"action": "show", "duration_s": 30}
zdejmij jeden:       klucz "YELLOW"   wartość {"action": "clear"}
zdejmij wszystkie:   klucz "ALL"      wartość {"action": "clear"}
```

Brak `duration_s` oznacza 5 s. Rekord z nieznanym kluczem albo niepoprawną wartością auto pomija.

## Rozważone warianty

1. **Co zajmuje ekran, gdy nic nowego nie przychodzi.**
   - A: zawsze jeden komunikat na całym ekranie, reszta w pasku (R12–R15). Flagi nie da się
     przeoczyć; zegary są zasłonięte, dopóki cokolwiek jest aktywne. **Wybrany przez autora pomysłu.**
   - B: nowy komunikat bierze cały ekran na 3 s, potem żyje w pasku, a zegary wracają. Pasek zabiera
     44 px z 400 (z paskiem okrążeń 96 px). Polecany przez autora dokumentu, niewybrany.
2. **Jak wskazać komunikat do zdjęcia.** Po typie (wybrane, wynika z R3) albo po identyfikatorze
   nadawanym każdemu komunikatowi. Identyfikator byłby potrzebny tylko przy kilku komunikatach tego
   samego typu naraz.
3. **Kto kończy komunikat.** Kierowca potwierdza (tak działa dzisiejsza nakładka) albo operator
   zdejmuje (wybrane; kierowca może co najwyżej schować komunikat do paska).

## Nie-cele

- Potwierdzenie odbioru ani informacja zwrotna z auta do panelu.
- Wiadomości od kierowcy do operatora.
- Komunikaty analizy (alerty i predykcje) na ekranie kierowcy: osobna robota, odłożona.
- Zdalna zmiana ustawień auta. Komunikaty są tylko do wyświetlenia.

## Ograniczenia i punkty otwarte

- **Panel nie widzi ekranu kierowcy.** Po restarcie aplikacji w aucie albo przy zerwanym łączu
  panel dalej pokazuje komunikat jako aktywny, choć auto go nie wyświetla. Operator może go zgasić
  i zapalić ponownie. Gdyby to przeszkadzało, rozwiązaniem jest okresowe ponawianie aktywnych
  komunikatów przez panel (tak robi analiza) albo kanał zwrotny z auta.
- **Kierowca w menu** (Mój wybór). Komunikaty widać tylko w Jeździe i Wyścigu. Komunikat, który
  przyjdzie, gdy kierowca jest w menu, jest pamiętany, jego czas biegnie, a na ekranie pojawia się
  po wejściu w tryb.
- **Długi tekst** (Mój wybór). Na całym ekranie tekst ma do dwóch linii, czcionka zmniejsza się
  z 68 do 26 px, a reszta jest ucinana wielokropkiem; w pasku tekst jest ucinany. Limit 200 znaków
  z kontraktu zostaje, ale tak długi tekst nie zmieści się w całości.
- **Wiele części paska.** Przy dziewięciu typach pasek mógłby mieć do ośmiu części po 160 px.
  W praktyce będą dwie lub trzy; twardy limit: do ustalenia.

## Jak to jest zbudowane

Opis działania z diagramem: `docs/architektura-pokladowa.md`, sekcja ⑦.

| miejsce | zmiana | stan |
|---------|--------|------|
| kontrakt tematu `event` | nowy format rekordu operatora: typ, akcja, tekst, czas | zrobione: `chronoracer/docs/component-kafka.md#driver-display-records` |
| panel telemetrii (`chronoracer/telemetry`) | flagi z zatrzaskiem, wybór czasu, lista aktywnych, "zdejmij" i "zdejmij wszystkie" | poza zadaniem; zrobione w PR #37 repo `chronoracer` |
| auto: odbiór (`backend/kafka/event_consumer.py`, `operator_message.py`) | czytnik tematu `event` i dekoder rekordu; start razem z wysyłką (`uplink.py`) | zrobione |
| auto: logika (`backend/dash/operator_messages.py`, `backend/viewmodels/operator_messages.py`) | stos komunikatów, czas z wiadomości, jedna tabela "zdarzenie → strategia", schowanie do paska przyciskiem OK/ESC | zrobione |
| auto: ekran (`frontend/dash/OperatorMessage.qml`, `OperatorStrip.qml`, `frontend/DashWindow.qml`) | pole na cały ekran zegarów i dzielony pasek nad zegarami, bez napisu z nazwą flagi | zrobione |
| auto: sprawdzanie bez panelu (`tools/send_operator_message.py`) | jeden rekord operatora wysłany ręcznie | zrobione, na prawdziwej Kafce niesprawdzone |

Dwie decyzje techniczne (Mój wybór):

- **Opóźnienie z R23** nie jest liczone z zegara ściennego auta, bo ten po starcie bez sieci bywa
  zły. Najmniejsza dotąd różnica między znacznikiem czasu rekordu a chwilą jego przyjścia (zegar
  monotoniczny) jest uznawana za "na czas" i każdy rekord jest mierzony względem niej.
- **Stara nakładka flag** (`OverlayManager.push_flag` z potwierdzeniem, skrzynka, `ack_flash`)
  została nietknięta i nadal nic jej nie zasila. Nowe komunikaty z niej nie korzystają; jej
  usunięcie to osobne sprzątanie.

## Mój wybór (do przejrzenia)

1. Lista typów i ich kolory (tabela typów); domyślny tekst "SAFETY CAR" dla `safety`.
2. Zakres czasu 1–3600 s zamiast 0–maksimum (R2).
3. Ponowne wysłanie aktywnego typu zastępuje go i traktuje jak nowy (R3).
4. Panel pokazuje własny stan, bez informacji zwrotnej z auta (R7); wspólny stan dla operatorów (R8).
5. Mały podpis rodzaju przy `box`, `pace`, `msg`; brak wskaźnika pozostałego czasu na ekranie
   kierowcy (R11).
6. Czas biegnie także w pasku (R18).
7. Próg 10 s dla spóźnionych komunikatów czasowych (R23); czysty ekran po restarcie (R24).
8. Format rekordu: klucz = typ, wartość = JSON z `action`, `text`, `duration_s`.
9. Komunikaty widać tylko w Jeździe i Wyścigu; długi tekst jest zmniejszany i ucinany
   (Ograniczenia).
10. Sposób liczenia opóźnienia; stara nakładka flag zostaje (Jak to jest zbudowane).
