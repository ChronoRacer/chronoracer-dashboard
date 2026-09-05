#!/usr/bin/env python3
# Diagnostic TPMS sniffer for CC1101 @ 433.92 MHz (Pi 5)
# - Prints CC1101 PARTNUM/VERSION
# - Heartbeat with PKTSTATUS & RSSI
# - Dumps raw bursts if any

import time, json, socket, sys
import spidev
try:
    import paho.mqtt.client as mqtt
except ImportError:
    mqtt = None

# ========== CONFIG ==========
SPI_BUS, SPI_DEV = 0, 0          # CE0 -> /dev/spidev0.0 ; use (0,1) if wired to CE1
SPI_SPEED = 4_000_000         # start slow; increase to 4_000_000 after bring-up
USE_MQTT  = False                # set True if you want MQTT now
MQTT_HOST = "localhost"
MQTT_PORT = 1883
MQTT_TOPIC_RAW = "car/tpms/raw"

PRINT_HEX_EVERY_MS = 30          # split & print every ~30 ms
BURST_MAX = 128                  # flush buffer when this many bytes collected
MIN_FRAME_BYTES = 8

# Choose demod profile:
PROFILE = "OOK"                  # "FSK" (default) or "OOK"
# ============================

# ---- CC1101 constants ----
SRES=0x30; SFSTXON=0x31; SCAL=0x33; SRX=0x34; SIDLE=0x36; SFRX=0x3A
READ=0x80; BURST=0x40
IOCFG2=0x00; IOCFG1=0x01; IOCFG0=0x02
FIFOTHR=0x03; PKTLEN=0x06; PKTCTRL1=0x07; PKTCTRL0=0x08
FSCTRL1=0x0B; FSCTRL0=0x0C
FREQ2=0x0D; FREQ1=0x0E; FREQ0=0x0F
MDMCFG4=0x10; MDMCFG3=0x11; MDMCFG2=0x12; MDMCFG1=0x13; MDMCFG0=0x14
DEVIATN=0x15; MCSM0=0x18
FOCCFG=0x19; BSCFG=0x1A; AGCCTRL2=0x1B; AGCCTRL1=0x1C; AGCCTRL0=0x1D
FREND1=0x21; FREND0=0x22
FSCAL3=0x23; FSCAL2=0x24; FSCAL1=0x25; FSCAL0=0x26
TEST2=0x2C; TEST1=0x2D; TEST0=0x2E
RSSI=0x34 | READ                 # status
MARCSTATE=0x35 | READ
PKTSTATUS=0x38 | READ
RXBYTES=0x3B | READ
FIFO=0x3F

# ---------- SPI helpers ----------
def spi_w(spi, a, v): spi.xfer2([a, v])
def spi_r(spi, a):    return spi.xfer2([a | READ, 0])[1]
def spi_s(spi, s):    spi.xfer2([s]); time.sleep(0.001)
def spi_br(spi, a, n): return spi.xfer2([a | READ | BURST] + [0]*n)[1:]

def read_status(spi, addr):
    return spi.xfer2([(addr | 0xC0), 0x00])[1]

def decode_rssi(raw):
    # CC1101 RSSI is in 2's complement, offset around -74 dBm (see datasheet).
    if raw >= 128:
        raw = raw - 256
    # For 433 MHz, approx offset ~ -74; RSSI_dBm = raw/2 - 74 (typical)
    return raw/2.0 - 74.0

# ---------- CC1101 config ----------
def cfg_cc1101(spi):
    spi_s(spi, SRES); time.sleep(0.01)
    partnum = read_status(spi, 0x30)
    version = read_status(spi, 0x31)
    print(f"CC1101 PARTNUM=0x{partnum:02X} VERSION=0x{version:02X}")
    if partnum == 0xFF and version == 0xFF:
        raise RuntimeError("SPI not talking to CC1101 (check GND, CE0/CE1, MISO/MOSI, 3V3)")

    # Frequency 433.92 MHz
    spi_w(spi, FREQ2, 0x10); spi_w(spi, FREQ1, 0xB0); spi_w(spi, FREQ0, 0x71)

    # ~9–10 kbps, wide RX bandwidth
    spi_w(spi, MDMCFG4, 0xCA)
    spi_w(spi, MDMCFG3, 0x83)

    if PROFILE == "FSK":
        # 2-FSK, no sync, Manchester off
        spi_w(spi, MDMCFG2, 0x00)
        spi_w(spi, AGCCTRL2, 0x43)
    else:
        # OOK/ASK, no sync (some TPMS use OOK)
        spi_w(spi, MDMCFG2, 0x30)
        spi_w(spi, AGCCTRL2, 0x47)

    spi_w(spi, MDMCFG1, 0x22); spi_w(spi, MDMCFG0, 0xF8)
    spi_w(spi, DEVIATN, 0x15)
    spi_w(spi, AGCCTRL1, 0x40); spi_w(spi, AGCCTRL0, 0x91)
    spi_w(spi, FOCCFG,  0x16);  spi_w(spi, BSCFG,   0x6C)

    spi_w(spi, FREND1,  0x56);  spi_w(spi, FREND0,  0x10)
    spi_w(spi, FSCAL3,  0xE9);  spi_w(spi, FSCAL2,  0x2A)
    spi_w(spi, FSCAL1,  0x00);  spi_w(spi, FSCAL0,  0x1F)
    spi_w(spi, TEST2,   0x81);  spi_w(spi, TEST1,   0x35); spi_w(spi, TEST0, 0x09)

    # Infinite packet mode; manual FIFO reads
    spi_w(spi, PKTCTRL1, 0x04); spi_w(spi, PKTCTRL0, 0x32); spi_w(spi, PKTLEN, 0xFF)
    spi_w(spi, FIFOTHR,  0x47)

    # GDO0 reflect FIFO threshold (optional)
    spi_w(spi, IOCFG0,   0x0D)
    # GDO2 reflect carrier sense (optional: 0x0E), but we'll just read PKTSTATUS
    spi_w(spi, IOCFG2,   0x0E)

    spi_s(spi, SCAL); time.sleep(0.01)
    spi_s(spi, SRX)

def rx_bytes(spi):
    n = spi_r(spi, RXBYTES) & 0x7F
    if n == 0 or n > 64:  # guard
        return b""
    return bytes(spi_br(spi, FIFO, n))

# ---------- MQTT ----------
def make_mqtt():
    if not USE_MQTT or mqtt is None:
        return None
    client = mqtt.Client(
        client_id=f"tpms-{socket.gethostname()}",
        callback_api_version=getattr(mqtt, "CallbackAPIVersion", None).VERSION2
        if hasattr(mqtt, "CallbackAPIVersion") else None
    )
    try:
        client.connect(MQTT_HOST, MQTT_PORT, 60)
        client.loop_start()
        print(f"MQTT connected to {MQTT_HOST}:{MQTT_PORT}")
        return client
    except Exception as e:
        print("MQTT disabled (connect failed):", e)
        return None

# ---------- Main ----------
def main():
    spi = spidev.SpiDev()
    spi.open(SPI_BUS, SPI_DEV)
    spi.max_speed_hz = SPI_SPEED
    spi.mode = 0

    # Reset FIFO & configure radio
    spi_s(spi, SFRX)
    cfg_cc1101(spi)

    print(f"SPI @ /dev/spidev{SPI_BUS}.{SPI_DEV}, speed={spi.max_speed_hz} Hz, profile={PROFILE}")
    print("Listening @ 433.92 MHz. Spin a wheel or change pressure to trigger TX…")

    client = make_mqtt()

    buf = bytearray()
    last = time.time()
    hb_last = 0
    split_gap = PRINT_HEX_EVERY_MS / 1000.0

    try:
        while True:
            # Heartbeat once per second: show PKTSTATUS & RSSI
            now = time.time()
            if now - hb_last >= 1.0:
                pkt = spi_r(spi, PKTSTATUS)
                rssi_raw = spi_r(spi, RSSI)
                rssi_dbm = decode_rssi(rssi_raw)
                # PKTSTATUS bits: CS (carrier sense) & CCA among others
                cs = (pkt & 0x40) != 0    # CS
                cca = (pkt & 0x10) != 0   # CCA
                print(f"[HB] PKTSTATUS=0x{pkt:02X}  CS={int(cs)}  CCA={int(cca)}  RSSI={rssi_dbm:.1f} dBm")
                hb_last = now

            # Read FIFO
            chunk = rx_bytes(spi)
            if chunk:
                buf.extend(chunk)

            # Emit burst
            if (now - last) > split_gap or len(buf) >= BURST_MAX:
                if len(buf) >= MIN_FRAME_BYTES:
                    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                    payload = buf.hex()
                    msg = {"ts": stamp, "len": len(buf), "raw": payload}
                    print(msg)
                    if client:
                        try:
                            client.publish(MQTT_TOPIC_RAW, json.dumps(msg), qos=0, retain=False)
                        except Exception:
                            pass
                buf.clear()
                last = now

            time.sleep(0.002)

    except KeyboardInterrupt:
        pass
    finally:
        spi_s(spi, SIDLE); spi_s(spi, SFRX)
        spi.close()
        if client:
            client.loop_stop(); client.disconnect()

if __name__ == "__main__":
    main()
