import argparse
import asyncio
import contextlib
import logging
import os
import threading
from typing import Any, Awaitable, Callable, Sequence, assert_never, cast

from jsonrpcpeer import JsonRpcPeer, open_pipe_connection, open_stdio_connection, pipe_address, start_pipe_server

from .__version__ import __version__
from ._endpoint import RobotServerEndpoint, end_connection
from ._runner import RobotRemoteContext
from ._sessions import SessionLink, serve_sessions
from ._settings import DEFAULT_PORT, MODES, Mode, ServerSettings
from ._signals import patch_robot_signal_handling

logger = logging.getLogger("robot_jsonrpcremote_server")

_server: asyncio.AbstractServer | None = None
_server_lock = threading.RLock()
_server_started_event = threading.Event()
_server_stop_event = threading.Event()
# Why the server thread ended before the server was up; read by run().
_server_start_error: BaseException | None = None

# Stop hook for transports without an asyncio.AbstractServer (e.g. stdio).
_loop: asyncio.AbstractEventLoop | None = None
_stop_callable: Callable[[], None] | None = None

# The connected clients by the task that handles them; only used on the server's event loop.
_clients: dict["asyncio.Task[Any]", tuple[JsonRpcPeer, RobotServerEndpoint]] = {}

# How long a stopping server waits for the requests in progress, for all clients together.
_STOP_GRACE_PERIOD = 5.0

# The level of the messages about starting and stopping: a session process logs them at DEBUG, since its main process
# logs the start and the end of each session.
_lifecycle_level = logging.INFO


def _parse_addresses(value: str | None) -> list[str] | None:
    if not value:
        return None
    items = [part.strip() for part in value.split(",") if part.strip()]
    return items or None


def _mode(value: str) -> str:
    """The type of --mode: argparse checks its choices only on the command line, but calls this for the default, too."""
    if value not in MODES:
        raise argparse.ArgumentTypeError(f"invalid choice: {value!r} (choose from {', '.join(MODES)})")
    return value


# The truth values that Robot Framework knows for booleans, in English.
_TRUE_TEXTS = ("TRUE", "YES", "ON", "1")
_FALSE_TEXTS = ("FALSE", "NO", "OFF", "0", "NONE", "")


def _truth_value(variable: str) -> Callable[[str], bool]:
    """The type of a default from the environment variable ``variable``; argparse calls it for a text default."""

    def truth_value(value: str) -> bool:
        if value.upper() in _TRUE_TEXTS:
            return True
        if value.upper() in _FALSE_TEXTS:
            return False
        raise argparse.ArgumentTypeError(
            f"invalid value of {variable}: {value!r} (choose from true, yes, on, 1, false, no, off, 0, none or nothing)"
        )

    return truth_value


class _TruthOption(argparse.BooleanOptionalAction):
    """``--name`` and ``--no-name``; a text default from the environment variable ``variable`` is a truth value."""

    def __init__(self, *args: Any, variable: str, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # Set after the fact: BooleanOptionalAction takes no type, and argparse only uses it for a text default.
        self.type = _truth_value(variable)


class _PipeOption(argparse.Action):
    """``--pipe NAME`` and ``--pipe-server NAME``: they set the mode and the name of the pipe at once."""

    def __call__(
        self,
        parser: argparse.ArgumentParser,
        namespace: argparse.Namespace,
        values: str | Sequence[Any] | None,
        option_string: str | None = None,
    ) -> None:
        namespace.mode = self.const
        namespace.pipe_name = values


def configure_logging(verbose: bool, prefix: str = "") -> None:
    """Print the server's log to stderr; ``prefix`` starts each line, such as the number of a session."""
    level = logging.DEBUG if verbose else logging.INFO
    root = logging.getLogger()
    if root.handlers:
        root.setLevel(level)
    else:
        if verbose:
            logging.basicConfig(level=level, format=f"%(asctime)s {prefix}[%(levelname)s] %(message)s")
        else:
            logging.basicConfig(level=level, format=f"{prefix}[%(levelname)s] %(message)s")
        # Robot sets the root logger to the log level of the client whose command runs, so that a
        # library's messages reach that client. What the server prints does not depend on it.
        root.handlers[0].setLevel(level)
    logger.setLevel(level)


def get_server() -> asyncio.AbstractServer | None:
    with _server_lock:
        return _server


def set_server(value: asyncio.AbstractServer | None) -> None:
    with _server_lock:
        global _server
        _server = value


def _server_has_been_up() -> bool:
    """Whether the server has been up: a transport sets the stop event only when it ends after being up."""
    return _server_started_event.is_set() or _server_stop_event.is_set()


def set_transport_stop(loop: asyncio.AbstractEventLoop | None, stop: Callable[[], None] | None) -> None:
    """Register (or clear) the transport's stop hook so stop_server() can stop it uniformly."""
    with _server_lock:
        global _loop, _stop_callable
        _loop = loop
        _stop_callable = stop


async def handle_client(
    remote_context: RobotRemoteContext,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    verbose: bool,
    libraries: Sequence[str] | None,
    send_tracebacks: bool,
    pickles: bool = True,
    object_access: bool = True,
    shared_execution: bool = False,
    client_scopes: bool = False,
) -> None:
    addr = writer.get_extra_info("peername")
    logger.debug("Client connected from %s", addr)

    peer = JsonRpcPeer(reader, writer, send_tracebacks=send_tracebacks)
    endpoint = RobotServerEndpoint(
        remote_context=remote_context,
        libraries=libraries,
        verbose=verbose,
        pickles=pickles,
        object_access=object_access,
        shared_execution=shared_execution,
        client_scopes=client_scopes,
    )
    peer.attach_endpoint(endpoint)
    task = asyncio.current_task()
    assert task is not None
    _clients[task] = (peer, endpoint)

    try:
        await peer.run()
    except Exception:
        # Log and re-raise so unexpected errors surface while keeping per-client context in the log.
        logger.exception("Error handling client %s", addr)
        raise
    finally:
        # Release any libraries this client imported from the shared keyword store,
        # in case it disconnected without the finalize/shutdown/exit handshake.
        await endpoint.finalize_all()
        endpoint.cleanup()
        logger.debug("Client %s disconnected", addr)
        if not writer.is_closing():
            writer.close()
            with contextlib.suppress(Exception):
                await writer.wait_closed()
        _clients.pop(task, None)


async def close_clients() -> None:
    """Let the requests in progress deliver their responses, then close every client connection."""
    clients = dict(_clients)
    if not clients:
        return
    logger.debug("Closing %d client connection(s).", len(clients))
    await asyncio.gather(*(endpoint.wait_idle(_STOP_GRACE_PERIOD) for _, endpoint in clients.values()))
    for peer, _ in clients.values():
        end_connection(peer)
    await asyncio.wait(list(clients), timeout=_STOP_GRACE_PERIOD)


async def run_tcp_server(
    remote_context: RobotRemoteContext,
    addresses: Sequence[str],
    port: int,
    verbose: bool,
    libraries: Sequence[str] | None,
    send_tracebacks: bool,
    pickles: bool = True,
    object_access: bool = True,
) -> None:
    def client_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> Awaitable[None]:
        # The sessions of all clients run in the one Robot Framework execution of this process.
        return handle_client(
            remote_context,
            reader,
            writer,
            verbose,
            libraries,
            send_tracebacks,
            pickles,
            object_access,
            shared_execution=True,
        )

    server = await asyncio.start_server(client_handler, addresses, port)
    bind_targets = ", ".join(str(sock.getsockname()) for sock in server.sockets or [])
    logger.info("Robot JSON-RPC Remote Server listening on %s", bind_targets)
    await _serve_until_stopped(server)


async def run_pipe_server(
    remote_context: RobotRemoteContext,
    pipe_name: str,
    verbose: bool,
    libraries: Sequence[str] | None,
    send_tracebacks: bool,
    pickles: bool = True,
    object_access: bool = True,
) -> None:
    def client_handler(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> Awaitable[None]:
        # The sessions of all clients run in the one Robot Framework execution of this process.
        return handle_client(
            remote_context,
            reader,
            writer,
            verbose,
            libraries,
            send_tracebacks,
            pickles,
            object_access,
            shared_execution=True,
        )

    server = await start_pipe_server(client_handler, pipe_name)
    logger.info("Robot JSON-RPC Remote Server listening on the pipe %s", pipe_address(pipe_name))
    await _serve_until_stopped(server)


async def _serve_until_stopped(server: asyncio.AbstractServer) -> None:
    """Serve the clients of ``server`` until stop_server() is called, then close their connections."""
    stop_requested = asyncio.Event()
    async with server:
        set_server(server)
        set_transport_stop(asyncio.get_running_loop(), stop_requested.set)
        _server_started_event.set()
        _server_stop_event.clear()
        try:
            # Not serve_forever(): once stopped, it waits for every client connection to close,
            # which on Python >= 3.12.1 would block the client shutdown below. The server
            # accepts connections since start_server().
            await stop_requested.wait()
        except asyncio.CancelledError:
            logger.debug("Server task cancelled; shutting down.")
        finally:
            set_server(None)
            set_transport_stop(None, None)
            # Accept no new connections, then close the ones there are before `async with`
            # waits for them.
            server.close()
            await close_clients()
            _server_started_event.clear()
            _server_stop_event.set()


async def run_stdio_server(
    remote_context: RobotRemoteContext,
    verbose: bool,
    libraries: Sequence[str] | None,
    send_tracebacks: bool,
    pickles: bool = True,
    object_access: bool = True,
    client_scopes: bool = True,
) -> None:
    reader, writer = await open_stdio_connection()
    logger.info("Robot JSON-RPC Remote Server serving on stdio")
    await _serve_single_client(
        remote_context, reader, writer, verbose, libraries, send_tracebacks, pickles, object_access, client_scopes
    )


async def run_pipe_client(
    remote_context: RobotRemoteContext,
    pipe_name: str,
    verbose: bool,
    libraries: Sequence[str] | None,
    send_tracebacks: bool,
    pickles: bool = True,
    object_access: bool = True,
    client_scopes: bool = True,
) -> None:
    reader, writer = await open_pipe_connection(pipe_name)
    serving = "Robot JSON-RPC Remote Server serving the client of the pipe %s"
    logger.log(_lifecycle_level, serving, pipe_address(pipe_name))
    await _serve_single_client(
        remote_context, reader, writer, verbose, libraries, send_tracebacks, pickles, object_access, client_scopes
    )


async def _serve_single_client(
    remote_context: RobotRemoteContext,
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    verbose: bool,
    libraries: Sequence[str] | None,
    send_tracebacks: bool,
    pickles: bool = True,
    object_access: bool = True,
    client_scopes: bool = True,
) -> None:
    """Serve the one client of a connection, and stop the server when the connection ends.

    The session has the Robot Framework execution to itself, so it offers to follow the client's scopes unless
    ``client_scopes`` is off.
    """
    loop = asyncio.get_running_loop()
    client_task = asyncio.ensure_future(
        handle_client(
            remote_context,
            reader,
            writer,
            verbose,
            libraries,
            send_tracebacks,
            pickles,
            object_access,
            client_scopes=client_scopes,
        )
    )
    stopping: set["asyncio.Task[None]"] = set()

    async def close_client() -> None:
        await close_clients()
        # Fallback, if the client did not end within the grace period.
        if not client_task.done():
            client_task.cancel()

    def _stop() -> None:
        # Called via stop_server() on SIGINT/SIGTERM. Keeps a reference to the task until it is done.
        task = loop.create_task(close_client())
        stopping.add(task)
        task.add_done_callback(stopping.discard)

    set_transport_stop(loop, _stop)
    _server_started_event.set()
    _server_stop_event.clear()
    try:
        await client_task
    except asyncio.CancelledError:
        logger.debug("Client task cancelled; shutting down.")
    finally:
        set_transport_stop(None, None)
        _server_started_event.clear()
        _server_stop_event.set()
        # A single client: at the end of its connection or on stop, stop the runner so the main thread exits.
        remote_context.stop()


async def run_server_async(
    remote_context: RobotRemoteContext,
    mode: Mode,
    addresses: Sequence[str],
    port: int,
    pipe_name: str,
    libraries: Sequence[str] | None,
    verbose: bool,
    send_tracebacks: bool,
    pickles: bool = True,
    object_access: bool = True,
    client_scopes: bool = True,
) -> None:
    if mode == "tcp":
        await run_tcp_server(
            remote_context, addresses, port, verbose, libraries, send_tracebacks, pickles, object_access
        )
        return

    if mode == "stdio":
        await run_stdio_server(
            remote_context, verbose, libraries, send_tracebacks, pickles, object_access, client_scopes
        )
        return

    if mode == "pipe":
        await run_pipe_client(
            remote_context, pipe_name, verbose, libraries, send_tracebacks, pickles, object_access, client_scopes
        )
        return

    if mode == "pipe-server":
        await run_pipe_server(remote_context, pipe_name, verbose, libraries, send_tracebacks, pickles, object_access)
        return

    assert_never(mode)


def run_server(
    remote_context: RobotRemoteContext,
    mode: Mode,
    addresses: Sequence[str],
    port: int,
    pipe_name: str,
    libraries: Sequence[str] | None,
    verbose: bool,
    send_tracebacks: bool,
    pickles: bool = True,
    object_access: bool = True,
    client_scopes: bool = True,
) -> None:
    global _server_start_error
    try:
        asyncio.run(
            run_server_async(
                remote_context=remote_context,
                mode=mode,
                addresses=addresses,
                port=port,
                pipe_name=pipe_name,
                libraries=libraries,
                verbose=verbose,
                send_tracebacks=send_tracebacks,
                pickles=pickles,
                object_access=object_access,
                client_scopes=client_scopes,
            )
        )
    except Exception as error:
        if _server_has_been_up():
            raise
        # A failed start: run() reports it, so the thread does not print it as unhandled.
        _server_start_error = error


def stop_server() -> None:
    with _server_lock:
        loop = _loop
        stop = _stop_callable
    if loop is None or stop is None:
        return
    # Run the transport's stop hook inside its own loop. For TCP and pipe-server mode, it
    # ends the wait of _serve_until_stopped(); for stdio and pipe mode, it closes the
    # connection of the single client.
    loop.call_soon_threadsafe(stop)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        # prog="robot-jsonrpcremote-server",
        description="Robot Framework JSON-RPC Remote Server",
        epilog="For more information, visit project page.",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    parser.add_argument("--version", action="version", version=f"robot-jsonrpcremote-server {__version__}")
    parser.add_argument(
        "--send-tracebacks",
        action="store_true",
        help="Send the traceback of an unexpected error to the client, for debugging; "
        "it shows the server's code and paths to every client",
    )
    parser.add_argument(
        "--pickles",
        action=_TruthOption,
        variable="ROBOT_JSONRPC_PICKLES",
        default=os.environ.get("ROBOT_JSONRPC_PICKLES", True),
        help="Read and send pickles, which carry Python objects that JSON cannot hold between Python peers "
        "(default: on, or ROBOT_JSONRPC_PICKLES)",
    )
    parser.add_argument(
        "--object-access",
        action=_TruthOption,
        variable="ROBOT_JSONRPC_OBJECT_ACCESS",
        default=os.environ.get("ROBOT_JSONRPC_OBJECT_ACCESS", True),
        help="Let clients read the attributes of the objects that stay on the server, call their methods and apply "
        "operations to them (default: on, or ROBOT_JSONRPC_OBJECT_ACCESS)",
    )
    parser.add_argument(
        "--session-processes",
        action=_TruthOption,
        variable="ROBOT_JSONRPC_SESSION_PROCESSES",
        default=os.environ.get("ROBOT_JSONRPC_SESSION_PROCESSES", True),
        help="In tcp and pipe-server mode, run the session of each client connection in a process of its own, with "
        "a Robot Framework execution of its own; off, all sessions share one execution "
        "(default: on, or ROBOT_JSONRPC_SESSION_PROCESSES)",
    )
    parser.add_argument(
        "--client-scopes",
        action=_TruthOption,
        variable="ROBOT_JSONRPC_CLIENT_SCOPES",
        default=os.environ.get("ROBOT_JSONRPC_CLIENT_SCOPES", True),
        help="Offer clients to follow the start and end of their suites, tests and user keywords, so that variable "
        "scopes and library listeners follow the run of the client; only where a session has a Robot Framework "
        "execution of its own (default: on, or ROBOT_JSONRPC_CLIENT_SCOPES)",
    )

    mode_group = parser.add_argument_group("server mode")

    default_mode = os.environ.get("ROBOT_JSONRPC_MODE", "tcp")
    mode_group.add_argument(
        "--mode",
        type=_mode,
        choices=MODES,
        default=default_mode,
        help="Server mode: listen on a TCP port, serve one client over stdin/stdout, serve the client "
        f"whose pipe it connects to, or listen on a pipe (default: {default_mode} or ROBOT_JSONRPC_MODE)",
    )

    mode_ex_group = mode_group.add_mutually_exclusive_group()
    mode_ex_group.add_argument(
        "--tcp",
        action="store_const",
        dest="mode",
        const="tcp",
        help="Run server in TCP mode (alias for --mode tcp)",
    )
    mode_ex_group.add_argument(
        "--pipe",
        action=_PipeOption,
        dest="mode",
        const="pipe",
        metavar="NAME",
        help="Connect to the pipe NAME, serve the client that listens there and stop when its connection ends "
        "(alias for --mode pipe --pipe-name NAME); a client that starts the server passes --pipe=NAME",
    )
    mode_ex_group.add_argument(
        "--pipe-server",
        action=_PipeOption,
        dest="mode",
        const="pipe-server",
        metavar="NAME",
        help="Listen on the pipe NAME for any number of clients (alias for --mode pipe-server --pipe-name NAME)",
    )
    mode_ex_group.add_argument(
        "--stdio",
        action="store_const",
        dest="mode",
        const="stdio",
        help="Run server in stdio mode (alias for --mode stdio): serve a single client over stdin/stdout",
    )

    tcp_group = parser.add_argument_group(
        "tcp mode settings", description="Configure the listening address and port for TCP connections."
    )
    tcp_group.add_argument(
        "--bind",
        dest="addresses",
        action="append",
        type=str,
        metavar="ADDRESS",
        help="Address to bind (repeatable; comma-separated via ROBOT_JSONRPC_BIND; default: 127.0.0.1)",
    )
    tcp_group.add_argument(
        "--port",
        type=int,
        # A string, which argparse converts only when --port is not given, with the error of --port for a bad value.
        default=os.environ.get("ROBOT_JSONRPC_PORT", str(DEFAULT_PORT)),
        help=f"Port number to bind the server (default: {DEFAULT_PORT} or ROBOT_JSONRPC_PORT)",
    )

    pipe_group = parser.add_argument_group("pipe mode settings")
    pipe_group.add_argument(
        "--pipe-name",
        type=str,
        metavar="NAME",
        default=os.environ.get("ROBOT_JSONRPC_PIPE_NAME", "robot_jsonrpcremote_pipe"),
        help="Name of the pipe for --mode pipe and --mode pipe-server: on Windows, a bare name means "
        r"\\.\pipe\NAME; elsewhere, the path of a socket file "
        "(default: robot_jsonrpcremote_pipe or ROBOT_JSONRPC_PIPE_NAME)",
    )

    robot_group = parser.add_argument_group("robot settings", description="Settings for Robot Framework")
    robot_group.add_argument(
        "--pythonpath",
        "-P",
        type=str,
        action="append",
        metavar="PATH",
        help="Add a directory to the Python path (repeatable), like robot's --pythonpath",
    )
    robot_group.add_argument(
        "--variable",
        type=str,
        action="append",
        metavar="name:value",
        help="Set an individual variable (repeatable), like robot's --variable (-v is taken by --verbose)",
    )
    robot_group.add_argument(
        "--variablefile",
        "-V",
        type=str,
        action="append",
        metavar="PATH",
        help="Load variables from a file (repeatable), like robot's --variablefile",
    )
    robot_group.add_argument(
        "--outputdir",
        "-d",
        type=str,
        metavar="DIR",
        help="Set ${OUTPUT_DIR} for the libraries (default: the current directory); the server writes no output files",
    )

    parser.add_argument("libraries", metavar="LIBRARY", nargs="*", help="the library to expose via JSON-RPC")

    return parser


def parse_settings(argv: Sequence[str] | None = None) -> ServerSettings:
    """The settings of the command line ``argv`` (default: ``sys.argv[1:]``), with defaults from the environment."""
    args = build_arg_parser().parse_args(argv)
    env_addresses = _parse_addresses(os.environ.get("ROBOT_JSONRPC_BIND"))
    return ServerSettings(
        mode=cast(Mode, args.mode),
        addresses=tuple(args.addresses or env_addresses or ["127.0.0.1"]),
        port=args.port,
        pipe_name=args.pipe_name,
        libraries=tuple(args.libraries),
        pythonpath=tuple(args.pythonpath or ()),
        variables=tuple(args.variable or ()),
        variablefiles=tuple(args.variablefile or ()),
        outputdir=args.outputdir,
        verbose=args.verbose,
        send_tracebacks=args.send_tracebacks,
        pickles=args.pickles,
        object_access=args.object_access,
        session_processes=args.session_processes,
        client_scopes=args.client_scopes,
    )


def run() -> None:
    serve(parse_settings())


def serve(settings: ServerSettings, session: SessionLink | None = None) -> None:
    """Run the server with ``settings`` until it stops; with ``session``, as the session process of a main process."""
    global _lifecycle_level
    if session is not None:
        _lifecycle_level = logging.DEBUG
    configure_logging(settings.verbose, f"[session {session.number}] " if session is not None else "")
    logger.debug("Verbose mode is enabled.")

    if settings.mode == "tcp":
        logger.info("Server will start on %s:%s", ",".join(settings.addresses), settings.port)
    else:
        logger.log(_lifecycle_level, "Server will start in %s mode.", settings.mode)

    logger.debug("Libraries to serve: %s", list(settings.libraries))
    logger.debug("Python path additions: %s", list(settings.pythonpath) or None)

    if settings.session_processes and settings.mode in ("tcp", "pipe-server"):
        serve_sessions(settings)
        return

    remote_context = RobotRemoteContext(
        variables=settings.variables,
        variablefiles=settings.variablefiles,
        pythonpath=settings.pythonpath,
        outputdir=settings.outputdir,
        # No output files: Robot Framework writes none with output, report and log set to None.
        output=None,
        report=None,
        log=None,
    )

    server_thread = threading.Thread(
        target=run_server,
        args=(
            remote_context,
            settings.mode,
            settings.addresses,
            settings.port,
            settings.pipe_name,
            settings.libraries,
            settings.verbose,
            settings.send_tracebacks,
            settings.pickles,
            settings.object_access,
            settings.client_scopes,
        ),
        name="RobotJsonRpcRemoteServerThread",
    )
    server_thread.start()

    # Wait until the server is up, or until its thread has ended because the start failed.
    while server_thread.is_alive() and not _server_started_event.wait(0.1):
        pass

    if not _server_has_been_up():
        reason = _server_start_error if _server_start_error is not None else "the server thread ended"
        logger.error("Server failed to start: %s", reason)
        if _server_start_error is not None:
            logger.debug("Details of the failed start:", exc_info=_server_start_error)
        raise SystemExit(1)

    logger.log(_lifecycle_level, "Server is up and running. Press Ctrl+C to stop.")

    if session is not None:
        # The main process asks for the stop over this channel; its end means that the main process is gone.
        session.watch(remote_context.stop)

    # Let SIGINT/SIGTERM stop the embedded Robot runner gracefully instead of Robot's
    # noisy "Second signal will force exit." abort. The hook loop ends normally and the
    # process exits cleanly.
    patch_robot_signal_handling(remote_context.stop)

    try:
        remote_context.run()
    except KeyboardInterrupt:
        pass
    except SystemExit:
        pass
    finally:
        stop_server()

    logger.log(_lifecycle_level, "Server is stopping...")
    _server_stop_event.wait(5)
    server_thread.join(5)

    logger.log(_lifecycle_level, "Server has stopped.")


if __name__ == "__main__":
    run()
