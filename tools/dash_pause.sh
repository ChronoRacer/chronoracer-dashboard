#!/bin/sh
# Free the OBD adapter for a measurement tool, then give it back.
#   tools/dash_pause.sh pause    # freeze the launcher loop, stop the app
#   tools/dash_pause.sh resume   # let the launcher loop relaunch the app
# PIDs are matched with awk on exact argv fields, not `pkill -f`, whose pattern
# would also match (and kill) the shell running this command.

sup=$(ps -eo pid=,args= | awk '$2 ~ /(^|\/)sh$/ && $3 ~ /start-dashboard\.sh$/ {print $1}')
app=$(ps -eo pid=,args= | awk '$2 ~ /venv\/bin\/python$/ && $3 == "-u" && $4 == "main.py" {print $1}')

case "$1" in
  pause)
    [ -n "$sup" ] && kill -STOP $sup
    [ -n "$app" ] && kill $app
    echo "paused (launcher ${sup:-none}, stopped app ${app:-none})" ;;
  resume)
    [ -n "$sup" ] && kill -CONT $sup
    echo "resumed (launcher ${sup:-none}); app relaunches in ~2 s" ;;
  *)
    echo "usage: $0 pause|resume" >&2; exit 2 ;;
esac
