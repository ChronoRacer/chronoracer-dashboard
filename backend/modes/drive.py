"""
DriveMode — "Jazda": a test drive with the driver's own layouts; the
session is recorded from entering the mode to leaving it, no lap timing.
"""
from backend.modes.base import Mode
from backend.sessions.model import SessionInfo


class DriveMode(Mode):
    kind = "drive"

    @property
    def title(self) -> str:
        return "Jazda"

    def session_info(self) -> SessionInfo:
        return SessionInfo("drive", self.car_id)
