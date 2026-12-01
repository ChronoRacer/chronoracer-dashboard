import os
import sys
import pathlib
import tempfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
# The launch options saved on this machine (state/app_options.json) must not
# change the defaults the tests see: config.py reads this file instead.
os.environ.setdefault("APP_OPTIONS_PATH", os.path.join(tempfile.mkdtemp(prefix="app_options_"), "none.json"))
REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import pytest  # noqa: E402 — after the sys.path insert above

@pytest.fixture(autouse=True)
def _logs_to_stdout():
    """The app logs through `logging` (backend/app/logsetup.py); tests that
    read what a module reported still find it on stdout via capsys."""
    import logging

    class _CurrentStdout(logging.StreamHandler):
        """Writes to whatever sys.stdout is at emit time — capsys swaps it per test."""
        @property
        def stream(self):
            return sys.stdout

        @stream.setter
        def stream(self, value):
            pass

    handler = _CurrentStdout()
    handler.setFormatter(logging.Formatter("%(message)s"))
    root, app = logging.getLogger(), logging.getLogger("backend")
    old_level = app.level
    root.addHandler(handler)
    app.setLevel(logging.DEBUG)          # the app's loggers only; libraries keep their own level
    yield
    root.removeHandler(handler)
    app.setLevel(old_level)


@pytest.fixture(autouse=True)
def _qt_garbage_dies_on_the_gui_thread():
    """View models and their QTimers form reference cycles (dash ↔ alarms
    callables). Left to the cyclic GC they die on whichever thread happens
    to allocate next — a test's worker thread included, and Qt then kills
    timers from the wrong thread and corrupts the heap (a segfault several
    tests later). Collect them here, on the GUI thread, after every test."""
    import gc
    yield
    gc.collect()


@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    yield app

@pytest.fixture
def tmp_repo(tmp_path, monkeypatch):
    """CWD in an empty directory: the modules write their JSON files relative to the CWD."""
    monkeypatch.chdir(tmp_path)
    return tmp_path
