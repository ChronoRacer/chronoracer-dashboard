# Skąd bierzemy dane z auta: podsłuch, OBD i usługi 21/22

Notatka do rozmów w zespole: jak aplikacja pokładowa dostaje dane z samochodu, czym różnią się
rodzaje zapytań, co już czytamy z Corolli i ile to trwa. Szczegóły kodu w
[`architektura-pokladowa.md`](architektura-pokladowa.md), surowe pomiary w
`obd_logs/corolla_2026-10-03/README.md`.

## Dwa sposoby: podsłuch (Mazda) i pytanie (Corolla)

**Mazda MX-5 NC: podsłuch.** Sterowniki same, bez pytania, cały czas wysyłają między sobą wiadomości na
wspólnej magistrali CAN: silnik podaje obroty, ABS prędkości kół i tak dalej. Gniazdo OBD było do tej
magistrali podłączone bezpośrednio, więc adapter tylko **słuchał**. Jest dużo danych, często, i nic nie
trzeba wysyłać. Trzeba było tylko rozszyfrować, która wiadomość to co. Jak radio: wszyscy nadają, my
słuchamy.

**Toyota Corolla: pytanie.** Między gniazdem OBD a resztą auta stoi **bramka (gateway)**, która nie
przepuszcza wewnętrznych rozmów. Podsłuch widzi jedną nieistotną wiadomość (ID 0x45A). Każdą wartość
trzeba wyprosić osobnym pytaniem i poczekać na odpowiedź. Jak recepcja w biurze: do każdego działu
dzwonisz osobno, jeden telefon naraz. **Dlatego mamy ~6 odczytów na sekundę zamiast potoku danych.**

## Trzy rodzaje pytań

Wszystkie działają tak samo (pytanie → odpowiedź). Różnią się adresatem, formą pytania i tym, czy
wiadomo, co znaczy odpowiedź. Przykłady to prawdziwe odpowiedzi z naszej Corolli.

### 1. Standardowe OBD (Mode 01): „ile masz obrotów?”

```
do kogo:   7DF  (do wszystkich naraz; kto zna odpowiedź, ten odpowie)
pytanie:   01 0C          01 = usługa OBD "dane bieżące", 0C = numer PID "obroty"
odpowiedź: 41 0C 1A F8    41 = "OK, odpowiadam na 01", 0C = powtórzony numer, 1A F8 = wartość
wzór:      0x1AF8 / 4 = 1726 obr/min      ← wzór jest w normie, każdy go zna
```

### 2. Usługa 21 Toyoty: „ABS, daj blok 06”

```
do kogo:   7B0  (konkretnie do ABS-u)
pytanie:   21 06          21 = usługa Toyoty "daj blok", 06 = numer bloku
odpowiedź: 61 06 80 80 7D 8A
                 └─┬─┘ └─┬─┘
                   ?    kąt kierownicy: 0x7D8A − 0x8000 = −630 → −63,0°
wzór:      nigdzie nie opisany; znaleźliśmy go, kręcąc kierownicą
```

### 3. Usługa 22 (UDS): „zestaw wskaźników, daj dane nr 1022”

```
do kogo:   7C0  (konkretnie do zestawu wskaźników)
pytanie:   22 10 22       22 = usługa "odczytaj dane", 10 22 = numer (dwa bajty)
odpowiedź: 62 10 22 11 A0
                    └─┬─┘
                    paliwo: 0x11A0 = 4512 / 100 = 45,12 l
wzór:      nigdzie nie opisany; znaleźliśmy go przy tankowaniu
```

### Różnice obok siebie

| | **OBD (01)** | **usługa 21** | **usługa 22 (UDS)** |
|---|---|---|---|
| do kogo | do wszystkich (7DF) | do jednego, wybranego modułu | do jednego, wybranego modułu |
| numer danej | 1 bajt (do 256) | 1 bajt (do 256 na moduł) | 2 bajty (do 65 536 na moduł) |
| co przychodzi | zwykle jedna wartość | blok, często kilka wartości naraz (np. 4 koła) | dana albo blok |
| znaczenie | **znane z normy**, takie samo w każdym aucie | **tajemnica Toyoty** | **tajemnica Toyoty** |
| zakres | tylko silnik i emisja spalin (wymóg prawny) | wszystko, co zna dany moduł | wszystko, co zna dany moduł |
| kto ma | każde auto | starsze sterowniki Toyoty | nowsze sterowniki (wszystkie marki) |

Wspólne dla wszystkich trzech:
- Odpowiedź zaczyna się od numeru usługi + 0x40: **01→41**, **21→61**, **22→62**. Po tym poznajemy
  odpowiedź pozytywną. Odmowa zaczyna się od **7F**, np. `7F 22 31` = „takiej danej nie ma”.
- Wszystkie trzy to wyłącznie **odczyt**. Narzędzia (`tools/full_scan.py`, `tools/did_watch.py`) mają
  blokadę, która przepuszcza tylko polecenia adaptera (AT…) i usługi 01, 09, 21, 22. Zapis, zmiana
  sesji czy kasowanie błędów zostają odrzucone, zanim cokolwiek trafi do auta.

## Co jest w Corolli: moduły

Pełny skan z 2026-10-06 (`obd_logs/corolla_2026-10-06_fullscan.txt`) znalazł **13 modułów i ~670
bloków danych**, czyli numerów, pod którymi moduł coś odpowiada. Że blok istnieje, wiemy; co znaczy
każdy bajt, trzeba dopiero ustalić. Dużo z nich to rzeczy nudne (numery części, wersje
oprogramowania, liczniki), ale w sterowniku silnika i hybrydy są pewnie dane, których OBD nie daje.

| moduł | czym jest | usługa | bloki | co z niego czytamy |
|---|---|---|---|---|
| 7DF | „do wszystkich” (standard OBD); odpowiadają silnik 7E8, hybryda 7EA, 7EE | 01 | ~45 PID-ów | obroty, prędkość, temperatury, pedał gazu, % baterii HV, przepływ powietrza |
| 7B0 | ABS / stabilizacja | 21 | 56 | kąt kierownicy, hamulec, prędkości 4 kół, przeciążenia |
| 7A1 | wspomaganie kierownicy | 21 | 49 | moment na kierownicy |
| 7C0 | zestaw wskaźników (pewne z numeru części) | 22 | 35 | **paliwo** (1022); 1041 = prędkość z prędkościomierza |
| 700 | sterownik silnika (pewne z numeru części) | 22 | 127 | nic jeszcze |
| 7D2 | sterownik hybrydy | 22 | 100 | nic jeszcze |
| 724 | prawdopodobnie sterownik silnika elektrycznego | 22 | 68 | nic jeszcze |
| 790, 791 | nieznane | 22 | 88 + 84 | nic jeszcze |
| 7C4 | prawdopodobnie klimatyzacja | 21 | 43 | nic jeszcze |
| 780, 7B3, 7D0 | prawdopodobnie poduszki i inne | 21 | 22 / 15 / 21 | nic jeszcze |
| 7F1 | odmawia odpowiedzi | — | 0 | nie ruszamy |

Ta sama wielkość bywa w kilku miejscach, bo każdy moduł, który jej potrzebuje, trzyma własną kopię.
Prędkość mamy z OBD (silnik), z ABS (4 koła) i z zestawu wskaźników (prędkościomierz).

## Jak rozszyfrowujemy nieznany blok

Toyota nie publikuje opisu bloków; zna go tylko jej serwisowe oprogramowanie diagnostyczne.
Znaczenie ustalamy, obserwując, co zmienia się razem z czym:

- **kąt kierownicy**: kręcenie kierownicą → blok 7B0 2106 zmieniał się dokładnie w rytm skrętu;
- **paliwo**: tankowanie 36 l → 7C0 1022 skoczył z 902 (9,0 l) do 4512 (45,1 l), czyli litry × 100;
- **prędkość ze wskaźników**: 7C0 1041 szedł co do kilometra z prędkością z OBD przez całą jazdę.

Zasada: **znaczenia nie przypisujemy na podstawie jednej liczby, tylko z nagrania, w którym widać, jak
wartość się zmienia.** Po pierwszym skanie 7C0 1041 = 42 wyglądał na litry w baku (bak ma 43 l),
a to była po prostu prędkość 42 km/h w chwili odczytu.

Kolejny krok: nagranie jazdy, w którym program w kółko czyta wszystkie ~670 bloków. Potem szukamy
bajtów, które rosną przy przyspieszaniu, hamowaniu albo powoli jak temperatura. Kandydaci trafiają na
listę „do potwierdzenia” prostym testem, tak jak paliwo tankowaniem.

## Ile trwa wypytywanie

Pytania idą **jedno po drugim**, bo vLinker obsługuje jedno naraz. Jedno pytanie z odpowiedzią trwa
~16–22 ms. Do tego dochodzi przełączenie adresu (`ATSH`), gdy kolejne pytanie idzie do innego modułu.

Cykl aplikacji (`backend/data_sources/toyota_poll_service.py`):
- **FAST**, w każdym cyklu, 7 pytań: kąt kierownicy, hamulec, 4 koła, przeciążenia (ABS 7B0) oraz
  pedał gazu, prędkość, obroty (OBD 7DF);
- **SLOW**, w każdym cyklu jedno pytanie po kolei z listy 18: włącznik hamulca, moment na
  kierownicy, bateria HV, temperatury, przepustnica, obciążenie, przepływ powietrza, zapłon, korekty
  paliwa, lambda, ciśnienie atmosferyczne, napięcie, **paliwo w baku** (zestaw wskaźników 7C0).

Zmierzone na aucie: **5,4–5,9 cyklu na sekundę** (~170–185 ms na cykl). Każdy kanał FAST odświeża się
więc ~5,5 razy na sekundę, a każda pozycja SLOW co ~3,3 s (18 cykli).

**Paliwo** (kanał `fuel_litres`, litry) jest 18. pozycją SLOW, odświeżaną co ~3,3 s; ekran pokazuje
średnią z ostatnich 10 odczytów (~pół minuty), zerowaną przy każdym ponownym połączeniu z autem. To w zupełności wystarczy:
poziom paliwa zmienia się powoli, a odczyt i tak trzeba uśredniać, bo paliwo faluje w zbiorniku
(±5 l przy ruszaniu i hamowaniu). Koszt: raz na 18 cykli dwa dodatkowe przełączenia adresu (na 7C0
i z powrotem), czyli kilkadziesiąt ms co ~3 s. Na szybkie kanały prawie bez wpływu. Alarmu na
ekranie przy niskim poziomie nie ma: ostrzega kontrolka w aucie.

Jak przyspieszyć szybkie kanały:
- **krótsza wymiana**: ~16 ms to w dużej części bufor chipa FTDI w vLinkerze, a nie czas auta. Tryb
  niskich opóźnień jest już w kodzie; efekt trzeba zmierzyć na aucie (`tools/toyota_speed_bench.py`);
- **mniej wymian**: kilka PID-ów OBD w jednym pytaniu, mniej przełączeń adresu, część kanałów co drugi
  cykl.

## Źródła spoza auta (wspólne dla każdego samochodu)

- **RaceBox Mini** przez Bluetooth: GPS, ~25 odczytów na sekundę;
- **TPMS (ciśnienie w oponach)** przez osobną płytkę Pico;
- **symulator**: dane udawane albo odtwarzane z zapisu, do testów.

Ekran nie wie, skąd przychodzi wartość: każde źródło publikuje do wspólnej szyny (`TelemetryBus`).
Zmiana auta to podmiana źródła danych, a ekran zostaje ten sam.
