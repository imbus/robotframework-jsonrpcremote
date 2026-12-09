"""Test-only library, loaded on the server, with the scope GLOBAL: a keyword that sleeps and tells another client so."""

import time
from pathlib import Path


class SessionProcessLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def sleep_and_return(self, seconds: float, marker: str) -> str:
        """Writes the file ``marker``, sleeps for ``seconds`` and returns ``slept``."""
        Path(marker).write_text("sleeping", encoding="utf-8")
        time.sleep(seconds)
        return "slept"

    def answer(self) -> str:
        """Returns ``answered`` at once."""
        return "answered"
