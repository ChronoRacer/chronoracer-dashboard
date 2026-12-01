# Using the app

This document describes how to start the dash and how to use it, in the car or at a desk.
How it works inside: [`architecture.md`](architecture.md). Where the car data comes from:
[`car-data.md`](car-data.md). Sending to Chronoracer and operator flags:
[`chronoracer.md`](chronoracer.md). All settings and startup flags:
[`configuration.md`](configuration.md). The whole in short: [`../README.md`](../README.md).

## Starting the app

### In the car

In the car the app is started from the labwc autostart by the `start-dashboard.sh` script. There is
nothing to do. The script:

- starts from the directory it lives in and does nothing if the dash is already running (it does not start a second copy);
- reads the `.env` file next to it (plain `NAME=value` lines, a file kept out of git);
- runs `./venv/bin/python -u main.py` and, when the app exits, starts it again after 2 s,
  as long as the labwc session lasts;
- writes the log to `app.log` in the app directory (every line has a date, a time and a level letter).
  At every (re)start an `app.log` larger than 5 MB moves to `app.log.1`, the existing
  `app.log.1` to `app.log.2`, older ones disappear. Live view: `tail -f app.log`.

The flags of `start-dashboard.sh` concern only sending to Chronoracer:

```sh
./start-dashboard.sh --kafka      # send data to Chronoracer
./start-dashboard.sh --no-kafka   # do not send
```

Without a flag, `KAFKA_ENABLED` from `.env` or from the environment decides; when it is missing, Ustawienia › Opcje
aplikacji › "Wysyłka do Chronoracer" does (off until it is turned on there).
Any other flag ends the script with a usage message. Where to get the Kafka secret:
[`chronoracer.md`](chronoracer.md).

`restart-dashboard.sh` stops the startup loop and the app (SIGTERM, forced after 10 s), then
starts `start-dashboard.sh` again. This makes a new `.env` and new code take effect; just
killing the app is not enough, because the loop would start it with the old settings. It also works over
SSH.

```sh
./restart-dashboard.sh              # like autostart, no flags
./restart-dashboard.sh --kafka      # flags go to start-dashboard.sh
```

The script waits up to 20 s for the app to start and prints its log. The flags of the previous run are not
remembered: a restart without a flag uses the default settings. Both scripts work only in a labwc session
(without it they exit at once), so on a laptop the app is started directly.

The app starts at the start screen and the main menu. Until you enter "Jazda" (drive) or "Wyścig" (race),
nothing measures laps and no session is open.

### On a laptop, without the car

```sh
python3 -m venv venv && venv/bin/pip install -r requirements.txt     # once

CAR_PROFILE=symulator INPUTS=window DASH_WINDOWED=1 ./venv/bin/python main.py   # 1280×400 window
CAR_PROFILE=symulator INPUTS=window ./venv/bin/python main.py                   # full screen
```

| variable | what it does |
|---|---|
| `CAR_PROFILE=symulator` | selects the car "Symulator (biurko)" (simulator, desk): one source pretends to be the car and the RaceBox. Channel values move randomly within their ranges, the position circles on a circle of 30 m radius |
| `INPUTS=window` | takes keys from the app window (table in the next section); in the car it is `keyboard` |
| `DASH_WINDOWED=1` | a plain 1280×400 window with a title bar that can be stretched; without this variable the dash takes the whole screen |

The picture is always the one from the car panel, 1280×400. In a larger window or on a larger screen it is
scaled up uniformly and centred, and the background fills the rest of the window.

Closing: Ctrl+C in the terminal where the app runs (also SIGTERM) ends it cleanly; on macOS
Cmd+Q works too. A window started with `DASH_WINDOWED=1` can also simply be closed; a full-screen dash has no
close button.

Without `CAR_PROFILE` the app uses the car remembered in the "Samochód" (car) menu, and when there is none, the Corolla
(`corolla_hev`). On a laptop without an OBD adapter the main menu then shows "brak danych z auta" (no data from the car).

## Keys

The dash has no touch screen. Everything is done with the arrows, OK, ESC and the Menu key. The app
knows only these actions:

| action | meaning |
|---|---|
| `Up` `Down` `Left` `Right` | arrows |
| `OK` | confirm, open |
| `Cancel` | go back, cancel |
| `Menu` | the Tab key from the hints (ends the drive, saves, "done") |
| `config:+1` `config:-1` `config:<n>` | next, previous, n-th (from 0) gauge layout |
| `text:<char>` `text:space` `text:backspace` | a typed character, space, Backspace |

### Car keyboard (`INPUTS=keyboard`)

The app reads keys straight from `/dev/input` (all connected keyboards at once, also ones plugged in
later), regardless of which window has focus. The user must belong to the `input` group.
Holding a key counts once.

| key | action |
|---|---|
| ↑ ↓ ← → (arrows only; numeric 8 2 4 6 do nothing) | Up, Down, Left, Right |
| Enter, KP Enter, KP 5 | OK |
| Esc, KP 0 | Cancel |
| Tab, KP + | Menu |
| KP 7 / KP 9 | previous / next gauge layout |
| letters a–z | text (capital with Shift or CapsLock) |
| right Alt + a c e l n o s x z | ą ć ę ł ń ó ś ź ż (with Shift or CapsLock: Ą Ć Ę Ł Ń Ó Ś Ź Ż) |
| digits 1–0 in the top row | text (with Shift: `! @ # $ % ^ & * ( )`) |
| `- = [ ] ; ' ` \ , . /` | that character, US layout (with Shift: `_ + { } : " ~ \| < > ?`) |
| Space, Backspace | space, Backspace |

### Window (`INPUTS=window`)

The same keys, but from the app window:

| key | action |
|---|---|
| ↑ ↓ ← → | Up, Down, Left, Right |
| Enter, Return, Enter on the numeric keypad, 5 on the numeric keypad | OK |
| Esc, 0 on the numeric keypad | Cancel |
| Tab, + on the numeric keypad | Menu |
| 7 / 9 on the numeric keypad | previous / next layout |
| Space, Backspace | space, Backspace |
| any other key | the character typed by the system keyboard layout |

The rest of the numeric keypad does nothing, holding a key counts once.

### What the keys mean on screen

- Where there is no text field, letters and characters are ignored (they will not switch anything while driving),
  Backspace works like ESC, and digits 1–8 select the gauge layout with that number.
- In a text field the typed character counts. A name can also be entered with the numeric keypad alone:
  ↑↓ select a character, → adds it, ← deletes the last one, OK saves, ESC cancels.
- The hint line under every screen shows the keys that work on it. "Tab" in it is the Menu key;
  + on the numeric keypad does the same.

## Main menu and screens

The main menu is six tiles; ←→ (or ↑↓) moves the selection, OK opens. ESC and Tab do nothing
here. The tiles are numbered 1–6, but digits do not select tiles.

| tile | caption | what for |
|---|---|---|
| Jazda | Zegary i mapa, zapis jazdy | gauges without lap timing |
| Wyścig | Wybór toru, okrążenia i sektory | gauges with lap timing on the selected track |
| Tory | Lista, nagrywanie | tracks in the car |
| Samochód | name of the current car | choosing the car |
| Sesje | Zapisane jazdy i wyścigi | list of sessions |
| Ustawienia | Profil, układy zegarów, progi | driver profile, layouts, alarm thresholds, night mode, race server, app options |

Above the tiles is a status line:

- on the left the car name;
- "dane z auta" (green dot) or "brak danych z auta" (red): whether any car data source
  delivered a reading in the last 5 s;
- "GPS fix · N sat." (green) or "GPS bez fixa · N sat." (red). A fix counts only when
  the GPS source is currently delivering data;
- when a sensor alarm is active, a bar "⚠ Alarm: <name>: <value>" (the oldest of the active ones), red-bordered
  like the alarm badges on the gauges, takes the
  place of the header line with "Menu" and the time.

### Jazda and Wyścig (drive and race)

**Jazda**: OK on the tile opens the gauges at once. It asks nothing and does not measure laps.

**Wyścig**: OK on the tile shows the list of tracks (columns Tor, Długość, Sektory; at the side Auto, Długość,
Sektory and the track map). The car is the one selected in "Samochód"; it is not asked about. ↑↓ selects a track, OK
starts the race on it at once, ESC goes back. When there are no tracks, the screen says "Brak torów. Dodaj tor w
zakładce Tory."

On the gauges (hint: "↑↓ układ · 1–8 układ o numerze · ESC zakończ") the keys do only three
things:

1. switch the gauge layout (↑ previous, ↓ next, KP 7 / KP 9, digits 1–8);
2. acknowledge an alarm or an operator message (OK or ESC, when one is waiting), and put the alarm badges
   back on the bar (↓, while there is a badge: it does this instead of switching the layout);
3. ask about the end (ESC, when nothing is waiting, or Tab).

The gauges are not edited here and no settings are changed. OK, when nothing is waiting, does nothing.

**End**: the question "Zakończyć jazdę?" or "Zakończyć wyścig?" with the comment "Sesja zostanie
zapisana." The answers are Tak and Nie, ←→ switches, OK confirms, Nie is selected by default, ESC is
also Nie. After "Tak" you return to the main menu and see a short message: "Zapisano jazdę · czas" or
"Zapisano wyścig · czas · liczba okrążeń · najlepsze". Closing the app during a drive also ends the
session. Whether the session goes to disk is described in the section "Sessions".

**Race strip** (52 px above the gauges, only in Wyścig):

- "okr." and the lap number (— before the start);
- until the first crossing of the start/finish line the text "Przejedź linię start/meta"; the first crossing
  starts lap 1;
- then the current lap time, "ostatnie", "najlepsze" and "delta" (to the best lap, with a
  plus or minus). On a new record "najlepsze" glows green for 2 s;
- on the right the sector fields S1, S2, … (the number of sectors of the track): filled with the sector time from this
  lap, a frame on the current one (with the time from the previous lap), the dimmed time of the previous
  lap for those still ahead.

A lap shorter than `GPS_MIN_LAP_TIME` (10 s) is rejected, and a repeated crossing of the same line
within `GPS_CROSSING_COOLDOWN` (15 s) does not count ([`configuration.md`](configuration.md)).

In the top right corner of the gauges there are two indicators: the Wi-Fi range bars and the dot of the connection to
Chronoracer (green when the link works, red otherwise, also when sending is off).

## Gauges

The gauges screen has three slots side by side. Each shows one module:

| module | what it shows |
|---|---|
| Pojedynczy (module 1) | one channel on an arc indicator with markers of the warning and alarm thresholds |
| Pojedynczy (module 2) | one channel as a large number |
| Dwa kanały | two channels one above the other |
| Cztery kanały | four channels |
| Sześć kanałów | six channels |
| Opony | pressure of the four tires (FL, FR, RL, RR, in bar); no settings |
| Mapa | an OpenStreetMap map with the car position from GPS; in the corner the fix state and coordinates; no settings. The map tiles are downloaded from the internet |

A channel without a fresh reading shows "—". A value that has crossed the `warning` threshold changes colour on
the indicators (see "Sensor alarms").

A **layout** is a set of three modules together with the channels chosen in them. Each driver profile has
its own layouts (at most 8). While driving and racing you switch the layout with keys: ↑ previous, ↓
next (the last wraps around to the first), KP 7 / KP 9, digits 1–8 select the layout with the given number
(a non-existent number is ignored). ↓ has an exception: while an alarm is a badge at the bottom, it puts the
badges back on the bar instead of changing the layout.

**Editing layouts** is possible only in Ustawienia › Układy zegarów, never while driving:

- the list shows the number, name and modules of every layout; the active one is highlighted. OK on a layout
  opens a menu: "Edytuj zegary" (edit gauges), "Zmień nazwę" (rename), "Usuń układ" (delete layout) (the last layout cannot be
  deleted);
- "+ Nowy układ" (new layout) creates a copy of the active layout (default name "Układ N") and makes it active;
- a layout name has at most 20 characters and cannot repeat the name of another layout of that profile;
- "Edytuj zegary" shows the layout live with editing on. At rest OK selects a slot, ←→ changes the
  slot, ↑↓ changes the module, OK opens the module's channel list and ESC goes back to rest. In the list
  ↑↓ picks the channel; in Dwa kanały ←→ switches between the upper and the lower gauge, in Cztery
  kanały ←→ selects one of the four cells, in Sześć kanałów ↑↓ selects the row and ←→ changes its
  channel. OK or ESC closes the list. ESC at rest saves the layout and exits ("Zapisano układ").
  Layouts are not switched in the editor. The Opony and Mapa modules have no list: OK on them opens
  nothing.

**Driver profile** (Ustawienia › Profil kierowcy): a list of profiles, the active one marked "aktywny".
OK on a profile gives "Ustaw jako aktywny" (set as active) and "Usuń profil" (delete profile). You cannot delete the active profile or
"Default". "+ Nowy profil" (new profile) asks for a name (at most 20 characters, no duplicates). Deleting a profile
also deletes its layouts (the question "Usunąć profil?").

**Night mode** (Ustawienia › Tryb nocny): OK toggles "włączony" / "wyłączony". The whole screen, menu and
gauges, is then dimmed (by an overlay; the app does not control the panel backlight). The setting
is remembered.

**App options** (Ustawienia › Opcje aplikacji): how the car's computer starts. Each line says what the
option is set to:

| line | what | values |
|---|---|---|
| Zapis danych z czujników | every sensor value of a drive or race to `drives.db` (`DRIVE_STORE_ENABLED`) | wł. / wył. |
| Wysyłka do Chronoracer | readings to the race server (`KAFKA_ENABLED`) | wł. / wył. |
| Flagi i komunikaty operatora | the operator's flags and messages, with the sending on (`KAFKA_EVENTS_ENABLED`) | wł. / wył. |
| GPS RaceBox | the RaceBox source (`RACEBOX_ENABLED`) | wł. / wył. |
| Wysyłka do Chronoracer co | seconds between sends (`KAFKA_FLUSH_INTERVAL`) | 0,25 / 0,5 / 1 / 2 s |
| Komunikat operatora spóźniony do | a timed message that comes later is not shown (`OPERATOR_MESSAGE_MAX_LATE_S`) | 5 / 10 / 30 / 60 s |

OK on a wł./wył. line switches it; OK on the other two opens their list, with the current value marked
"ustawione". A change is saved at once (`state/app_options.json`) and works from the next start: until
then the line says "po restarcie", and the side of "Uruchom ponownie" says how many changes wait. "Uruchom
ponownie" asks "Uruchomić ponownie?" (preselected "Nie") and restarts the app. An option set in `.env` or by
a launcher flag wins over the menu: its line is greyed out with "ustawione przy starcie".

## Sensor alarms

- An alarm appears when a channel reaches the `alarm` threshold: a value too high or, for channels such as
  oil and tire pressure, too low.
- On the gauges a new alarm is a red bar at the top with the channel name (in capital letters) and the value,
  and a red glow on the edges of the screen. With several alarms waiting the bar changes channel every 2.5 s.
- **OK or ESC** acknowledges the alarm: it leaves the bar and becomes a red badge "⚠ name" at the bottom of
  the screen, where it stays for as long as the alarm lasts; the glow stays too. This does not end the drive:
  ESC, when an alarm is waiting on the bar, only acknowledges it.
- **A later alarm** comes up on the bar alone. The badges of the other alarms stay at the bottom, and after OK
  the new alarm joins them.
- **An alarm back within a minute.** When a value has come back and the same channel goes into alarm again
  within 60 s, the bar does not slide in again: the alarm is a badge at once. When those 60 s are over and it
  still lasts, unacknowledged, it moves to the bar. A badge takes no key: OK and ESC do what they do without
  an alarm.
- **↓ on plain gauges** puts every badge back on the bar: the acknowledged alarms and the ones kept off the bar.
- An alarm lasts until the value passes the threshold by 2% of the threshold (at least 0.1), so it does not flicker at the limit.
- An acknowledged alarm also ends when its channel stops reporting: after 30 s without a reading (10 minutes
  for tire pressure), the moment its gauge shows "—".
- The `warning` threshold triggers nothing, it only colours the value on the indicators.
- The main menu shows "Alarm: <name>: <value>" for the oldest alarm that is active, acknowledged or not.

**Thresholds** are changed in Ustawienia › Progi alarmów (alarm thresholds). The list shows the channel, unit, "Ostrzeżenie" (warning)
and "Alarm". OK opens an editor of two fields: ↑↓ selects the field, ←→ changes the value (by 1 on a wide scale,
by 0.1 on a narrow one, like bar and volts), going below the minimum gives "brak" (none) (threshold off), OK
saves, ESC cancels. The warning must lie "safer" than the alarm: lower than the alarm for a channel
alarming at a high value, higher for a channel alarming at a low one. Thresholds are saved
permanently for the current car (`state/car_limits.json`). A changed threshold applies at once: an alarm it no
longer covers ends, without waiting for the channel's next reading.

## Tracks

Tory › list: columns Nazwa, Długość, Sektory, Źródło ("nagrany", "ze starej wersji", or "wgrany" for a track
copied in from a file by an earlier version of the app). The first row is the
action "+ Nagraj nowy tor" (record a new track). At the side the map and data of the selected track. OK on a track
opens its screen: map, length, sectors, source, creation date, "Sesje" (how many races were driven on it,
or "brak") and three actions:

- "Zmień nazwę": a text field, name of at most 40 characters. The track's sessions in Sesje get the new
  name too;
- "Ustaw linie od nowa" (set the lines again): the same line editor as when recording, on the saved centre line of the track (name,
  identifier and origin stay). The action is disabled when the track has no centre line, and while the track
  has sessions: their sector times were measured with these lines. Once its sessions are deleted in Sesje,
  it is enabled again;
- "Usuń tor": the question "Usunąć tor?", the track disappears from the car. When it has sessions, the
  question is "Na pewno usunąć tor?" and says how many, and that they stay in Sesje with the track's name. A new track never takes the
  identifier of a deleted track whose sessions are still there.

### Recording a new track

1. Tory › "+ Nagraj nowy tor". The "Nagraj tor" screen shows the GPS state. Only samples with a
   fix are recorded. OK starts recording.
2. Drive one lap. The trace grows on the map, the screen counts points, distance and time.
   OK stops recording. ESC during recording asks "Przerwać nagrywanie?" (the trace will be discarded).
3. A drive shorter than **200 m** ends with the message "Za krótki przejazd".
4. The "Ustaw linie" editor. First "Linia start/meta": ←→ moves the marker along the trace, ↑↓ changes
   the step (1, 5, 25 or 100 m; it starts at 25 m), OK sets the line. Then "Bramka sektora 1", 2, …:
   the same keys, OK sets the gate. There are **at most 4** sector gates (so 5 sectors); after the
   fourth the editor finishes by itself, earlier Tab finishes it. ESC goes back one step (the last gate, then the
   start/finish line); ESC at the first step asks "Porzucić nagrany tor?".
5. The distance between gates, and also from the start/finish line on both sides of the lap, is at least
   **20 m**; the marker will not go closer. A gate is 30 m wide (`TRACK_GATE_LENGTH_M`).
6. The "Nazwa toru" field (default "Tor dd.mm", at most 40 characters). The name must be non-empty and
   must not repeat the name of another track. OK saves and returns to the track list with the message "Zapisano
   tor: <name>".

## Operator flags and messages

When sending to Chronoracer is on, the race operator can show the driver a flag or a
message. How it reaches the car: [`chronoracer.md`](chronoracer.md). Here are the rules on the driver's side.

- **Where it is visible.** Only in Jazda and in Wyścig. In the main menu and in the layout editor nothing
  is shown, but the message still counts down its time, so if it lasts, you will see it after entering a drive.
- **The newest covers the gauges.** The newest message that the driver has not hidden fills the whole area of the
  gauges. Every other active message is in the strip (44 px) above the gauges, in Wyścig below the race
  strip: equal parts, the oldest on the left.
- **A queue like a stack.** A new message pushes the previous one to the strip; when the new one ends, the
  previous one returns (unless you hid it).
- **The same type replaces the previous one.** A message of the same type replaces the previous one and counts its time
  anew, and becomes the newest.
- **OK or ESC** hides all messages to the strip, permanently: they will not return to the full screen by themselves
  until the operator sends a new one (also of the same type). A sensor alarm takes precedence: when one is waiting,
  OK and ESC acknowledge the alarm first, the next press hides the message. The alarm bar is always
  above a message; the alarm badges at the bottom are covered by it, like the gauges.
- **The driver does not end a message.** It ends by time running out or by the operator (removing one type or
  all). A hidden message also expires and the operator can also remove it.
- **Time.** A message has a time in seconds (1 to 3600; 5 s when no time is given) or lasts until the
  operator removes it. The time is not shown. A message with a time that reached the car with a
  delay greater than `OPERATOR_MESSAGE_MAX_LATE_S` (10 s) is not shown.
- **Text.** At most 200 characters, shown in capital letters, up to two lines (a smaller font for long text,
  the excess cut off). A flag can have no text: then it is just the colour field.

| type | appearance |
|---|---|
| yellow | yellow field, dark text |
| safety | light yellow field, dark text; without text the caption "SAFETY CAR" |
| red | red field |
| green | green field |
| blue | blue field |
| checkered | chequered pattern; text on a dark plate, in the strip the chequered pattern on the left |
| box | dark orange field with the caption "BOX" |
| pace | navy field with the caption "TEMPO" |
| msg | dark field with the caption "WIADOMOŚĆ" |

A flag is its colour: the name of the flag does not appear on screen, only the operator's text. Three kinds of
messages (box, pace, msg) have a caption above the text.

## Race server

Ustawienia › Serwer wyścigu (race server) lets you start a race on Chronoracer from the car and see how far along
the server is. The page has two lines:

- "Uruchom wyścig" (start race) (after a failed start "Ponów uruchomienie" (retry start)). Next to it are the identifiers that
  will be sent: "ID <race> · kierowca <profile>". OK asks "Uruchomić wyścig na serwerze?"
  (bringing up the server takes a few minutes). After "Tak" the line shows "wysyłam…", and then the message
  "Wyścig <id> startuje" or the dialog "Nie uruchomiono wyścigu" with the reason. The line is disabled when
  there is already a race on the server ("wyścig już jest na serwerze"); starting is allowed when there is none
  or when the previous one failed;
- "Stan na serwerze" (state on the server): the last server response, e.g. "brak aktywnego wyścigu", "<id> · gotowy, auto
  może wysyłać dane", "postawiony, czeka na Core", "startuje (kilka minut)", "start się nie udał",
  "zatrzymywanie", "eksport danych", "usuwanie serwera". OK asks the server again. While the server is still
  preparing, the page asks by itself every 10 s; a query is also sent on entering the page.

When the car has no way to log in to the server, the line in Ustawienia is greyed out ("niedostępne").
Requirements: [`chronoracer.md`](chronoracer.md).

## Car

The "Samochód" screen (only from the main menu, never while driving) shows the cars from the `cars/` directory, also the
desk simulator; the selected one is marked "wybrane". At the side are the data sources of the
highlighted car; for the selected one also their state ("dane są" / "brak danych", for GPS "fix, N sat." /
"bez fixa") and the number of channels.

OK on another car asks "Zmienić auto?" (the app will restart as that car); after "Tak" the choice
is saved and the app starts anew. When the choice cannot be saved, the car does not change,
and a dialog gives the reason. OK on the selected car only says that it is already selected. When the app
was started with the `CAR_PROFILE` variable, the car from the menu will not change: the dialog "Nie można zmienić auta" asks to
start without that variable.

## Sessions

A list from the newest: Data, Typ ("Jazda" or "Wyścig"), Tor, Czas ("trwa" when the session has no end),
Okr., Najlepsze and CSV ("tak" when the session's CSV files are on disk). At the side the car, start, end,
"Okrążenia" (how many, or "brak"), "Dane z czujników" ("są" when the sensor values of the session were
recorded, "brak" when not) and "Pliki CSV" ("zapisane" or "brak").

OK on a session opens it ("Wyścig · 07.10 14:05"). Its items follow what the session has:

- "Okrążenia" shows the laps: number, time and sector times S1, S2, …; next to a lap the notes "najlepsze",
  "niepewny pomiar", "bez sektorów", and an invalid lap is dimmed. A drive is not on a track and never has
  laps: there, and for a race without laps, the item is greyed out with "brak".
- "Dodaj pliki CSV" writes the session's files (below); next to it, what goes in them. Greyed out with
  "brak danych do zapisania" when the session has no laps and no recorded values. Once the files are
  written the item is "Usuń pliki CSV", with their names: it deletes them after "Usunąć pliki CSV?"
  (preselected "Nie"; ← and OK for "Tak"), and the session stays.
- "Usuń sesję" deletes the session for good, after "Usunąć sesję na stałe?" (preselected "Nie"): its CSV
  files, then its laps, sensor values and raw car replies in `drives.db`. It disappears from the list. A
  session without an end ("sesja trwa") cannot be deleted.

ESC goes back.

Every drive and race is saved with its laps when the driver ends it. Ustawienia › Opcje aplikacji › "Zapis danych z
czujników" (`DRIVE_STORE_ENABLED`) adds every value read from the car to the same file; it is off by default. An empty list says "Brak zapisanych sesji".

### CSV files of a session

"Dodaj pliki CSV" writes them next to the database (`obd_logs/`) and shows their names; the CSV column
then says "tak":

| file | what | which sessions |
|---|---|---|
| `drive_<id>_laps.csv` | one row per lap: `lap`, `time_s`, `s1`…, `valid`, `certain`, `ended` | a race with at least one lap |
| `drive_<id>_wide.csv` | the sensor values, 10 rows a second, one column per channel | a session recorded with "Zapis danych z czujników" on |

A drive is not on a track, so it has no laps file.

The same files from a terminal, and deleting all of them at once:

```sh
./venv/bin/python tools/drive_export.py                    # list of sessions
./venv/bin/python tools/drive_export.py 7                  # drive_7_wide.csv
./venv/bin/python tools/drive_export.py 7 --laps           # drive_7_laps.csv
./venv/bin/python tools/drive_export.py --delete-exports   # delete every drive_<id>_<kind>.csv
```

## Previewing screens without the car

Both tools work without a window and without hardware (Qt offscreen), in a temporary directory, so they do not
touch the device's files.

```sh
./venv/bin/python tools/walk_menu.py OUT_DIR
```

Walks the real app through all screens, with real gauges, with simulated GPS
laps, demo tracks and sessions. It writes to `OUT_DIR`
`NN_name.png` from every step and `walk.json` (step, title, what was pressed).

```sh
./venv/bin/python tools/make_menu_scenarios.py                  # list of scenarios
./venv/bin/python tools/render_menu.py SCENARIO OUT.png         # one menu state
./venv/bin/python tools/render_menu.py SCENARIO OUT.png --window --timing race
```

`render_menu.py` draws one menu state to a PNG (`SCENARIO` is a name from the list, e.g. `home`,
`track_detail`). Options: `--size 1280x400`, `--after-ms 400`, `--strict` (exit code 2 when QML reported a
warning). With `--window` it draws the whole window: real gauges with sample values, the race strip
from the `--timing` state (`race`, `race_waiting`, `race_new_best`) and the menu on top, that is, how
a drive or a race looks.
