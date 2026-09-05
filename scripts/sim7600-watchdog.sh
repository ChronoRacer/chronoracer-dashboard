#!/bin/bash
# Watchdog: checks wwan0 connectivity, restarts sim7600.service if down

IFACE=wwan0
TEST_HOST=8.8.8.8
log() { echo "[sim7600-watchdog] $*"; }

# Check interface exists and is up
if ! ip link show $IFACE up &>/dev/null; then
    log "Interface $IFACE is down — restarting sim7600.service"
    systemctl restart sim7600.service
    exit 0
fi

# Check actual connectivity via the 4G interface
if ! ping -I $IFACE -c 2 -W 5 $TEST_HOST &>/dev/null; then
    log "No connectivity on $IFACE — restarting sim7600.service"
    systemctl restart sim7600.service
else
    log "OK — $IFACE is up and reachable"
fi
