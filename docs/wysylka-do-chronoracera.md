# Wysyłka danych z auta do Chronoracera: krok po kroku

Jak uruchomić dasha w aucie tak, żeby odczyty szły przez Kafkę do Chronoracera. Kroki są takie same
jak w udanych testach: 2026-10-28 na profilu symulatora i 2026-11-04 w Corolli przez hotspot
z telefonu. Opis działania samej wysyłki jest w
[`architektura-pokladowa.md`](architektura-pokladowa.md), w rozdziale „⑥ Interfejs na zewnątrz”.

Wszystkie polecenia uruchamiasz na Pi w katalogu `~/dashboard_app`. Działają też przez SSH.

## Jednorazowo: przygotowanie Pi

Na Pi w aucie to już zrobione. Powtórz te kroki tylko na nowym Pi albo po wymianie klucza.

1. **Klucz konta serwisowego auta** (`chronoracer-car`) zapisz w `~/.config/chronoracer/car-sa.json`.
   Aplikacja czyta nim przy starcie sekret Auth0 z Google Secret Managera.
2. **Plik `.env`** obok `start-dashboard.sh` (gitignorowany):
   ```sh
   CAR_SA_KEY=/home/alpaca/.config/chronoracer/car-sa.json
   # KAFKA_ENABLED=1
   ```
3. **Sprawdź klucz:**
   ```sh
   ./venv/bin/python tools/check_secret.py
   ```
   Kod wyjścia 0 znaczy, że auto dostanie sekret. Każdy inny kod znaczy, że nie dostanie, a komunikat
   mówi dlaczego (brak sieci, zły klucz, brak uprawnień).
4. **DNS hotspotu.** iPhone długo pamięta odpowiedź „nie ma takiego adresu” (szczegóły w kroku 3
   procedury poniżej). Dlatego Pi pyta o adresy publiczny DNS, a nie telefon. Dla hotspotu
   „Szymon 15 Pro ” jest to już ustawione. Nazwa kończy się spacją, więc zostaw ją w cudzysłowie.
   Dla innego hotspotu:
   ```sh
   sudo nmcli connection modify "<nazwa hotspotu>" ipv4.dns "1.1.1.1 8.8.8.8" ipv4.ignore-auto-dns yes
   sudo nmcli device reapply wlan0
   ```
   Cofnięcie: `ipv4.ignore-auto-dns no ipv4.dns ""` i znowu `reapply`.

## Za każdym razem: włączenie wysyłki

### 1. Auto i czujniki

- Na ekranie **Samochód** ma być wybrana Corolla. Wybór zapisuje się w `state/car_selection.json`
  (`{"car": "corolla_hev"}`) i zostaje po restarcie. Na profilu **Symulator** do Chronoracera poszłyby
  zmyślone wartości, choć też podpisane jako `car-95`.
- Zegary pokazują dane z auta. W logu są linie `[ToyotaPoll] connected`, co minutę
  `fast cycle ~8.5 Hz`, a `[racebox] fix=3`.

### 2. Internet na Pi

```sh
iwgetid                          # do jakiej sieci Wi-Fi jest podłączone Pi
getent hosts google.com          # czy w ogóle jest internet
```

### 3. Serwer Chronoracera

Adres `ingest.chronoracer.live` istnieje tylko wtedy, gdy infrastruktura Chronoracera jest postawiona.
Przy każdym postawieniu adres IP jest inny. Postawić ją może operator z konsoli albo kierowca z auta.

**Start z auta: Ustawienia › Serwer wyścigu.** Strona ma dwie linie:

- **Uruchom wyścig**: pokazuje ID wyścigu (z daty i godziny, np. `r1124-1405`) i ID kierowcy (z nazwy
  aktywnego profilu, np. `Miłosz` → `milosz`), pyta o potwierdzenie i wysyła start do Relay. Linia jest
  wyszarzona, gdy na serwerze jest już wyścig albo gdy serwer jeszcze nie odpowiedział.
- **Stan na serwerze**: `brak aktywnego wyścigu`, `startuje (kilka minut)`, `gotowy, auto może wysyłać
  dane` albo powód błędu. OK na tej linii pyta serwer jeszcze raz; w trakcie startu strona pyta sama co
  10 s.

Start stawia w chmurze Kafkę, Core i Telemetrię i trwa kilka minut. Żeby zadziałał:

- Pi ma internet (krok 2),
- auto ma sekret Auth0: z `CAR_SA_KEY` (część jednorazowa) albo z `OKTA_CLIENT_SECRET` w `.env`; bez
  niego linia w Ustawieniach jest wyszarzona z napisem „niedostępne”,
- na serwerze nie ma innego wyścigu; jest tylko jeden naraz i strona pokaże, który trwa,
- stała część Chronoracera jest wdrożona (Relay pod `relay.chronoracer.live`, obrazy maszyn); to
  robi jej opiekun, raz.

Z auta nie da się wyścigu zatrzymać. Zatrzymanie, czyli eksport danych i zwolnienie maszyn, robi operator
(`chronoracer/curls/relay/cli.py`, pozycja „Graceful stop”); bez tego serwer zostaje włączony. Inny adres
Relay: `RELAY_URL` w `.env`.

Niezależnie od tego, kto postawił serwer, sprawdzenie z Pi:

```sh
getent hosts ingest.chronoracer.live                            # pusto = Pi nie zna adresu
timeout 5 bash -c '</dev/tcp/ingest.chronoracer.live/9094' && echo "9094 otwarty"
```

Jeśli `getent` nic nie zwraca, sprawdź, co widzi publiczny DNS:

```sh
curl -s 'https://dns.google/resolve?name=ingest.chronoracer.live&type=A'
```

- `"Status":3` (NXDOMAIN): serwer nie jest postawiony. Trzeba poczekać na Chronoracera.
- W odpowiedzi jest `"Answer"` z adresem IP, a `getent` dalej nic nie zwraca: Pi pyta DNS
  telefonu, który pamięta starą odpowiedź „brak adresu”. Zrób krok 4 z części jednorazowej albo
  wyłącz i włącz hotspot w telefonie.

### 4. Restart dasha z wysyłką

```sh
./restart-dashboard.sh --kafka
```

Dash gaśnie na kilka sekund. Skrypt kończy się wypisaniem początku nowego logu.

### 5. Sprawdzenie w logu

```sh
tail -f app.log | grep -a --line-buffered kafka
```

`-a` jest potrzebne, bo `grep` czasem uznaje `app.log` za plik binarny i nic nie wypisuje.
`--line-buffered` sprawia, że linie pojawiają się od razu, a nie po zebraniu porcji.

Poprawny start to jedna linia, po której nie ma żadnych ostrzeżeń:

```
I [kafka] producer started → ingest.chronoracer.live:9094 topic data, flush every 0.50s
```

Ostrzeżenia (`W [kafka] ...`) pojawiają się nie częściej niż co 10 s. Treść wskazuje etap, na którym coś
nie działa:

| ostrzeżenie | znaczy | co zrobić |
|---|---|---|
| `client secret unavailable, retrying in 30s` | auto nie dostało sekretu z Google | sieć, `CAR_SA_KEY` w `.env`, `tools/check_secret.py` |
| `not started: no OKTA_CLIENT_SECRET and no CAR_SA_KEY` | brak klucza w ustawieniach | uzupełnij `.env` (część jednorazowa) |
| `Failed to resolve`, `Connect to ... failed` | brak połączenia z serwerem Kafki | krok 3 |
| `error adding trust anchors from file: /etc/pki/tls/certs/ca-bundle.crt` | biblioteka Kafki nie znalazła certyfikatów do logowania przez Auth0 | w kodzie brakuje poprawki `https.ca.location` (PR #3) |
| `SASL authentication` | Kafka nie przyjęła tokenu z Auth0 | po stronie Chronoracera: konfiguracja Auth0 / OAuth na brokerze |
| `Topic authorization failed` | auto nie ma prawa zapisu do tematu `data` | po stronie Chronoracera: uprawnienia (ACL) klienta auta |

### 6. Potwierdzenie w Chronoracerze

Jedyny prawdziwy dowód to dane `car-95` widoczne w Chronoracerze. Zielona kropka serwera w prawym
górnym rogu dasha nie wystarcza. Gdy serwer nie odpowiada, wiadomości czekają w pamięci (do 30 min
albo do 100 tys. wiadomości, czyli ok. 15 min jazdy). Dopiero potem pojawia się błąd, a do tego
czasu kropka może świecić na zielono.

### 7. Flagi i komunikaty operatora (droga powrotna)

Z włączoną wysyłką dash czyta też temat `event` i pokazuje kierowcy flagi i komunikaty operatora
(opis: `docs/architektura-pokladowa.md`, sekcja ⑦). W logu z kroku 5 powinna być druga linia:

```
I [kafka] operator messages: reading topic event from ingest.chronoracer.live:9094
```

Rekordy wysyła panel operatora w Telemetrii (szuflada DRIVER RADIO). Bez panelu do sprawdzenia służy
narzędzie, które wysyła jeden rekord ręcznie, z tymi samymi ustawieniami co dash (`config.py` i `.env`). Dash musi być w
trybie Jazda albo Wyścig, bo tylko tam komunikaty są widoczne.

```sh
./venv/bin/python tools/send_operator_message.py show yellow --text "Wypadek w zakręcie 3" --duration -1
./venv/bin/python tools/send_operator_message.py show box --text "BOX BOX"        # zniknie po 5 s
./venv/bin/python tools/send_operator_message.py clear all
```

Oczekiwany wynik: żółte pole z tekstem na całym ekranie zegarów; po drugim poleceniu brązowe pole,
a żółta flaga w pasku u góry; po trzecim same zegary. OK albo ESC na klawiaturze dasha chowa
komunikaty do paska.

Stan na 2026-11-16: to narzędzie i odbiór w dashu są sprawdzone testami automatycznymi i na
renderowanych ekranach (`tools/walk_menu.py`), ale jeszcze nie na prawdziwej Kafce. Nie wiadomo
też, czy konto auta ma na publicznym listenerze prawo zapisu do tematu `event`; jeśli nie,
narzędzie wypisze błąd dostarczenia, a rekord trzeba wysłać z sieci prywatnej albo z lokalnego
brokera (`KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=localhost:9092`).

`KAFKA_EVENTS_ENABLED=0` w `.env` wyłącza same komunikaty i zostawia wysyłkę.

### 8. Wyłączenie

```sh
./restart-dashboard.sh                    # bez flagi: wysyłka wyłączona
```

`--kafka` działa tylko do restartu Pi. Po restarcie autostart uruchamia dasha bez flag. Żeby
wysyłka włączała się sama po każdym starcie Pi (np. w dniu wyścigu, gdy Pi gaśnie z zapłonem),
odkomentuj w `.env` linię `KAFKA_ENABLED=1` i zrób `./restart-dashboard.sh`.
