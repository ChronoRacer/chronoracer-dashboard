"""
Shows, step by step, how the car reads the Auth0 client secret from Google
Secret Manager with the car service account key — the same code path as
the app (backend/kafka/gcp_secret.py), with every request and response
printed. Secrets are masked unless --show is given.

    ./venv/bin/python tools/check_secret.py /path/to/car-sa.json
    ./venv/bin/python tools/check_secret.py            # CAR_SA_KEY from the environment, else from .env
    ./venv/bin/python tools/check_secret.py --show     # the secret itself, in full

Exit code 0 = the car would get its secret; anything else = it would not,
and the error says why (no network, bad key, no permission, ...).
"""
import argparse
import base64
import json
import os
import pathlib
import sys
import time

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import config  # noqa: E402
from backend.kafka.gcp_secret import _urllib_http, fetch_secret  # noqa: E402


def load_env(path: pathlib.Path) -> None:
    """The NAME=value lines of the gitignored .env that start-dashboard.sh
    sources, so the tool finds CAR_SA_KEY the way the car does. A variable
    already set in the environment wins; a missing file is no error."""
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        name = name.removeprefix("export ").strip()
        os.environ.setdefault(name, value.strip().strip("'\""))


def mask(s: str, keep: int, show: bool) -> str:
    return s if show else f"{s[:keep]}…({len(s)} znaków)"


def b64url_decode(s: str) -> str:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4)).decode()


def main() -> int:
    load_env(REPO / ".env")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("key", nargs="?", default=os.environ.get("CAR_SA_KEY", ""),
                    help="service account key JSON (default: $CAR_SA_KEY, else CAR_SA_KEY in .env)")
    ap.add_argument("--show", action="store_true", help="print tokens and the secret in full")
    args = ap.parse_args()
    if not args.key:
        print(f"brak klucza: podaj ścieżkę albo ustaw CAR_SA_KEY (w środowisku lub w {REPO / '.env'})",
              file=sys.stderr)
        return 2

    try:
        with open(args.key, encoding="utf-8") as f:
            sa = json.load(f)
    except (OSError, ValueError) as e:
        print(f"BŁĄD  nie da się wczytać klucza {args.key}: {e}", file=sys.stderr)
        return 1
    print(f"KROK 0  plik klucza {args.key}")
    for k in ("type", "project_id", "client_email", "token_uri"):
        print(f"   {k:13} = {sa.get(k)}")
    print(f"   private_key   = {sa['private_key'][:27]}… ({len(sa['private_key'])} znaków)")

    step = [0]

    def traced_http(url, data=None, headers=None):
        step[0] += 1
        print(f"\nKROK {step[0]}  {'POST' if data else 'GET'} {url}")
        for h, v in (headers or {}).items():
            print(f"   nagłówek {h}: {mask(v, 14, args.show) if h == 'Authorization' else v}")
        if data:
            fields = dict(p.split("=", 1) for p in data.decode().split("&"))
            print("   grant_type =", fields["grant_type"].replace("%3A", ":"))
            head, claims, sig = fields["assertion"].split(".")
            print("   assertion  = JWT podpisany kluczem z pliku:")
            print("      nagłówek :", b64url_decode(head))
            print("      treść    :", b64url_decode(claims))
            print("      podpis   :", mask(sig, 10, args.show))
        t0 = time.time()
        resp = _urllib_http(url, data, headers)
        print(f"   ← odpowiedź po {time.time() - t0:.2f}s:")
        shown = dict(resp)
        if "access_token" in shown:
            shown["access_token"] = mask(shown["access_token"], 10, args.show)
        if "payload" in shown:
            shown["payload"] = {"data": mask(shown["payload"]["data"], 6, args.show) + " (base64)"}
        print("      " + json.dumps(shown, indent=6, ensure_ascii=False).replace("\n", "\n      "))
        return resp

    try:
        secret = fetch_secret(args.key, config.GCP_PROJECT, config.OKTA_SECRET_NAME, http=traced_http)
    except Exception as e:
        print(f"\nBŁĄD  {type(e).__name__}: {e}")
        print("      tak samo zachowa się auto: bez uplinku, ponowna próba za "
              f"{config.KAFKA_SECRET_RETRY_S:.0f}s (backend/kafka/uplink.py)")
        return 1

    print(f"\nWYNIK  fetch_secret() → {mask(secret, 4, args.show)}")
    print("       to idzie do librdkafka jako sasl.oauthbearer.client.secret")
    print("       razem z client id z config.py:", config.KAFKA_OAUTH_CLIENT_ID)
    return 0


if __name__ == "__main__":
    sys.exit(main())
