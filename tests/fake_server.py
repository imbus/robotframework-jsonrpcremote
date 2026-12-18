"""An in-process fake JSON-RPC server for client unit tests (a helper, not collected by pytest).

The server runs on its own thread and event loop: the client blocks the calling thread while
a session starts, so the fake server cannot share the test's loop. Every ``robot/*`` request is
answered by a default handler, unless a test scripted the next answers for its method.
"""

import asyncio
import contextlib
import pickle
import socket
import struct
import sys
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable, Coroutine, Iterable
from dataclasses import dataclass, field
from types import TracebackType
from typing import Any

from jsonrpcpeer import JsonRpcPeer, start_pipe_server
from robot_jsonrpcremote_protocol import (
    CALL_METHOD_REQUEST,
    END_SCOPE_REQUEST,
    EXIT_NOTIFICATION,
    FINALIZE_LIBRARY_REQUEST,
    GET_ATTRIBUTE_REQUEST,
    IMPORT_LIBRARY_REQUEST,
    INITIALIZE_REQUEST,
    INITIALIZED_NOTIFICATION,
    LOG_NOTIFICATION,
    OPERATION_REQUEST,
    RELEASE_REFERENCES_NOTIFICATION,
    RUN_KEYWORD_REQUEST,
    SET_LOG_LEVEL_NOTIFICATION,
    SHUTDOWN_REQUEST,
    START_SCOPE_REQUEST,
    ArgumentDefinition,
    ArgumentKind,
    EndScopeResult,
    FinalizeLibraryResult,
    ImportLibraryResult,
    InitializeResult,
    KeywordDefinition,
    LibraryDefinition,
    LogLevel,
    LogParams,
    RunKeywordResult,
    ServerCapabilities,
    ServerInfo,
    ShutdownResult,
    StartScopeResult,
)

NEVER_ANSWER = object()
"""A scripted answer that leaves the request unanswered."""

RESET_CONNECTION = object()
"""A scripted answer that aborts the connection of the request with a TCP reset and gives no answer."""

_DEFAULT = object()


@dataclass
class LogFirst:
    """A scripted answer that first sends ``messages`` to the client as log notifications at ``level``.

    The request is then answered with ``answer``, or by the default handler if none is given.
    """

    messages: tuple[str, ...]
    answer: Any = _DEFAULT
    level: LogLevel = LogLevel.INFO


@dataclass
class Delayed:
    """A scripted answer that comes ``seconds`` late: ``answer``, or the answer of the default handler."""

    seconds: float
    answer: Any = _DEFAULT


@dataclass
class RawFirst:
    """A scripted answer that first writes ``data`` to the connection as it is, so it can break the protocol.

    The request is then answered with ``answer``, or by the default handler if none is given.
    """

    data: bytes
    answer: Any = _DEFAULT


_REQUESTS = (
    INITIALIZE_REQUEST,
    IMPORT_LIBRARY_REQUEST,
    RUN_KEYWORD_REQUEST,
    GET_ATTRIBUTE_REQUEST,
    CALL_METHOD_REQUEST,
    OPERATION_REQUEST,
    FINALIZE_LIBRARY_REQUEST,
    SHUTDOWN_REQUEST,
    START_SCOPE_REQUEST,
    END_SCOPE_REQUEST,
)

# The object requests, which the fake server answers with no value unless a test scripts their answers.
_OBJECT_REQUESTS = (GET_ATTRIBUTE_REQUEST, CALL_METHOD_REQUEST, OPERATION_REQUEST)


def wait_until(condition: Callable[[], bool], timeout: float = 5.0) -> None:
    """Block until ``condition`` holds; fail the test after ``timeout`` seconds."""
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not met in time"
        time.sleep(0.01)


def has_cycle(error: BaseException | None, path: tuple[BaseException, ...] = ()) -> bool:
    """Whether following the causes and contexts of ``error``, as Robot Framework does, never comes to an end."""
    if error is None:
        return False
    if any(error is earlier for earlier in path):
        return True
    return has_cycle(error.__cause__, (*path, error)) or has_cycle(error.__context__, (*path, error))


def _reset(peer: JsonRpcPeer) -> None:
    """Abort the connection of ``peer``: with a zero linger time, closing the socket sends a reset instead of a FIN."""
    linger = struct.pack("HH" if sys.platform == "win32" else "ii", 1, 0)
    peer.writer.get_extra_info("socket").setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, linger)
    peer.writer.transport.abort()


@dataclass
class FakeConnection:
    """One client connection accepted by the fake server."""

    closed: threading.Event = field(default_factory=threading.Event)


class FakeServer:
    """A scriptable JSON-RPC server speaking the robot protocol, on 127.0.0.1, or on the pipe ``pipe``.

    Use it as a context manager. ``stop()`` closes the listener and every connection;
    ``start()`` listens again on the same port. ``close_connections()`` closes only the
    connections and keeps listening.
    """

    def __init__(self, keywords: Iterable[str] = ("Echo",), pipe: str | None = None) -> None:
        self.port = 0
        # The name of the pipe to listen on instead of a TCP port.
        self.pipe = pipe
        self.keywords = list(keywords)
        # The name of the library in the default answer to an import; `None` names it as the import asked for it.
        self.library_name: str | None = None
        # The scope of the library in the default answer to an import, as Robot Framework names it, such as "GLOBAL".
        self.library_scope: str | None = None
        # The pickle protocol in the default answer to `initialize`; `None` states that the server reads no pickles.
        self.pickle_protocol: int | None = pickle.HIGHEST_PROTOCOL
        # Whether the default answer to `initialize` states that the sessions share one Robot Framework execution.
        self.shared_execution: bool | None = None
        # Whether the default answer to `initialize` offers to follow the client's scopes.
        self.client_scopes: bool | None = None
        self.connections: list[FakeConnection] = []
        # The method of each request and of each ``robot/set_log_level`` and ``robot/release_references``
        # notification, in the order in which they arrived.
        self.requests: list[str] = []
        # The params of each entry in ``requests``.
        self.params: list[Any] = []
        # The number of the connection of each entry in ``requests``, from 1 in the order of the connections.
        self.connection_numbers: list[int] = []
        # When each request of ``requests`` arrived, by time.monotonic(); the notifications have none.
        self.arrivals: list[float] = []
        self._scripts: defaultdict[str, deque[Any]] = defaultdict(deque)
        self._server: asyncio.AbstractServer | None = None
        self._peers: set[JsonRpcPeer] = set()
        self._clients: set[asyncio.Task[None]] = set()
        # A selector loop on every platform: Windows' default proactor loop shuts a socket down before
        # closing it, so the client would see a clean close instead of the reset of close_connections().
        # Named pipes need the proactor loop, though.
        self._loop: asyncio.AbstractEventLoop
        if sys.platform == "win32" and pipe is not None:
            self._loop = asyncio.ProactorEventLoop()
        else:
            self._loop = asyncio.SelectorEventLoop()
        self._thread = threading.Thread(target=self._loop.run_forever, name="FakeServer", daemon=True)
        self._thread.start()

    def __enter__(self) -> "FakeServer":
        self.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    @property
    def uri(self) -> str:
        if self.pipe is not None:
            return f"pipe://{self.pipe}"
        return f"tcp://127.0.0.1:{self.port}"

    def script(self, method: str, *answers: Any) -> None:
        """Answer the next requests for ``method`` with ``answers``, in order.

        An answer is a value to return, an exception to answer with a JSON-RPC error,
        ``NEVER_ANSWER`` or ``RESET_CONNECTION``. Once the scripted answers are used up, the
        default handler answers.
        """
        self._scripts[method].extend(answers)

    def start(self) -> None:
        self._run(self._start())

    def stop(self) -> None:
        self._run(self._stop())

    def close_connections(self, reset: bool = False) -> None:
        """Close every connection and keep listening; ``reset`` aborts them with a TCP reset."""
        self._run(self._close_connections(reset))

    def close(self) -> None:
        """Stop the server and end its thread."""
        self.stop()
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(5)
        self._loop.close()

    def _run(self, coro: Coroutine[Any, Any, None]) -> None:
        asyncio.run_coroutine_threadsafe(coro, self._loop).result(10)

    async def _start(self) -> None:
        if self.pipe is not None:
            self._server = await start_pipe_server(self._on_client, self.pipe)
            return
        server = await asyncio.start_server(self._on_client, "127.0.0.1", self.port)
        self._server = server
        self.port = server.sockets[0].getsockname()[1]

    async def _stop(self) -> None:
        server, self._server = self._server, None
        if server is not None:
            server.close()
        await self._close_connections(reset=False)
        if server is not None:
            await asyncio.wait_for(server.wait_closed(), 5)

    async def _close_connections(self, reset: bool) -> None:
        for peer in list(self._peers):
            if reset:
                _reset(peer)
            else:
                peer.writer.close()
        if self._clients:
            await asyncio.wait(list(self._clients), timeout=5)

    async def _on_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        assert task is not None
        self._clients.add(task)
        connection = FakeConnection()
        self.connections.append(connection)
        number = len(self.connections)

        peer = JsonRpcPeer(reader, writer)
        for method in _REQUESTS:
            peer.register_request_handler(method, self._handler(method, peer, number))
        peer.register_notification_handler(INITIALIZED_NOTIFICATION, self._ignore)
        for notification in (SET_LOG_LEVEL_NOTIFICATION, RELEASE_REFERENCES_NOTIFICATION):
            peer.register_notification_handler(notification, self._recorder(notification, number))
        peer.register_notification_handler(EXIT_NOTIFICATION, self._exit_handler(peer))
        self._peers.add(peer)
        try:
            with contextlib.suppress(Exception):
                await peer.run()
        finally:
            self._peers.discard(peer)
            # Cancels handlers that never answer, so the connection is really done.
            with contextlib.suppress(Exception):
                await peer.stop()
            connection.closed.set()
            self._clients.discard(task)

    def _record(self, method: str, params: Any, number: int) -> None:
        self.requests.append(method)
        self.params.append(params)
        self.connection_numbers.append(number)

    def _handler(self, method: str, peer: JsonRpcPeer, number: int) -> Callable[[Any], Coroutine[Any, Any, Any]]:
        async def handle(params: Any) -> Any:
            self._record(method, params, number)
            self.arrivals.append(time.monotonic())
            scripted = self._scripts[method]
            answer = scripted.popleft() if scripted else _DEFAULT
            if isinstance(answer, Delayed):
                await asyncio.sleep(answer.seconds)
                answer = answer.answer
            if isinstance(answer, LogFirst):
                for message in answer.messages:
                    await peer.send_notification(LOG_NOTIFICATION, LogParams(message=message, level=answer.level))
                answer = answer.answer
            if isinstance(answer, RawFirst):
                peer.writer.write(answer.data)
                await peer.writer.drain()
                answer = answer.answer
            if answer is RESET_CONNECTION:
                _reset(peer)
            if answer is NEVER_ANSWER or answer is RESET_CONNECTION:
                await asyncio.Event().wait()
            if isinstance(answer, BaseException):
                raise answer
            if answer is _DEFAULT:
                return self._default_answer(method, params)
            return answer

        return handle

    def _default_answer(self, method: str, params: Any) -> Any:
        if method == INITIALIZE_REQUEST:
            return InitializeResult(
                capabilities=ServerCapabilities(
                    support_exit=True,
                    pickle_protocol=self.pickle_protocol,
                    shared_execution=self.shared_execution,
                    client_scopes=self.client_scopes,
                ),
                server_info=ServerInfo(name="FakeServer", version="0"),
            )
        if method == IMPORT_LIBRARY_REQUEST:
            message = ArgumentDefinition(name="message", kind=ArgumentKind.POSITIONAL_OR_NAMED)
            keywords = [KeywordDefinition(name=name, args=[message]) for name in self.keywords]
            requested = params.get("name") or "FakeLib"
            # Like the real server: every import gets a token of its own, and the library keeps its name.
            token = f"{requested}_{len(self.requests)}"
            definition = LibraryDefinition(
                name=self.library_name or requested, keywords=keywords, scope=self.library_scope
            )
            return ImportLibraryResult(token=token, definition=definition)
        if method == RUN_KEYWORD_REQUEST:
            args = params.get("args") or []
            return RunKeywordResult(result=f"echo: {args[0]}" if args else "echo")
        if method in _OBJECT_REQUESTS:
            return RunKeywordResult()
        if method == FINALIZE_LIBRARY_REQUEST:
            return FinalizeLibraryResult()
        if method == START_SCOPE_REQUEST:
            return StartScopeResult()
        if method == END_SCOPE_REQUEST:
            return EndScopeResult()
        return ShutdownResult()

    async def _ignore(self, params: Any) -> None:
        pass

    def _recorder(self, method: str, number: int) -> Callable[[Any], Coroutine[Any, Any, None]]:
        async def record(params: Any) -> None:
            self._record(method, params, number)

        return record

    def _exit_handler(self, peer: JsonRpcPeer) -> Callable[[Any], Coroutine[Any, Any, None]]:
        async def exit_connection(params: Any) -> None:
            # Like the real server: end this connection's read loop.
            peer.running = False
            peer.reader.feed_eof()

        return exit_connection
