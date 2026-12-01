#!/bin/sh
# Race dashboard launcher for the labwc autostart.
#
# Runs the app and restarts it if it ever exits/crashes, but only for as long
# as the labwc session is alive (so it stops cleanly on logout/shutdown).
#
# NB: do NOT launch this via Pi's `lwrespawn` — that helper does `pgrep $1` to
# test "already running", and with `$1=sh` it always matches an existing shell
# and bails without ever starting the app. This script is the replacement.

# Run from the checkout this script lives in (main repo or a worktree).
cd "$(dirname "$(readlink -f "$0")")" || exit 1

# Single-instance guard: if a dashboard is already running, do nothing. The
# app runs as "python -u main.py" — the old "python main.py" pattern never
# matched, so a second launch started a second app fighting for the adapter.
if pgrep -f "venv/bin/python -u main.py" > /dev/null 2>&1; then
    exit 0
fi

# Settings that stay out of the repo (gitignored .env next to this script):
# CAR_SA_KEY=/path/to/car-sa.json (the car service account key: the app reads
# the Auth0 client secret from Secret Manager with it) or OKTA_CLIENT_SECRET
# itself. Lines are plain NAME=value. The launch options (KAFKA_ENABLED,
# DRIVE_STORE_ENABLED, ...) are set in the app, Ustawienia › Opcje aplikacji;
# one written here wins over the app's choice and greys it out there.
if [ -f .env ]; then
    set -a
    . ./.env
    set +a
fi

# Chronoracer uplink: ./start-dashboard.sh --kafka sends, --no-kafka does
# not. Without a flag, KAFKA_ENABLED from .env or the environment; else what
# Ustawienia › Opcje aplikacji saved (off until it is turned on there).
for arg in "$@"; do
    case "$arg" in
        --kafka)    KAFKA_ENABLED=1 ;;
        --no-kafka) KAFKA_ENABLED=0 ;;
        *) echo "usage: $0 [--kafka|--no-kafka]" >&2; exit 2 ;;
    esac
done
[ -n "${KAFKA_ENABLED:-}" ] && export KAFKA_ENABLED

# Keep app.log bounded: at each (re)start, a log over 5 MB moves to app.log.1
# (the previous app.log.1 to app.log.2; older ones are dropped).
rotate_log() {
    if [ -f app.log ] && [ "$(stat -c %s app.log)" -gt 5242880 ]; then
        mv -f app.log.1 app.log.2 2>/dev/null
        mv -f app.log app.log.1
    fi
}

while [ -n "$(pidof labwc)" ]; do
    rotate_log
    # The app writes its log to stderr with a date, time and level on every
    # line (backend/app/logsetup.py); this file is where it lands.
    # -u: unbuffered stdout/stderr. Redirected to a file, Python block-buffers,
    # so `tail -f app.log` lags minutes behind the car — useless exactly when
    # something is going wrong trackside.
    ./venv/bin/python -u main.py < /dev/null >> app.log 2>&1
    sleep 2
done
