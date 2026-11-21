#!/usr/bin/env python3
"""
send_operator_message.py — put one operator record on the race Kafka's `event`
topic by hand, to check the car side before the operator panel sends them
(contract: chronoracer/docs/proposals/driver-flags-and-messages.md).

    ./venv/bin/python tools/send_operator_message.py show yellow --text "Wypadek w zakręcie 3" --duration -1
    ./venv/bin/python tools/send_operator_message.py show box --text "BOX BOX"       # 5 s, the default
    ./venv/bin/python tools/send_operator_message.py show red --duration 30          # a flag needs no text
    ./venv/bin/python tools/send_operator_message.py clear yellow
    ./venv/bin/python tools/send_operator_message.py clear all

Types: yellow red green blue safety checkered (flags), box pace msg (messages).
--duration is seconds on the driver's screen, 1 to 3600, or -1 for "until cleared".

The connection is the app's own (config.py, and the .env next to
start-dashboard.sh). Against the dev broker on a laptop:

    KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=localhost:9092 ./venv/bin/python tools/send_operator_message.py clear all

A record the car would skip is refused here, before anything is sent.
"""
import argparse
import json
import pathlib
import sys
from typing import Optional

REPO = pathlib.Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from backend.dash.operator_messages import DEFAULT_DURATION_S  # noqa: E402
from backend.kafka.operator_message import decode  # noqa: E402


def build_record(action: str, type_: str, text: str = "", duration_s: Optional[int] = None) -> tuple[bytes, bytes]:
    """(key, value) of one operator record. ValueError when the car would skip it."""
    value: dict = {"action": action}
    if action == "show":
        if text:
            value["text"] = text
        value["duration_s"] = DEFAULT_DURATION_S if duration_s is None else duration_s
    record = (type_.upper().encode("utf-8"), json.dumps(value, ensure_ascii=False).encode("utf-8"))
    if action not in ("show", "clear") or decode(*record) is None:
        raise ValueError(f"not an operator record of the contract: {action} {type_} {value}")
    return record


def deliver(producer, topic: str, key: bytes, value: bytes, timeout: float = 10.0) -> Optional[str]:
    """Send one record and wait for the broker. None when it was written, else why not."""
    outcome: dict = {}
    producer.produce(topic, value, key=key,
                     on_delivery=lambda err, msg: outcome.update(reported=True, error=err))
    left = producer.flush(timeout)
    if outcome.get("error") is not None:
        return f"delivery failed: {outcome['error']}"
    if left or not outcome.get("reported"):
        return f"not delivered within {timeout:.0f} s"
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="action", required=True)
    show = sub.add_parser("show", help="show a flag or a message")
    show.add_argument("type", help="yellow red green blue safety checkered box pace msg")
    show.add_argument("--text", default="", help="one line for the driver (required for box, pace, msg)")
    show.add_argument("--duration", type=int, default=None, help="seconds, 1-3600, or -1 until cleared (default 5)")
    clear = sub.add_parser("clear", help="take one type down, or all")
    clear.add_argument("type", help="a type, or all")
    args = ap.parse_args()

    try:
        key, value = build_record(args.action, args.type, getattr(args, "text", ""), getattr(args, "duration", None))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2

    # The app's settings, with the car's .env applied first (config.py reads the environment on import).
    from tools.check_secret import load_env
    load_env(REPO / ".env")
    import importlib
    import config
    importlib.reload(config)
    from backend.kafka.gcp_secret import fetch_secret
    from backend.kafka.kafka_service import build_connection_config

    oauth = None
    if config.KAFKA_SECURITY == "sasl_ssl":
        secret = config.KAFKA_OAUTH_CLIENT_SECRET
        if not secret and config.CAR_SA_KEY:
            secret = fetch_secret(config.CAR_SA_KEY, config.GCP_PROJECT, config.OKTA_SECRET_NAME)
        oauth = {"client_id": config.KAFKA_OAUTH_CLIENT_ID, "client_secret": secret,
                 "token_url": config.KAFKA_OAUTH_TOKEN_URL, "audience": config.KAFKA_OAUTH_AUDIENCE}
    try:
        cfg = build_connection_config(config.KAFKA_BOOTSTRAP, security=config.KAFKA_SECURITY,
                                      client_id=config.KAFKA_CLIENT_ID + "-tool", oauth=oauth)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2
    from confluent_kafka import Producer
    error = deliver(Producer({**cfg, "acks": "all"}), config.KAFKA_EVENT_TOPIC, key, value)
    if error:
        print(f"{config.KAFKA_BOOTSTRAP} topic {config.KAFKA_EVENT_TOPIC}: {error}", file=sys.stderr)
        return 1
    print(f"sent to {config.KAFKA_BOOTSTRAP} topic {config.KAFKA_EVENT_TOPIC}: "
          f"key {key.decode()} value {value.decode('utf-8')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
