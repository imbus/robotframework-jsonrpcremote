"""Test-only library, loaded on the server, that ends or stops the server process during a keyword call."""

import multiprocessing
import os
import signal
import tempfile
import time


class ConnectionLossLib:
    ROBOT_LIBRARY_SCOPE = "TEST"

    def echo(self, message: str) -> str:
        return f"echo: {message}"

    def exit_server(self, record: str, exit_code: int = 0) -> None:
        """Appends a line to the file ``record`` in the temp directory, then ends the process that runs it.

        That is the server process in stdio and pipe mode and with ``--no-session-processes``, and else the session
        process of the client, while the server goes on.

        ``record`` is a file name rather than a path, so suites need not escape paths. The
        record shows how often the server ran this keyword.
        """
        with open(os.path.join(tempfile.gettempdir(), record), "a", encoding="utf-8") as file:
            file.write("exit server\n")
        os._exit(exit_code)

    def terminate_server(self, value: str) -> str:
        """Sends SIGTERM to the server process and returns ``value`` while the server stops (POSIX only).

        In a session process, the server process is its main process.
        """
        main = multiprocessing.parent_process()
        os.kill(main.pid if main is not None and main.pid is not None else os.getpid(), signal.SIGTERM)
        time.sleep(0.5)
        return value
