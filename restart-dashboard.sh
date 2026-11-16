#!/bin/sh
# Restart the race dashboard: stop the launcher loop and the app, then start
# start-dashboard.sh again. Killing only the app is not enough — the launcher
# would relaunch it with the settings it read at boot, so changes to .env or to
# start-dashboard.sh would not take effect.
#
#   ./restart-dashboard.sh              # as the labwc autostart does (no flags)
#   ./restart-dashboard.sh --kafka      # flags go on to start-dashboard.sh
#
# Works on the Pi's desktop and over SSH: the new launcher gets the graphical
# session's variables (WAYLAND_DISPLAY, ...) from the old launcher or the app,
# and setsid detaches it, so it outlives the terminal it was started from.
# PIDs are matched with awk on exact argv fields (as tools/dash_pause.sh), not
# `pkill -f`, whose pattern would also match the shell running this command.

cd "$(dirname "$(readlink -f "$0")")" || exit 1

for arg in "$@"; do
    case "$arg" in
        --kafka|--no-kafka) ;;
        *) echo "usage: $0 [--kafka|--no-kafka]" >&2; exit 2 ;;
    esac
done

if [ -z "$(pidof labwc)" ]; then
    echo "no labwc session: the dashboard starts with the desktop" >&2
    exit 1
fi

launchers() { ps -eo pid=,args= | awk '$2 ~ /(^|\/)sh$/ && $3 ~ /(^|\/)start-dashboard\.sh$/ {print $1}'; }
apps()      { ps -eo pid=,args= | awk '$2 ~ /venv\/bin\/python$/ && $3 == "-u" && $4 == "main.py" {print $1}'; }

# The graphical session's variables, from a process labwc started.
session_env=""
for pid in $(launchers) $(apps); do
    session_env=$(tr '\0' '\n' < "/proc/$pid/environ" 2>/dev/null |
        grep -E '^(WAYLAND_DISPLAY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS|XDG_SESSION_TYPE|XDG_CURRENT_DESKTOP|DISPLAY)=')
    [ -n "$session_env" ] && break
done
[ -n "$session_env" ] || session_env="WAYLAND_DISPLAY=wayland-0
XDG_RUNTIME_DIR=/run/user/$(id -u)"

log_from=$(($(wc -l < app.log 2>/dev/null || echo 0) + 1))

# Launcher first, so it cannot relaunch the app we are about to stop.
old_launchers=$(launchers)
[ -n "$old_launchers" ] && kill $old_launchers
old_apps=$(apps)
if [ -n "$old_apps" ]; then
    kill $old_apps                     # SIGTERM: the app quits and stops its services
    i=0
    while [ -n "$(apps)" ] && [ $i -lt 50 ]; do sleep 0.2; i=$((i + 1)); done
    [ -n "$(apps)" ] && kill -9 $(apps)
fi
echo "stopped: launcher ${old_launchers:-none}, app ${old_apps:-none}" | tr '\n' ' '; echo

old_ifs=$IFS
IFS='
'
for kv in $session_env; do export "$kv"; done
IFS=$old_ifs
setsid ./start-dashboard.sh "$@" < /dev/null > /dev/null 2>&1 &

# Wait for the new app to come up (its log says which screen it took).
i=0
while [ $i -lt 100 ]; do
    if [ -n "$(apps)" ] && tail -n +"$log_from" app.log 2>/dev/null | grep -q "\[main\] screens"; then
        echo "started: launcher $(launchers | tr '\n' ' ')app $(apps)"
        tail -n +"$log_from" app.log
        exit 0
    fi
    sleep 0.2
    i=$((i + 1))
done
echo "the app did not come up within 20 s — see app.log:" >&2
tail -n +"$log_from" app.log >&2
exit 1
