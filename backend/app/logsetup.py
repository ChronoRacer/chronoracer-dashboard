"""
setup_logging() — the app's one log format: date, time, level letter,
message. Everything goes to stderr; the launcher (start-dashboard.sh)
redirects it into app.log and, at a start, rotates a file over 5 MB; Qt's own
warnings land in the same stream. Modules log through
`logging.getLogger(__name__)` and keep the `[tag]` prefix their messages
always had, so a log line still reads the same, just dated.

Idempotent: a second call (tests, tools that also call run()) does not add
a second handler.
"""
import logging
import sys

HANDLER_NAME = "electra"
FORMAT = "%(asctime)s %(levelname).1s %(message)s"
DATEFMT = "%Y-%m-%d %H:%M:%S"


def setup_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger()
    for h in root.handlers:
        if getattr(h, "name", "") == HANDLER_NAME:
            root.setLevel(min(root.level or level, level))
            return
    handler = logging.StreamHandler(sys.stderr)
    handler.name = HANDLER_NAME
    handler.setFormatter(logging.Formatter(FORMAT, DATEFMT))
    root.addHandler(handler)
    root.setLevel(level)
