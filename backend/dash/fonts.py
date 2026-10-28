"""Rejestracja fontów aplikacji (Saira + Aspire) w QFontDatabase."""
import glob
import os
from PySide6.QtGui import QFontDatabase
import logging

log = logging.getLogger(__name__)


def register_fonts(base_dir: str) -> list[str]:
    families: set[str] = set()
    for path in sorted(glob.glob(os.path.join(base_dir, "assets", "fonts", "*.ttf"))):
        fid = QFontDatabase.addApplicationFont(path)
        if fid < 0:
            log.warning(f"[fonts] failed to load {path}")
            continue
        families.update(QFontDatabase.applicationFontFamilies(fid))
    return sorted(families)
