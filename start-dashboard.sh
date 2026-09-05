#!/bin/sh
# Race dashboard launcher for the labwc autostart.
#
# Runs the app and restarts it if it ever exits/crashes, but only for as long
# as the labwc session is alive (so it stops cleanly on logout/shutdown).
#
# NB: do NOT launch this via Pi's `lwrespawn` — that helper does `pgrep $1` to
# test "already running", and with `$1=sh` it always matches an existing shell
# and bails without ever starting the app. This script is the replacement.

cd /home/alpaca/dashboard_app || exit 1

# Single-instance guard: if a dashboard is already running, do nothing.
if pgrep -f "venv/bin/python main.py" > /dev/null 2>&1; then
    exit 0
fi

while [ -n "$(pidof labwc)" ]; do
    ./venv/bin/python main.py < /dev/null >> app.log 2>&1
    sleep 2
done
