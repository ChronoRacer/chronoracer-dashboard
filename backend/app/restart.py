"""
Restarting the app — how a new car choice takes effect.

AppRestarter is the contract (a future "reload the data sources in place"
would be another implementation). ExecRestarter stops every service first —
above all the RaceBox Bluetooth link, which a new process could not reopen
while the old one holds it — then replaces this process with a fresh copy
of itself. Same pid, so the launcher (start-dashboard.sh) keeps waiting on
it, and the -u flag (unbuffered log) is kept.
"""
import os
import sys
from typing import Callable, Optional, Protocol, Sequence


class AppRestarter(Protocol):
    def restart(self) -> None: ...


class ExecRestarter:
    def __init__(self, cleanup: Callable[[], None], execv: Callable = os.execv,
                 executable: Optional[str] = None, argv: Optional[Sequence[str]] = None,
                 unbuffered: Optional[bool] = None):
        self._cleanup = cleanup
        self._execv = execv
        self._executable = executable or sys.executable
        self._argv = list(argv if argv is not None else sys.argv)
        self._unbuffered = bool(sys.flags.unbuffered) if unbuffered is None else unbuffered

    def command(self) -> list[str]:
        return [self._executable] + (["-u"] if self._unbuffered else []) + self._argv

    def restart(self) -> None:
        try:
            self._cleanup()
        except Exception as e:
            print(f"[app] cleanup before restart failed: {e}")
        args = self.command()
        print(f"[app] restarting: {' '.join(args)}", flush=True)
        sys.stdout.flush()
        sys.stderr.flush()
        self._execv(self._executable, args)
