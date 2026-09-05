#!/bin/bash
# SIM7600G-H 4G connection script
# Connects via QMI on /dev/cdc-wdm0 → wwan0

DEVICE=/dev/cdc-wdm0
IFACE=wwan0
MAX_WAIT=60  # seconds to wait for registration

log() { echo "[sim7600] $*"; }

# Wait for device (up to 60s)
for i in $(seq 1 20); do
    [ -e "$DEVICE" ] && break
    log "Waiting for $DEVICE... ($i/20)"
    sleep 3
done
if [ ! -e "$DEVICE" ]; then
    log "ERROR: $DEVICE not found after 60s"
    exit 1
fi

# Wait for SIM registration
log "Waiting for network registration..."
REGISTERED=0
for i in $(seq 1 $MAX_WAIT); do
    STATUS=$(qmicli -d $DEVICE --nas-get-serving-system 2>/dev/null | grep "Registration state" || true)
    if echo "$STATUS" | grep -q "registered"; then
        log "Registered: $STATUS"
        REGISTERED=1
        break
    fi
    sleep 1
done
if [ "$REGISTERED" -eq 0 ]; then
    log "ERROR: Not registered after ${MAX_WAIT}s"
    exit 1
fi

# Set raw-ip mode
ip link set $IFACE down 2>/dev/null || true
echo Y > /sys/class/net/$IFACE/qmi/raw_ip 2>/dev/null || true
ip link set $IFACE up

# Connect
log "Starting QMI network..."
if ! qmi-network $DEVICE start; then
    log "ERROR: qmi-network start failed"
    exit 1
fi

sleep 3

# Get IP settings
IP=$(qmicli -d $DEVICE --wds-get-current-settings 2>/dev/null | grep "IPv4 address" | awk '{print $3}')
MASK=$(qmicli -d $DEVICE --wds-get-current-settings 2>/dev/null | grep "IPv4 subnet" | awk '{print $4}')
GW=$(qmicli -d $DEVICE --wds-get-current-settings 2>/dev/null | grep "gateway address" | awk '{print $4}')
DNS1=$(qmicli -d $DEVICE --wds-get-current-settings 2>/dev/null | grep "primary DNS" | awk '{print $4}')
DNS2=$(qmicli -d $DEVICE --wds-get-current-settings 2>/dev/null | grep "secondary DNS" | awk '{print $4}')

log "IP=$IP GW=$GW DNS1=$DNS1 DNS2=$DNS2"

if [ -z "$IP" ] || [ -z "$GW" ]; then
    log "ERROR: Failed to get IP/GW from modem"
    exit 1
fi

# Calculate prefix length from mask
prefix=$(python3 -c "import ipaddress; print(ipaddress.IPv4Network('0.0.0.0/$MASK').prefixlen)" 2>/dev/null)
prefix=${prefix:-24}

# Configure interface
ip addr flush dev $IFACE
ip addr add "$IP/$prefix" dev $IFACE
ip route add default via $GW dev $IFACE metric 700 2>/dev/null || \
    ip route replace default via $GW dev $IFACE metric 700

# DNS
if command -v resolvconf &>/dev/null; then
    echo -e "nameserver $DNS1\nnameserver $DNS2" | resolvconf -a $IFACE
else
    grep -qF "$DNS1" /etc/resolv.conf || echo "nameserver $DNS1" >> /etc/resolv.conf
    [ -n "$DNS2" ] && { grep -qF "$DNS2" /etc/resolv.conf || echo "nameserver $DNS2" >> /etc/resolv.conf; }
fi

log "Connected: $IP via $GW on $IFACE"
