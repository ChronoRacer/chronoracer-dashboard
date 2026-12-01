# The dashboard and Chronoracer

Everything that connects the dashboard to the team's other applications: sending measurements to Kafka, operator flags
and messages, starting the race from the car, the Auth0 secret. Settings with variable names are in
[`configuration.md`](configuration.md), the look of the flags on screen in [`usage.md`](usage.md), car data
in [`car-data.md`](car-data.md).

The contract documents listed below are in the `chronoracer` repository (next to this repository,
`../chronoracer/`). The dashboard code refers to them in comments; the server side is there.

## What connects the dashboard to Chronoracer

The dashboard is a client. It accepts no connections from outside. All three channels use
one Auth0 application (client credentials) and one secret.

| Direction | What | Protocol, address | Code in this repository | Document in `chronoracer` |
|---|---|---|---|---|
| car → server | every `sensor/*` reading as an Avro `SensorBatch` | Kafka, topic `data`, `KAFKA_BOOTSTRAP` | `backend/kafka/kafka_service.py`, `batcher.py`, `avro_codec.py`, `uplink.py` | `docs/component-kafka.md`, `core/avro/sensor_data.avsc` |
| server → car | operator flags and messages | Kafka, topic `event` | `backend/kafka/event_consumer.py`, `operator_message.py`, `backend/dash/operator_messages.py` | `docs/component-kafka.md` (section Driver display records) |
| car → server | starting the race and asking about its state | HTTPS, Relay at `RELAY_URL` | `backend/relay/`, `backend/menu/screens/server_race.py` | `docs/component-relay.md`, `relay/app/service.py` |
| car → Auth0 | token (client credentials) for Relay; for Kafka, librdkafka buys the token | HTTPS, `KAFKA_OAUTH_TOKEN_URL` | `backend/relay/client.py`, `backend/kafka/kafka_service.py` | `docs/component-okta.md`, `infra/contract/platform.json` |
| car → Google | the Auth0 secret from Secret Manager, using the car's service account key | HTTPS, Secret Manager REST | `backend/kafka/gcp_secret.py`, `tools/check_secret.py` | `infra/always-on/iam.tf`, `infra/contract/names.json` |
| local test | broker without TLS and without login | Kafka plaintext, `localhost:9092` | `backend/kafka/kafka_service.py` | `core/dev-only/dev-docker/kafka/docker-compose.yaml` |

The contracts also supply constants in the code: the topic names (`data`, `event`) and the Auth0 address from
`infra/contract/platform.json`, the Google project name and the secret name from `infra/contract/names.json`,
the 12-character limit on a sensor identifier and on the race ID (`component-kafka.md`, `relay/app/service.py`).

Telemetry (the operator application) and Core have no code of their own in the dashboard. The car touches Core
indirectly: Core reads the topic `data`, and Relay reports whether Core responds (`ready`, see below).
The operator sends flags from the Telemetry panel (`chronoracer/docs/component-telemetry.md`,
section Driver messages).

## Sending measurements (Kafka, topic data)

Ustawienia › Opcje aplikacji › "Wysyłka do Chronoracer" turns it on from the next start, or `KAFKA_ENABLED=1` in the
environment or `.env`, which wins over the menu (off by default). `bootstrap.py` then builds a `KafkaUplink`
(`backend/kafka/uplink.py`) and starts it in the background. Without the secret, or with wrong settings, the dash keeps
running and only does not send.

### What is sent

The producer (`KafkaTelemetryService`) subscribes on the bus to all `sensor/<key>` topics. Each
value gets a `time.time_ns()` timestamp at the moment it is published on the bus, so Core receives
the real sample times. Every reading is sent, not a periodic snapshot of the latest values.

Skipped (counter `skipped`): readings whose values cannot be converted to `float`, and keys
with no description in `backend/channels/definitions.py`.

The sensor identifier (`sensor_id` in the record and the Kafka message key) is the channel's `kafka_id` from
`definitions.py`. It usually equals the channel's `key`. It differs only where `key` does not fit
in 12 ASCII characters (the limit from `component-kafka.md`), e.g. `steering_angle` → `steer_angle`,
`wheel_speed_fl` → `wheel_fl`, `brake_pressure` → `brk_pressure`. Nothing but the producer uses
`kafka_id`.

### Batches

`SensorBatcher` (`batcher.py`) keeps one open batch for each sensor:

- a reading is added to the batch if it is no later than `MAX_WINDOW_NS` = 2 s after the first reading
  of the batch (the producer rule from the contract; Core rejects a negative delta and trusts the 2 s limit),
- otherwise (or when the clock went back and the delta would be negative) the batch is closed and the reading opens
  a new one.

Every `KAFKA_FLUSH_INTERVAL` (0.5 s by default) the `kafka-producer` thread empties the batcher: it sends the
closed batches and all open ones, one record per sensor that had readings in that
tick. In practice a batch therefore covers the readings of one tick, and the 2 s limit starts to matter only
with a longer tick.

### Avro schema

The record `com.chronoracer.sensor.SensorBatch`:

| Field | Type | Meaning |
|---|---|---|
| `sensor_id` | string | the channel's `kafka_id` |
| `timestamp` | long, `timestamp-nanos` | time of the first reading, ns |
| `readings` | array of `SensorReading` | `delta` (int, ns after the first reading, 0 to 2^31-1) and `value` (double) |

The schema is in `backend/kafka/sensor_data.avsc` and is a faithful copy of
`chronoracer/core/avro/sensor_data.avsc`; the test in `tests/kafka/test_codec.py` makes sure they are
identical (it compares with the file in the neighbouring repository). The encoding (`avro_codec.py`, `fastavro`) has no file header and no schema
registry prefix: just the record bytes, as Core reads them. A `delta` outside the int range causes a
`ValueError`, and the batch is then dropped (see below).

### Connection and security modes

`KAFKA_SECURITY` accepts exactly two values (in lower case):

| Value | librdkafka settings | Use |
|---|---|---|
| `sasl_ssl` (default) | `SASL_SSL`, `OAUTHBEARER`, method `oidc`; client id, secret and token address from `config.py`, `audience` in the SASL extensions | the race Kafka at `KAFKA_BOOTSTRAP` (default `ingest.chronoracer.live:9094`) |
| `plaintext` | only `bootstrap.servers` and `client.id` | a local broker from `chronoracer/core/dev-only/dev-docker/kafka`; no secret needed |

Any other value ends in the error `KAFKA_SECURITY must be sasl_ssl or plaintext`, and in the log
`[kafka] not started: ...`. For `sasl_ssl`, a missing client id, secret, token address or
audience also gives `not started`.

librdkafka itself buys and renews the Auth0 token. So that its HTTPS connection to Auth0 can find the certificates, the dashboard
passes `https.ca.location` from the first existing file in the list: `/etc/ssl/certs/ca-certificates.crt`
(Debian, Raspberry Pi OS), `/etc/pki/tls/certs/ca-bundle.crt`, `/etc/ssl/cert.pem` (macOS).

`KAFKA_CLIENT_ID` (default `electra-` + `CAR_KEY`, i.e. `electra-car-95`) is the Kafka client
identifier. The car does not add its name to the data: the record has only `sensor_id`.

Producer settings (`build_producer_config`): compression `lz4`, `linger.ms` 50, queue of 100000
messages, `message.timeout.ms` 1800000 (30 min), idempotence off (the guarantee is at least once;
writes to the Chronoracer database are idempotent).

### No network, and errors

The dash also starts without a network. The producer is created only after the secret is obtained (see
[Auth0 secret](#auth0-secret)); until then `KafkaUplink` retries the read every `KAFKA_SECRET_RETRY_S`
(30 s) and the dash works without sending. Missing secret settings (neither `OKTA_CLIENT_SECRET` nor `CAR_SA_KEY`)
are final: the uplink is not created at all, and the log says `[kafka] not started: no OKTA_CLIENT_SECRET
and no CAR_SA_KEY ...`.

When the broker is unavailable, librdkafka retries the connection itself and keeps messages in memory:

- up to 100000 messages in the queue and up to 30 minutes for each (`message.timeout.ms`),
- the queue is not written to disk; it is lost when the application restarts.

When the queue is full, `produce` raises `BufferError`: the batch is dropped (counter `dropped`),
and the log says `N batches dropped, send queue full`. Any other `produce` error also drops the batch
(`produce failed: ...`). A message not delivered within 30 minutes increments `delivery_errors`
(`delivery failed: ...`). Warnings from the producer are limited to one per 10 s. librdkafka's own errors
(DNS, TLS, login) are written by it to stderr, so they end up in `app.log`, but the dashboard code does not count them.

When the application shuts down (SIGTERM, SIGINT), the producer sends what it has collected since the last tick and waits
up to 10 s for the rest to be delivered (`stopped with N messages undelivered` on failure).

### Link state on the dash

The server dot in the status bar (`backend/dash/viewmodels/connectivity.py`, `serverConnected`) refreshes every
2 s and is green when `link_state()["healthy"]` is true, otherwise red. A healthy
link means: the producer is running and for the last 30 s there was no dropped batch or delivery error.
So it is also red with `KAFKA_ENABLED=0`, before the secret is obtained and after the producer has stopped.

A green dot does not prove that the data arrives. An error appears only after a batch is dropped or after
30 minutes pass for a message in the queue, so with no network the dot can stay green until
the queue fills up. The other dot in the bar is Wi-Fi (network name from `iwgetid`, signal strength from
`iwconfig wlan0`, every 5 s); it is a separate indicator.

## Auth0 secret

The client id, token address and audience are public contract values, constants in `config.py`. Only the client
secret is private. The code looks for it in this order (`config.py`, `backend/kafka/uplink.py`):

1. `OKTA_CLIENT_SECRET` in the environment (laptop),
2. a gitignored `secrets_local.py` in `backend/` or next to `config.py`, with the variable `OKTA_CLIENT_SECRET`,
3. Secret Manager, when `CAR_SA_KEY` is set (car).

When `KAFKA_SECURITY=plaintext`, the secret is not needed (the uplink uses a dummy).

`CAR_SA_KEY` is the path to a JSON file with the key of the car's service account (`chronoracer-car@...`),
kept outside the repository. `backend/kafka/gcp_secret.py` does not use Google libraries. It makes two
HTTPS calls:

1. it signs a JWT with the private key from the file (RS256, valid 600 s; `iss` = `client_email`, scope
   `cloud-platform`, `aud` = `token_uri`) and exchanges it for an access token (`jwt-bearer`),
2. it reads `versions/latest` of the secret `OKTA_SECRET_NAME` (`chronoracer-okta-oauth`) in the project
   `GCP_PROJECT` (`chronoracer`) through the Secret Manager REST API.

The timeout of each call is 10 s. According to `infra/always-on/iam.tf` the car's account can read
only this one secret, so the secret does not have to be stored on the Pi. The producer reads it once at start
(a change in Secret Manager takes effect after the next dash start). On an error or an empty secret,
it retries after `KAFKA_SECRET_RETRY_S`.

### tools/check_secret.py

It shows step by step the same path as the application, with every request and response; secrets and
tokens are masked.

```sh
./venv/bin/python tools/check_secret.py /path/to/car-sa.json
./venv/bin/python tools/check_secret.py            # CAR_SA_KEY from the environment, and second from .env
./venv/bin/python tools/check_secret.py --show     # secret and tokens in full
```

Exit code 0: the car will get the secret. 1: the key cannot be loaded or the read failed (the message
gives the cause: network, wrong key, missing permissions). 2: no key given. `--show` prints the secret
in the clear, so do not use it on a shared screen or in a log that someone will see.

## Operator flags and messages (Kafka, topic event)

With the uplink enabled (`KAFKA_ENABLED=1`) the dash also reads the topic `event` and shows the driver the operator's flags and
messages. The screen rules (what goes on the whole screen, what in the strip, how to hide them) are described in
[`usage.md`](usage.md); here is the record's path from Kafka to the bus.

"Flagi i komunikaty operatora" in Ustawienia › Opcje aplikacji (`KAFKA_EVENTS_ENABLED=0`) turns off only the messages and
leaves the uplink. The consumer is created right after the
producer, with the same secret and the same login. If it cannot be built, the log says
`[kafka] operator messages not started: ...`, and the producer keeps running.

### Consumer

`OperatorEventConsumer` (`event_consumer.py`) in the `kafka-events` thread reads the topic `KAFKA_EVENT_TOPIC`
(`event`), waiting up to 0.5 s for a record:

- every application start is a new consumer group (`<client id>-events-<12 hex characters>`) that
  starts from the end of the topic (`auto.offset.reset=latest`) and commits nothing
  (`enable.auto.commit=false`). A restarted dash does not replay old flags,
- the topic also holds records from other senders (analysis alarms, Relay events, text without JSON structure);
  they are not an error, they are just skipped (counter `skipped`).

### Which records are accepted

The decoder (`operator_message.py`, function `decode`) accepts a record only if it meets the contract
from `chronoracer/docs/component-kafka.md` (section Driver display records):

| Part | Rule |
|---|---|
| key | ASCII text: the type in capital letters `YELLOW`, `RED`, `GREEN`, `BLUE`, `SAFETY`, `CHECKERED` (flags), `BOX`, `PACE`, `MSG` (messages) or `ALL` |
| value | UTF-8, a JSON object |
| `action` | `"show"` or `"clear"`; any other value: skipped |
| `ALL` | only with `"action": "clear"` |
| `text` | text without control characters, up to 200 characters after trimming spaces; required and non-empty for `BOX`, `PACE`, `MSG`; optional for flags (empty by default) |
| `duration_s` | an integer (not `true`/`false`): `-1` (until cleared) or from 1 to 3600; 5 by default; ignored with `clear` |

A record that breaks any rule is silently skipped; nothing goes back to the sender.

Examples:

```
key YELLOW   value {"action": "show", "text": "Wypadek w zakręcie 3", "duration_s": -1}
key RED      value {"action": "show", "duration_s": 30}
key YELLOW   value {"action": "clear"}
key ALL      value {"action": "clear"}
```

### Late records

The Pi clock is not reliable (no battery, start without a network), so lateness is not computed
from the wall clock. The consumer compares the record's time in Kafka (`CreateTime`) with the moment of receipt on
the monotonic clock and treats the smallest difference seen so far as "on time" (class `Lateness`);
a record's lateness is its difference minus that value. The first received record thus sets the
reference point. A record without a time in Kafka counts as not late.

A `show` record with a duration (`duration_s` from 1 to 3600) that is late by more than
`OPERATOR_MESSAGE_MAX_LATE_S` (10 s by default) is skipped (counter `late`, log
`operator messages: <type> skipped, N s late`). A `show` until cleared (`-1`) and every `clear` take effect
regardless of lateness.

### A record as a command on the bus

An accepted record becomes an object from `backend/dash/operator_messages.py` and is published on the
bus as `event/operator_command`:

| Record | Command |
|---|---|
| `show` | `Show(type, text, duration_s)` |
| `clear` with a type key | `Clear(typ)` |
| `clear` with the key `ALL` | `ClearAll()` |

From there `MessageBoard` takes over (rules: a newer message replaces one of the same type, the newest
takes the screen, the rest go to the strip) and `backend/dash/viewmodels/operator_messages.py`. Read errors from
Kafka (counter `errors`) go to the log as `operator messages: ...`, at most once per 10 s.

### Sending a record by hand: tools/send_operator_message.py

It sends one record to the topic `event` without the operator panel. It takes the connection from `config.py` and from `.env`
next to `start-dashboard.sh`. A record that the dash would skip is rejected before sending (code 2).

```sh
./venv/bin/python tools/send_operator_message.py show yellow --text "Wypadek w zakręcie 3" --duration -1
./venv/bin/python tools/send_operator_message.py show box --text "BOX BOX"       # 5 s, default
./venv/bin/python tools/send_operator_message.py show red --duration 30          # flag without text
./venv/bin/python tools/send_operator_message.py clear yellow
./venv/bin/python tools/send_operator_message.py clear all
```

Types: `yellow red green blue safety checkered` (flags) and `box pace msg` (messages). `--duration` is
the seconds on the driver's screen, from 1 to 3600, or `-1` until cleared. Against a local broker:

```sh
KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=localhost:9092 ./venv/bin/python tools/send_operator_message.py clear all
```

The tool waits up to 10 s for the broker's acknowledgement (`acks=all`) and uses the client identifier
`<KAFKA_CLIENT_ID>-tool`. Exit code: 0 written, 1 delivery error, 2 invalid record or
settings. The counterpart in the operator application is the Driver radio drawer in Telemetry
(`chronoracer/telemetry/src/client/components/DriverPanel.tsx`).

## Starting the race from the car (Relay)

The page "Ustawienia › Serwer wyścigu" (Settings › Race server) (`backend/menu/screens/server_race.py`) asks Relay to start a race
on Chronoracer and shows how far along the server is. It works regardless of `KAFKA_ENABLED`.
It is available only when the car has the Auth0 secret from `OKTA_CLIENT_SECRET` (also `secrets_local.py`) or
`CAR_SA_KEY`; without them the entry in "Ustawienia" (Settings) is grey with the label "niedostępne" (unavailable), and the log says
`[relay] the race cannot be started from the car: ...`. Note: this rule does not depend on
`KAFKA_SECURITY`, so even with `plaintext` a secret or a key is needed.

The Relay address: `RELAY_URL` (default `https://relay.chronoracer.live`). The contract: `chronoracer/docs/component-relay.md`.

### Token

Relay accepts any Auth0 token for its audience, and the devices on the track share one Auth0
application (`chronoracer/docs/component-okta.md`), so the car uses the same client id and secret as
for Kafka. `AccessToken` (`backend/relay/client.py`) sends a POST request to `KAFKA_OAUTH_TOKEN_URL`
(JSON: `client_id`, `client_secret`, `audience`, `grant_type=client_credentials`, timeout 10 s) and
keeps the token until 60 s before it expires. A 401 response from Relay makes it forget the token.
Status polling does not buy new tokens, because Auth0 counts issued tokens. The secret from Secret Manager
is read only when a token is needed.

### Two requests

`RelayClient` knows only two calls, both with the header `Authorization: Bearer <token>`:

| Call | Body | Response |
|---|---|---|
| `GET {RELAY_URL}/race/status` | none | `{"raceId": null}` with no active race, otherwise the race with `phase`, `ready`, `unhealthy`, `lastError` |
| `POST {RELAY_URL}/race/start` | `{"raceId", "initialDriverId", "config": {}}` | immediately `phase: "starting"`; setting up takes a few minutes |

Errors turn into one short line for the driver (`RelayError`), the technical cause goes to the
log (`[relay] status: ...`, `[relay] start <id>: ...`). Texts: `Nie ma sekretu Auth0`, `Brak połączenia
z Auth0`, `Auth0 nie wydało tokenu (<status>)`, `Brak połączenia z serwerem`, `Serwer nie przyjął tokenu
auta (401)`, `Błąd serwera (<status>)`. Relay refusals with a `detail` field: `race cannot be started in its
current state` → `Wyścig już trwa na serwerze`, `raceId does not match the active race` → `Na serwerze
trwa inny wyścig`, `raceId already exists` → `To ID wyścigu było już użyte — spróbuj za minutę`;
any other refusal → `Serwer odmówił: <detail>`.

After a 409 refusal the car asks about the state, to show which race stands in the way.

### Identifiers (`backend/relay/ids.py`)

The driver types nothing; both IDs are created in the car. Relay accepts 1 to 12 characters: lower-case letters,
digits, `-` and `_`, starting with a letter or a digit (`chronoracer/relay/app/service.py`), and a race
ID can be used only once.

- **Race ID**: from the local clock, `r%m%d-%H%M`, e.g. `r1124-1405` for 24 November, 14:05. It changes
  every minute. A failed race keeps its ID: Relay retries a start only under the ID of the active race.
- **Driver ID**: from the name of the active driver profile. The characters are reduced to the Relay alphabet
  (diacritics removed, `ł`→`l`, `ø`→`o`, `ß`→`ss`, lower case, each sequence of
  other characters becomes `-`), trailing `-` and `_` are trimmed, the result has at most 12 characters.
  `Miłosz` gives `milosz`, `Jan Kowalski` gives `jan-kowalski`. When nothing is left of the name: `driver`.

### What the page shows

What the driver does on this page is described in [`usage.md`](usage.md#race-server). The line "Stan na
serwerze" (state on the server) translates the Relay response like this:

| Race state | Text |
|---|---|
| no response | `sprawdzam…` or the cause of the error |
| no active race | `brak aktywnego wyścigu` |
| `starting` | `<id> · startuje (kilka minut)` |
| `applied`, `ready` | `<id> · gotowy, auto może wysyłać dane` |
| `applied`, without `ready` | `<id> · postawiony, czeka na Core` |
| `failed` | `<id> · start się nie udał` with the cause from `lastError` |
| `stopping`, `exporting`, `destroying` | `<id> · zatrzymywanie`, `<id> · eksport danych`, `<id> · usuwanie serwera` |

After entering the page the car asks about the state, and when the server is on its way (there is a race, not `failed`, not yet
`ready`), it asks by itself every 10 s. The result of the start appears as the toast `Wyścig <id> startuje` or the dialog
"Nie uruchomiono wyścigu" (race not started) with the reason. Next to the entry in "Ustawienia" the last known state is visible.

### What the car cannot do

The client has no request to stop the race: stopping (exporting the data and releasing the machines) is done by the
operator, e.g. with the script `chronoracer/curls/relay/cli.py` (item "Graceful stop", `POST /race/stop`).
Without it the server stays on.

## Checking the connection on the Pi

You run the commands on the Pi in the repository directory (also over SSH). Set the secret first
([Auth0 secret](#auth0-secret)); in `.env` next to `start-dashboard.sh` there is usually `CAR_SA_KEY=...`.

1. **Secret:**
   ```sh
   ./venv/bin/python tools/check_secret.py
   ```
   Code 0 means the car will get the secret.
2. **Network:**
   ```sh
   iwgetid                          # which Wi-Fi network the Pi is connected to
   getent hosts google.com          # whether there is internet
   ```
3. **Kafka address** (default `ingest.chronoracer.live`, port 9094; the name exists only when the
   race server is up):
   ```sh
   getent hosts ingest.chronoracer.live                            # empty = the Pi does not know the address
   timeout 5 bash -c '</dev/tcp/ingest.chronoracer.live/9094' && echo "9094 open"
   ```
   When `getent` returns nothing, see what public DNS sees:
   ```sh
   curl -s 'https://dns.google/resolve?name=ingest.chronoracer.live&type=A'
   ```
   `"Status":3` (NXDOMAIN) means the address does not exist: the race server is not up (state
   on the page "Serwer wyścigu" (Race server)). If the response has an `"Answer"` with an address and `getent` is still silent, the Pi
   is asking the network's DNS, which does not return the address. You can then set a public DNS in the connection:
   ```sh
   sudo nmcli connection modify "<network name>" ipv4.dns "1.1.1.1 8.8.8.8" ipv4.ignore-auto-dns yes
   sudo nmcli device reapply wlan0
   ```
4. **Start with the uplink:**
   ```sh
   ./restart-dashboard.sh --kafka
   ```
5. **Log:**
   ```sh
   tail -f app.log | grep -a --line-buffered kafka
   ```
   `-a` is needed because `grep` sometimes treats `app.log` as a binary file. Every log line has the date,
   the time and a level letter (`backend/app/logsetup.py`). A working uplink is one line (and a second one
   when operator messages are on), with no warnings after them:
   ```
   2026-11-24 14:05:01 I [kafka] producer started → ingest.chronoracer.live:9094 topic data, flush every 0.50s
   2026-11-24 14:05:01 I [kafka] operator messages: reading topic event from ingest.chronoracer.live:9094
   ```
   Warnings from the dashboard code (`W [kafka] ...`):

   | Warning | Meaning |
   |---|---|
   | `client secret unavailable, retrying in 30s: <error>` | reading the secret from Google failed: network, `CAR_SA_KEY`, permissions; check `tools/check_secret.py` |
   | `client secret empty, retrying in 30s` | the read returned an empty secret |
   | `not started: no OKTA_CLIENT_SECRET and no CAR_SA_KEY ...` | no source of the secret is set |
   | `not started: <error>` | wrong settings (e.g. `KAFKA_SECURITY`, a missing login element); a retry changes nothing |
   | `operator messages not started: <error>` | the flag consumer was not created; the uplink works |
   | `N batches dropped, send queue full` | the librdkafka queue is full: the broker has been unavailable too long |
   | `produce failed: ...`, `delivery failed: ...` | the batch was dropped or not delivered within 30 min |

   Network, TLS and broker login errors (DNS, token refusal, missing topic permissions) are written by
   librdkafka itself to stderr, so you will find them in `app.log`, but they have no `[kafka]` prefix.
6. **Confirmation:** the only real proof is the data visible on the Chronoracer side
   (`sensor_id` = the channel's `kafka_id`). The green server dot is not enough (see above).
7. **Turning the uplink off:** `./restart-dashboard.sh` without the flag. `--kafka` lasts until the Pi restarts;
   to make the uplink turn on by itself, turn on Ustawienia › Opcje aplikacji › "Wysyłka do Chronoracer"
   ([`configuration.md`](configuration.md#launcher-scripts)).

## Local test without the cloud

A laptop with Docker is enough for the test: a local broker without TLS and login, and the simulator profile
that replaces the car and the RaceBox (`cars/symulator.json`, the `sim` source in `backend/data_sources/sim/`).

1. **Broker.** The file `chronoracer/core/dev-only/dev-docker/kafka/docker-compose.yaml` (in the `chronoracer`
   repository) starts Kafka on `localhost:9092` and the Kafka UI management interface on
   `localhost:8080`:
   ```sh
   docker compose -f ../chronoracer/core/dev-only/dev-docker/kafka/docker-compose.yaml up
   ```
   The broker advertises the address `localhost:9092`, so a client on the same machine connects to it. A Pi would have to
   get a broker with the laptop's advertised address (`KAFKA_ADVERTISED_LISTENERS` in this file).
2. **Dash with the simulator and the uplink:**
   ```sh
   CAR_PROFILE=symulator KAFKA_ENABLED=1 KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=localhost:9092 \
     ./venv/bin/python -u main.py
   ```
   On a laptop without a panel and keyboards from `/dev/input` add `INPUTS=window DASH_WINDOWED=1`
   (see [`configuration.md`](configuration.md)). With `plaintext` no secret is needed.
   The simulator publishes the channels from `backend/data_sources/sim/channels.py` (`SENSOR_KEYS`) as values
   wandering within the channel's range, plus GPS frames; the rate is set by `SIM_SENSOR_HZ` (6 by default) and
   `SIM_GPS_HZ` (25). Higher Hz load the bus and the uplink; the values then also wander faster
   (one random step per sample).
3. **Data on the broker:** in Kafka UI the topic `data`, the keys are the channels' `kafka_id`. The content is binary
   (Avro without a header); in Python it is read by `avro_codec.decode` from `backend/kafka/avro_codec.py`.
4. **Flags:** with the dash running (mode "Jazda" or "Wyścig" (drive or race), the messages are visible only there):
   ```sh
   KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=localhost:9092 \
     ./venv/bin/python tools/send_operator_message.py show yellow --text "Test" --duration 10
   ```
   The operator panel in Telemetry (`chronoracer/telemetry`) sends the same records; how to start it
   is described in `chronoracer/telemetry/README.md`, and the contract in `chronoracer/docs/component-telemetry.md`.

Test without a broker: `tests/data_sources/sim/test_kafka_uplink.py` runs the simulator through the real producer
with a dummy Kafka client and checks the keys, the schema and the timestamps (`./venv/bin/python -m pytest tests/data_sources/sim tests/kafka tests/relay`).
