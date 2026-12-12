"""The settings of a server, in a module of its own.

A session process gets them as a pickle. Defined in ``__main__.py``, the class would be ``__main__.ServerSettings`` when
the server runs as ``python -m robot_jsonrpcremote_server``, which a process started with ``spawn`` cannot import.
"""

from dataclasses import dataclass
from typing import Literal

DEFAULT_PORT = 8271

# The values of --mode.
Mode = Literal["tcp", "stdio", "pipe", "pipe-server"]
MODES: tuple[Mode, ...] = ("tcp", "stdio", "pipe", "pipe-server")


@dataclass(frozen=True)
class ServerSettings:
    """What the command line and the environment set for a server; plain values, so that pickle copies them."""

    mode: Mode = "tcp"
    addresses: tuple[str, ...] = ("127.0.0.1",)
    port: int = DEFAULT_PORT
    pipe_name: str = "robot_jsonrpcremote_pipe"
    libraries: tuple[str, ...] = ()
    pythonpath: tuple[str, ...] = ()
    variables: tuple[str, ...] = ()
    variablefiles: tuple[str, ...] = ()
    outputdir: str | None = None
    verbose: bool = False
    send_tracebacks: bool = False
    pickles: bool = True
    object_access: bool = True
    # Whether each client connection runs in a process of its own, in tcp and pipe-server mode.
    session_processes: bool = True
    # Whether a session with a Robot Framework execution of its own offers to follow the client's scopes.
    client_scopes: bool = True
