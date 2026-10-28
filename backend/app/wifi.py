"""wifi_probe() — the connected Wi-Fi network's name and signal strength in
bars (0–4), read with iwgetid/iwconfig. Blocking (up to two 2 s timeouts),
so it runs on ConnectivityViewModel's worker thread, never on the GUI's."""
import re
import subprocess


def wifi_probe() -> tuple[str, int]:
    name = subprocess.run(["iwgetid", "-r"], capture_output=True, text=True, timeout=2).stdout.strip()
    if not name:
        return "", 0
    out = subprocess.run(["iwconfig", "wlan0"], capture_output=True, text=True, timeout=2).stdout
    m = re.search(r"Signal level=(-?\d+)", out)     # "Signal level=-52 dBm" -> 0..4 bars
    if not m:
        return name, 0
    dbm = int(m.group(1))
    bars = 4 if dbm >= -50 else 3 if dbm >= -60 else 2 if dbm >= -70 else 1 if dbm >= -80 else 0
    return name, bars
