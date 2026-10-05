#!/bin/sh
# Saves HDMI-A-1 (car-dash panel) EDID the moment it is detected.
# Used once to capture a known-good EDID so it can be pinned in firmware,
# making boot deterministic despite the panel's flaky hotplug/DDC line.
SAVE="$(dirname "$(readlink -f "$0")")/cardash-edid.bin"
SRC=/sys/class/drm/card1-HDMI-A-1/edid
while true; do
    if [ -s "$SRC" ]; then
        cp "$SRC" "$SAVE"
        echo "$(date '+%F %T') captured EDID ($(wc -c <"$SAVE") bytes) -> $SAVE"
        exit 0
    fi
    sleep 1
done
