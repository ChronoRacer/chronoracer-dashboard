"""The app logs through `logging` with a timestamp and a level on every line
(backend/app/logsetup.py); print() is for the CLI tools only."""
import logging
import pathlib
import re

from backend.app.logsetup import setup_logging

REPO = pathlib.Path(__file__).resolve().parents[2]


def _app_handlers():
    return [h for h in logging.getLogger().handlers if getattr(h, "name", "") == "electra"]


def test_setup_logging_installs_one_handler_however_often_it_runs():
    setup_logging()
    setup_logging()
    assert len(_app_handlers()) == 1


def test_every_line_carries_date_time_and_level():
    setup_logging()
    rec = logging.LogRecord("x", logging.WARNING, __file__, 1, "[kafka] 3 batches dropped", None, None)
    line = _app_handlers()[0].format(rec)
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} W \[kafka\] 3 batches dropped", line), line


def test_backend_logs_instead_of_printing():
    offenders = [str(p.relative_to(REPO)) for p in (REPO / "backend").rglob("*.py")
                 if re.search(r"(?<![\w.])print\(", p.read_text())]
    assert offenders == []
