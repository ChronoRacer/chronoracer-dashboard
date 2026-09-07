import os, sys, pathlib
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))  # backend/services/* import as "services.*", like main.py does

import pytest

@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    yield app

@pytest.fixture
def tmp_repo(tmp_path, monkeypatch):
    """CWD z pustym katalogiem — moduły zapisują pliki JSON względem CWD."""
    monkeypatch.chdir(tmp_path)
    return tmp_path
