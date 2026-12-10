"""Session processes: the session of each client connection in a process of its own, with a Robot Framework execution
of its own. A session process is the server in pipe mode for one client; the main process relays to it."""

import asyncio
import contextlib
import itertools
import logging
import os
import secrets
import shutil
import signal
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from multiprocessing import active_children, get_context
from multiprocessing.process import BaseProcess
from typing import TypeAlias

from jsonrpcpeer import pipe_address, start_pipe_server

from ._settings import ServerSettings

# What multiprocessing.Pipe() gives on this platform.
if sys.platform == "win32":
    from multiprocessing.connection import PipeConnection

    Channel: TypeAlias = PipeConnection
else:
    from multiprocessing.connection import Connection

    Channel: TypeAlias = Connection

logger = logging.getLogger("robot_jsonrpcremote_server")

# A new interpreter for each session on every platform: it inherits nothing of the main process.
_SPAWN = get_context("spawn")

# How often a session process is checked for having ended, while it starts and after its connection ended.
_POLL_INTERVAL = 0.05

# How much the relay reads at once.
_CHUNK_SIZE = 1 << 16

# How long a session process usually takes to exit once its connection has ended; the main process logs one that
# takes longer, because a keyword of it still runs.
_EXIT_TIMEOUT = 5.0

# The message on the stop channel that asks a session process to stop.
_STOP = "stop"

# How long a session process may take to end once its session has ended.
_LINGER_TIMEOUT = 5.0


@dataclass
class SessionLink:
    """What a session process gets besides the settings: its number, and the end of its stop channel."""

    number: int
    stop: Channel

    def watch(self, stop: Callable[[], None]) -> None:
        """Call ``stop`` in a thread of its own once the main process asks for the stop, or once it is gone."""

        def wait() -> None:
            with contextlib.suppress(EOFError, OSError):
                self.stop.recv()
            stop()

        threading.Thread(target=wait, name="RobotJsonRpcRemoteSessionStop", daemon=True).start()


def run_session(settings: ServerSettings, address: str, link: SessionLink) -> None:
    """The target of a session process: the server in pipe mode, for the one client of the session at ``address``."""
    # Ctrl+C in a terminal reaches the session processes as well. Until Robot Framework has its handler in place, which
    # stops the session as the stop channel does, the signal must not end the process with a traceback.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    # Imported here and not at the top: in the main process of `python -m robot_jsonrpcremote_server` that module is
    # __main__, and importing it under its name there would run a second copy of it.
    from .__main__ import serve

    serve(replace(settings, mode="pipe", pipe_name=address), link)
    _end_if_kept_alive(_LINGER_TIMEOUT)


def _end_if_kept_alive(timeout: float) -> None:
    """End the process if it has not ended ``timeout`` seconds from now.

    The session has ended, and with it the Robot Framework execution of the process. A thread that a library started
    and left running would keep the process alive with nothing left to do.
    """

    def wait() -> None:
        time.sleep(timeout)
        # Not the main thread, which waits for the others, nor the threads of the server, which are named after it.
        threads = [
            thread.name
            for thread in threading.enumerate()
            if not thread.daemon
            and thread is not threading.main_thread()
            and not thread.name.startswith("RobotJsonRpcRemote")
        ]
        # multiprocessing waits for the processes that the process started with it, too.
        children = [f"{child.name} ({child.pid})" for child in active_children()]
        logger.warning(
            "Threads or processes of a library keep the session process alive after its session ended: "
            "threads %s, processes %s",
            threads,
            children,
        )
        os._exit(0)

    threading.Thread(target=wait, name="RobotJsonRpcRemoteSessionEnd", daemon=True).start()


def _private_address() -> tuple[str, str | None]:
    """A new address that only this user can reach, and the directory to remove with it, if any."""
    directory: str | None = None
    if sys.platform == "win32":
        # As many random bits as create_pipe_subprocess() of jsonrpcpeer uses.
        address = rf"\\.\pipe\robot-jsonrpcremote-session-{secrets.token_hex(16)}"
    else:
        # The directory has the mode 0700, so only the current user can reach the socket file.
        directory = tempfile.mkdtemp(prefix="robot-jsonrpcremote-session-")
        address = os.path.join(directory, "pipe")
    return address, directory


@dataclass
class StartedSession:
    """A session process that has connected: the process, its connection and the end of its stop channel."""

    process: BaseProcess
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter
    stop: Channel

    def ask_to_stop(self) -> None:
        """Ask the session process to stop as a server does: a running keyword completes first."""
        with contextlib.suppress(OSError):
            self.stop.send(_STOP)


async def start_session(settings: ServerSettings, number: int = 0) -> StartedSession:
    """Start the session process number ``number`` and return it once it has connected.

    Like ``create_pipe_subprocess()`` of jsonrpcpeer: listen on a private address, start the process with it, and return
    once the process has connected; then the address is gone. Raises ``ConnectionError`` if the process ends before it
    connects. If the call is cancelled before, the process is killed.
    """
    address, directory = _private_address()
    loop = asyncio.get_running_loop()
    connected: asyncio.Future[tuple[asyncio.StreamReader, asyncio.StreamWriter]] = loop.create_future()
    server: asyncio.AbstractServer | None = None

    def stop_listening() -> None:
        if server is not None:
            server.close()
        if directory is not None:
            shutil.rmtree(directory, ignore_errors=True)

    def on_connection(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if connected.done():
            # Accepted before the listener was closed, or after the call has ended without a connection.
            writer.close()
            return
        # Here, and not after the wait: on Windows, closing breaks a connection whose callback has not run yet.
        stop_listening()
        connected.set_result((reader, writer))

    receiving, sending = _SPAWN.Pipe(duplex=False)
    # Not daemonic: multiprocessing terminates daemonic children at exit, and they may not start processes of their own.
    process = _SPAWN.Process(
        target=run_session,
        args=(settings, address, SessionLink(number, receiving)),
        name=f"robot-jsonrpcremote-session-{number}",
    )
    spawning: asyncio.Future[None] | None = None
    try:
        server = await start_pipe_server(on_connection, address)
        # start() blocks while it spawns; the other sessions go on meanwhile. Shielded: a cancelled call waits for the
        # spawn below, which goes on in its thread, so that it can kill the process.
        spawning = asyncio.ensure_future(asyncio.to_thread(process.start))
        await asyncio.shield(spawning)
        while not connected.done():
            if process.exitcode is not None:
                break
            await asyncio.wait({connected}, timeout=_POLL_INTERVAL)
    except BaseException:
        if spawning is not None and not spawning.done():
            await asyncio.wait({spawning})
        if connected.done() and not connected.cancelled():
            connected.result()[1].close()
        connected.cancel()
        stop_listening()
        sending.close()
        if process.pid is not None and process.exitcode is None:
            process.kill()
        raise
    finally:
        # The session process has its own copy of the receiving end, or none, if it did not start. Not before the
        # spawn has ended, which copies it for the process.
        receiving.close()
    if not connected.done():
        connected.cancel()
        stop_listening()
        sending.close()
        raise ConnectionError(f"the session process exited with code {process.exitcode} before it connected")
    reader, writer = connected.result()
    return StartedSession(process, reader, writer, sending)


async def wait_for_exit(process: BaseProcess, timeout: float | None = None) -> int | None:
    """Wait up to ``timeout`` seconds, or as long as it takes, for ``process`` to end, without blocking the event loop;
    return its exit code, or ``None`` if it still runs."""
    loop = asyncio.get_running_loop()
    deadline = None if timeout is None else loop.time() + timeout
    while process.exitcode is None and (deadline is None or loop.time() < deadline):
        await asyncio.sleep(_POLL_INTERVAL)
    return process.exitcode


async def _relay(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    """Copy what ``reader`` reads to ``writer`` until it ends; then close ``writer``, and with it its connection."""
    try:
        while data := await reader.read(_CHUNK_SIZE):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        writer.close()


class _StartError(Exception):
    """The server could not listen."""


class _MainProcess:
    """Accepts the connections of the clients, runs each session in a process of its own and relays to it."""

    def __init__(self, settings: ServerSettings) -> None:
        self.settings = settings
        self._numbers = itertools.count(1)
        self._sessions: dict[int, StartedSession] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._stopping = asyncio.Event()

    async def run(self) -> None:
        self._handle_signals()
        try:
            server = await self._listen()
        except Exception as error:
            raise _StartError(error) from error
        logger.info("Server is up and running. Press Ctrl+C to stop.")
        async with server:
            await self._stopping.wait()
            logger.info("Server is stopping...")
            server.close()
            for session in list(self._sessions.values()):
                session.ask_to_stop()
            # A starting session that never connected is cancelled, which kills its process.
            await asyncio.gather(*self._tasks, return_exceptions=True)
        logger.info("Server has stopped.")

    async def _listen(self) -> asyncio.AbstractServer:
        if self.settings.mode == "pipe-server":
            server = await start_pipe_server(self._accept, self.settings.pipe_name)
            logger.info("Robot JSON-RPC Remote Server listening on the pipe %s", pipe_address(self.settings.pipe_name))
            return server
        server = await asyncio.start_server(self._accept, self.settings.addresses, self.settings.port)
        bind_targets = ", ".join(str(sock.getsockname()) for sock in server.sockets or [])
        logger.info("Robot JSON-RPC Remote Server listening on %s", bind_targets)
        return server

    def _handle_signals(self) -> None:
        loop = asyncio.get_running_loop()
        for signum in (signal.SIGINT, signal.SIGTERM):
            if sys.platform == "win32":
                # The proactor event loop has no signal handlers; the loop wakes up for a signal anyway.
                signal.signal(signum, lambda *_: loop.call_soon_threadsafe(self._stopping.set))
            else:
                loop.add_signal_handler(signum, self._stopping.set)

    def _accept(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self._stopping.is_set():
            writer.close()
            return
        task = asyncio.ensure_future(self._serve(next(self._numbers), reader, writer))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _serve(self, number: int, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        client = writer.get_extra_info("peername") or "a client of the pipe"
        try:
            session = await self._start(number)
        except Exception as error:
            # Not started because the server stops is no failure.
            level = logging.DEBUG if self._stopping.is_set() else logging.ERROR
            logger.log(level, "Session %d for %s failed to start: %s", number, client, error)
            writer.close()
            return
        except asyncio.CancelledError:
            writer.close()
            raise
        logger.info("Session %d started for %s in process %s", number, client, session.process.pid)
        self._sessions[number] = session
        if self._stopping.is_set():
            session.ask_to_stop()
        try:
            await asyncio.gather(_relay(reader, session.writer), _relay(session.reader, writer))
            exit_code = await wait_for_exit(session.process, _EXIT_TIMEOUT)
            if exit_code is None:
                # A keyword still runs, whose client has gone: the session process finalizes its libraries once the
                # keyword has returned. Until then, a stop of the server reaches it, too.
                logger.info(
                    "Session %d lost its connection; its process %s ends once its keyword has returned",
                    number,
                    session.process.pid,
                )
                exit_code = await wait_for_exit(session.process)
        finally:
            del self._sessions[number]
            session.stop.close()
        logger.info("Session %d ended with exit code %s", number, exit_code)

    async def _start(self, number: int) -> StartedSession:
        start = asyncio.ensure_future(start_session(self.settings, number))
        stopping = asyncio.ensure_future(self._stopping.wait())
        try:
            await asyncio.wait({start, stopping}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            stopping.cancel()
        if not start.done():
            # The server stops before the session process has connected: it is not started anymore.
            start.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await start
            raise ConnectionError("the server is stopping")
        return start.result()


def serve_sessions(settings: ServerSettings) -> None:
    """Run the main process of a server whose sessions run in processes of their own, until it stops."""
    try:
        asyncio.run(_MainProcess(settings).run())
    except _StartError as failure:
        logger.error("Server failed to start: %s", failure.__cause__)
        logger.debug("Details of the failed start:", exc_info=failure.__cause__)
        raise SystemExit(1) from None
