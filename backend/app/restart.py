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
import logging

log = logging.getLogger(__name__)


class AppRestarter(Protocol):
    def restart(self) -> None: ...


class ExecRestarter:
    def __init__(self, cleanup: Callable[[], None], execv: Callable = os.execv,
                 executable: Optional[str] = None, args: Optional[Sequence[str]] = None):
        self._cleanup = cleanup
        self._execv = execv
        self._executable = executable or sys.executable
        # Everything after the interpreter as it was started — interpreter
        # options (-u) included, which sys.argv leaves out.
        self._args = list(args if args is not None else sys.orig_argv[1:])

    def command(self) -> list[str]:
        return [self._executable] + self._args

    def restart(self) -> None:
        try:
            self._cleanup()
        except Exception as e:
            log.warning(f"[app] cleanup before restart failed: {e}")
        args = self.command()
        log.info(f"[app] restarting: {' '.join(args)}")
        sys.stdout.flush()
        sys.stderr.flush()
        self._execv(self._executable, args)
