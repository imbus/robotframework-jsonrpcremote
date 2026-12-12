import asyncio
import contextlib
import datetime
import functools
import logging
import pickle
import uuid
from collections.abc import Awaitable, Callable, Generator, Sequence
from typing import Any, TypeVar, cast

from robot.utils import DotDict

from jsonrpcpeer import JsonRpcErrorCode, JsonRpcPeer, JsonRpcResponseError
from robot_jsonrpcremote_protocol import (
    CALL_METHOD_REQUEST,
    GET_ATTRIBUTE_REQUEST,
    OPERATION_REQUEST,
    AnyType,
    CallMethodParams,
    ClientEndpoint,
    EndScopeParams,
    EndScopeResult,
    ExitParams,
    FinalizeLibraryParams,
    FinalizeLibraryResult,
    GetAttributeParams,
    ImportLibraryParams,
    ImportLibraryResult,
    InitializedParams,
    InitializeParams,
    InitializeResult,
    LogLevel,
    LogParams,
    OperationParams,
    ReleaseReferencesParams,
    RobotJsonRpcErrorCode,
    RunKeywordParams,
    RunKeywordResult,
    ServerCapabilities,
    ServerEndpoint,
    ServerInfo,
    SetLogLevelParams,
    ShutdownParams,
    ShutdownResult,
    StartScopeParams,
    StartScopeResult,
    ValueFormat,
    agreed_pickle_protocol,
)

from .__version__ import __version__
from ._references import SessionReferences
from ._runner import (
    DEFAULT_VALUE_FORMAT,
    OPERATIONS_OF_OBJECTS,
    KeywordFailedError,
    ObjectAction,
    RobotRemoteContext,
)
from ._scopes import ClientScopes

logger = logging.getLogger("robot_jsonrpcremote_server.endpoint")

_Handler = TypeVar("_Handler", bound=Callable[..., Awaitable[Any]])


def _library_token_id() -> Generator[str, Any, Any]:
    i = 0
    while True:
        yield f"jsonrpc_{i}"
        i += 1


def end_connection(peer: JsonRpcPeer) -> None:
    """End a client connection: the peer's read loop ends, and the peer closes the writer."""
    peer.running = False
    peer.reader.feed_eof()


def _counted(handler: _Handler) -> _Handler:
    """Count a request handler as running while it runs, for ``wait_idle()``."""

    @functools.wraps(handler)
    async def counted(self: "RobotServerEndpoint", *args: Any, **kwargs: Any) -> Any:
        self._request_started()
        try:
            return await handler(self, *args, **kwargs)
        finally:
            self._request_finished()

    return cast(_Handler, counted)


def _check_public(name: str) -> None:
    """Refuse a name that starts with ``_``: object requests reach only the public names of an object."""
    if name.startswith("_"):
        raise JsonRpcResponseError(
            JsonRpcErrorCode.INVALID_PARAMS,
            f"'{name}' is no public name: object requests reach only names that do not start with '_'.",
        )


def _robot_log_level_to_protocol_level(level: str) -> LogLevel:
    level_map = {
        "TRACE": LogLevel.TRACE,
        "DEBUG": LogLevel.DEBUG,
        "INFO": LogLevel.INFO,
        "WARN": LogLevel.WARN,
        "ERROR": LogLevel.ERROR,
        "CONSOLE": LogLevel.CONSOLE,
        "HTML": LogLevel.HTML,
    }
    return level_map.get(level.upper(), LogLevel.INFO)


class RobotServerEndpoint(ServerEndpoint):
    def __init__(
        self,
        remote_context: RobotRemoteContext,
        libraries: Sequence[str] | None = None,
        verbose: bool = False,
        pickles: bool = True,
        object_access: bool = True,
        shared_execution: bool = False,
        client_scopes: bool = False,
    ) -> None:
        self.remote_context = remote_context
        # Whether this server runs the sessions of several clients in one Robot Framework execution; stated in the
        # answer to `initialize` only then, so that a client knows whether a GLOBAL library outlives a session.
        self.shared_execution = shared_execution
        # Whether the server reads pickles; with --no-pickles, it states none in its answer to `initialize`.
        self.reads_pickles = pickles
        # Whether the server answers object requests; --no-object-access turns them off.
        self.object_access = object_access
        # Whether the server offers to follow the client's scopes: the session has a Robot Framework execution of its
        # own, and --no-client-scopes does not turn the offer off.
        self.offers_client_scopes = client_scopes
        # The client's scopes in the session's execution, from the first library import until the connection ends, and
        # the command that makes them, submitted once.
        self._client_scopes: ClientScopes | None = None
        self._opening_client_scopes: asyncio.Future[ClientScopes] | None = None
        # The objects that this connection keeps.
        self.references = SessionReferences()
        # The value format that this client agreed with the server in `initialize`.
        self.value_format = DEFAULT_VALUE_FORMAT
        self.libraries = list(libraries) if libraries is not None else []
        self.verbose = verbose
        # The log level that the client reported; the runner runs this client's commands at it.
        self.log_level: str = "INFO"
        self.initialize_received: bool = False
        self.initialized_received: bool = False
        # Per-endpoint token source: a unique prefix keeps tokens distinct across
        # connections (they share one RobotRemoteContext keyword store), and the
        # per-endpoint counter keeps them readable and unique per import.
        self._endpoint_id = uuid.uuid4().hex[:8]
        self._token_ids = _library_token_id()
        # Tokens of libraries imported on this connection, so they can be finalized
        # on disconnect (the keyword store is shared across connections).
        self._imported_tokens: set[str] = set()
        # Set once the client is gone: an import that completes later finalizes its library itself.
        self._disconnected = False
        self._shutdown_received: bool = False
        self._registered = True
        self.loop: asyncio.AbstractEventLoop = asyncio.get_event_loop()
        # Request handlers in progress; `_idle` is set while there are none.
        self._requests_in_progress = 0
        self._idle = asyncio.Event()
        self._idle.set()

    def _request_started(self) -> None:
        self._requests_in_progress += 1
        self._idle.clear()

    def _request_finished(self) -> None:
        self._requests_in_progress -= 1
        if self._requests_in_progress == 0:
            self._idle.set()

    async def wait_idle(self, timeout: float | None) -> bool:
        """Wait until no request handler runs; return ``False`` if one still runs after ``timeout``.

        The peer writes a handler's response in the same step as the handler returns, so once
        the endpoint is idle, every response has been written.
        """
        if self._idle.is_set():
            return True
        try:
            await asyncio.wait_for(self._idle.wait(), timeout)
        except asyncio.TimeoutError:
            return False
        return True

    def cleanup(self) -> None:
        self._registered = False
        self.initialize_received = False
        self.initialized_received = False
        self.rpc_peer = None

    def log_message(self, message: str, level: str, html: bool, timestamp: datetime.datetime) -> None:
        if not self._registered:
            return
        if level in ("FAIL", "SKIP"):
            return

        # Fire-and-forget: don't block the runner thread waiting for the send.
        # Ordering holds because _send_message writes the whole frame synchronously
        # before its first await, and call_soon_threadsafe scheduling is FIFO.
        asyncio.run_coroutine_threadsafe(
            self.log(message=message, level=_robot_log_level_to_protocol_level(level), html=html),
            self.loop,
        )

    async def log(
        self, message: str, level: LogLevel = LogLevel.INFO, console: bool | None = None, html: bool = False
    ) -> None:
        if self.rpc_peer:
            await self.rpc_peer.remote(ClientEndpoint).log(
                LogParams(message=message, level=level, console=console, html=html)
            )

    @_counted
    async def initialize(self, params: InitializeParams) -> InitializeResult:
        logger.debug("Initializing client: %s", params)
        self.initialize_received = True
        if params.log_level is not None:
            self.log_level = params.log_level
        own = pickle.HIGHEST_PROTOCOL if self.reads_pickles else None
        theirs = params.capabilities.pickle_protocol if params.capabilities is not None else None
        self.value_format = ValueFormat(
            agreed_pickle_protocol(own, theirs), dict_types=(DotDict,), references=self.references
        )
        return InitializeResult(
            capabilities=ServerCapabilities(
                support_exit=True,
                libraries=self.libraries,
                pickle_protocol=own,
                shared_execution=True if self.shared_execution else None,
                client_scopes=True if self.offers_client_scopes else None,
            ),
            server_info=ServerInfo(name="RobotJsonRpcRemoteServer", version=__version__),
        )

    async def initialized(self, params: InitializedParams) -> None:
        logger.debug("Client initialized with params: %s", params)
        self.initialized_received = True

    async def set_log_level(self, params: SetLogLevelParams) -> None:
        logger.debug("Client log level: %s", params.log_level)
        self.log_level = params.log_level

    @_counted
    async def import_library(self, params: ImportLibraryParams) -> ImportLibraryResult:
        if not self.initialize_received or not self.initialized_received:
            raise JsonRpcResponseError(
                RobotJsonRpcErrorCode.NOT_INITIALIZED,
                "Initialize and Initialized must be received before ImportLibrary.",
            )

        lib_name = params.name
        if lib_name == "":
            if self.libraries:
                lib_name = self.libraries[0]
            else:
                raise JsonRpcResponseError(
                    JsonRpcErrorCode.INVALID_PARAMS,
                    "Library name cannot be empty when there are no libraries defined at server startup.",
                )

        if self.libraries and lib_name not in self.libraries:
            raise JsonRpcResponseError(JsonRpcErrorCode.INVALID_PARAMS, f"Library '{lib_name}' is not available.")

        logger.debug("Importing library: %s", lib_name)
        token = f"{lib_name}_{self._endpoint_id}_{next(self._token_ids)}"

        # Before the first library: the session's libraries live in its own variable scopes.
        await self._open_client_scopes()

        lib_definition = await self.remote_context.import_library(
            lib_name, params.args or [], params.kw_args or {}, token, subscriber=self
        )
        # No await between the check and adding the token, so finalize_all() either sees the token or has set
        # the mark before it.
        if self._disconnected:
            await self._finalize(token)
        else:
            self._imported_tokens.add(token)
        return ImportLibraryResult(
            token=token,
            definition=lib_definition,
        )

    @_counted
    async def run_keyword(self, params: RunKeywordParams) -> RunKeywordResult:
        if not self.initialize_received or not self.initialized_received:
            raise JsonRpcResponseError(
                RobotJsonRpcErrorCode.NOT_INITIALIZED,
                "Initialize and Initialized must be received before RunKeyword.",
            )

        try:
            return RunKeywordResult(
                result=await self.remote_context.run_keyword(
                    params.library_token,
                    params.name,
                    params.args or [],
                    params.kwargs or {},
                    subscriber=self,
                    value_format=self.value_format,
                    server_reads_pickles=self.reads_pickles,
                )
            )
        except KeywordFailedError as failure:
            # A test result, not an error of the server.
            logger.debug("Keyword '%s' failed: %s", params.name, failure.error.message)
            return RunKeywordResult(error=failure.error)

    @_counted
    async def get_attribute(self, params: GetAttributeParams) -> RunKeywordResult:
        self._check_object_access(GET_ATTRIBUTE_REQUEST)
        _check_public(params.name)
        name = params.name

        def read(target: object, args: list[Any], kwargs: dict[str, Any]) -> object:
            return getattr(target, name)

        return await self._object_request(params.ref, read, [], {})

    @_counted
    async def call_method(self, params: CallMethodParams) -> RunKeywordResult:
        self._check_object_access(CALL_METHOD_REQUEST)
        _check_public(params.name)
        name = params.name

        def call(target: object, args: list[Any], kwargs: dict[str, Any]) -> object:
            return getattr(target, name)(*args, **kwargs)

        return await self._object_request(params.ref, call, params.args or [], params.kwargs or {})

    @_counted
    async def operation(self, params: OperationParams) -> RunKeywordResult:
        self._check_object_access(OPERATION_REQUEST)
        operation = OPERATIONS_OF_OBJECTS.get(params.operation)
        if operation is None:
            raise JsonRpcResponseError(
                JsonRpcErrorCode.INVALID_PARAMS, f"'{params.operation}' is no operation of the protocol."
            )
        if params.kwargs and params.operation != "call":
            raise JsonRpcResponseError(
                JsonRpcErrorCode.INVALID_PARAMS, f"'{params.operation}' takes no named arguments; only 'call' does."
            )

        def apply(target: object, args: list[Any], kwargs: dict[str, Any]) -> object:
            return operation(target, *args, **kwargs)

        return await self._object_request(params.ref, apply, params.args or [], params.kwargs or {})

    def _check_object_access(self, method: str) -> None:
        if not self.object_access:
            raise JsonRpcResponseError(
                JsonRpcErrorCode.METHOD_NOT_FOUND,
                f"Object access is turned off: the server was started with --no-object-access ({method}).",
            )

    async def _object_request(
        self, ref: str, action: ObjectAction, args: list[AnyType], kwargs: dict[str, AnyType]
    ) -> RunKeywordResult:
        # Submitted before the first await, like a keyword call: it runs in order with the calls and releases.
        try:
            return RunKeywordResult(
                result=await self.remote_context.object_request(
                    self.references,
                    ref,
                    action,
                    args,
                    kwargs,
                    subscriber=self,
                    value_format=self.value_format,
                    server_reads_pickles=self.reads_pickles,
                )
            )
        except KeywordFailedError as failure:
            # What the object raised: a result for the client, not an error of the server.
            return RunKeywordResult(error=failure.error)

    async def release_references(self, params: ReleaseReferencesParams) -> None:
        # Submitted before the first await, like a keyword call: it applies after the calls that came before it.
        released = [(item.ref, item.count) for item in params.references]
        try:
            await self.remote_context.release_references(self.references, released, subscriber=self)
        except JsonRpcResponseError:
            # The server is stopping; the objects go with the connection.
            logger.debug("Release of %d references not applied: the server is stopping", len(released))

    async def _open_client_scopes(self) -> ClientScopes | None:
        """The client's scopes in the session's execution, made the first time; ``None`` without the offer, and once
        the connection has ended."""
        if not self.offers_client_scopes or self._disconnected:
            return None
        if self._opening_client_scopes is None:
            # Made once, also for a report that arrives while the first import waits for them.
            self._opening_client_scopes = asyncio.ensure_future(self.remote_context.open_client_scopes(subscriber=self))
        scopes = await self._opening_client_scopes
        if not self._disconnected:
            self._client_scopes = scopes
        return self._client_scopes

    @_counted
    async def start_scope(self, params: StartScopeParams) -> StartScopeResult:
        # Without the offer, the report is answered without following it.
        scopes = await self._open_client_scopes()
        if scopes is not None:
            await self.remote_context.start_scope(scopes, params, subscriber=self)
        return StartScopeResult()

    @_counted
    async def end_scope(self, params: EndScopeParams) -> EndScopeResult:
        if self._client_scopes is not None:
            await self.remote_context.end_scope(self._client_scopes, params, subscriber=self)
        return EndScopeResult()

    @_counted
    async def finalize_library(self, params: FinalizeLibraryParams) -> FinalizeLibraryResult:
        logger.debug("Finalizing library token: %s", params.token)
        if self._imported_tokens == {params.token}:
            # The last library of the session: its listeners hear the end of the client's scopes that are still open,
            # and the objects that it kept go, before the library's own cleanup.
            await self._end_client_scopes(close=False)
            await self._drop_references(end=False)
        await self.remote_context.finalize_library(params.token, subscriber=self)
        self._imported_tokens.discard(params.token)
        return FinalizeLibraryResult()

    @_counted
    async def shutdown(self, params: ShutdownParams) -> ShutdownResult:
        # Graceful shutdown handshake: the client signals it is about to close.
        # The `exit` notification follows to actually close the connection.
        logger.debug("Shutdown requested by client.")
        self._shutdown_received = True
        return ShutdownResult()

    async def exit(self, params: ExitParams) -> None:
        # Close only this connection (multi-client server). Feeding EOF lets the
        # peer's read loop finish cleanly. We deliberately do NOT call peer.stop()
        # here, since that would cancel this very handler task.
        logger.debug("Exit notification received; closing connection.")
        if self.rpc_peer is not None:
            end_connection(self.rpc_peer)

    async def _end_client_scopes(self, close: bool) -> None:
        """End the client's scopes that are still open; with ``close``, also the session's own variable scopes.

        A failure is only logged, as nobody waits for it.
        """
        scopes = self._client_scopes
        if scopes is None and self._opening_client_scopes is not None:
            # The connection ended while the first import made them.
            with contextlib.suppress(Exception):
                scopes = await self._opening_client_scopes
        if scopes is None:
            return
        if close:
            self._client_scopes = None
        try:
            await self.remote_context.end_client_scopes(scopes, close, subscriber=self)
        except Exception:
            # The server is stopping: its runner no longer runs commands, and the scopes go with the process.
            logger.debug("Failed to end the scopes of the client", exc_info=True)

    async def _drop_references(self, end: bool) -> None:
        """Drop the objects that the session keeps; a failure is only logged, as nobody waits for it."""
        try:
            await self.remote_context.drop_references(self.references, end=end, subscriber=self)
        except Exception:
            # The server is stopping: its runner no longer runs commands, and the objects go with the process.
            logger.debug("Failed to drop the objects of the session", exc_info=True)

    async def _finalize(self, token: str) -> None:
        """Finalize a library of a client that is gone; a failure is only logged, as nobody waits for it."""
        try:
            await self.remote_context.finalize_library(token, subscriber=self)
        except Exception:
            logger.debug("Failed to finalize library token '%s' on disconnect", token, exc_info=True)

    async def finalize_all(self) -> None:
        """End what this connection holds on the server (called on disconnect).

        First, the client's scopes end, and the listeners of the session's libraries hear their ends. Then the objects
        that the session keeps are dropped, in the thread that runs the keywords and before the libraries' own
        cleanup. Then every library imported on this connection is finalized; an import that is still running
        finalizes its library itself once it has completed.
        """
        self._disconnected = True
        await self._end_client_scopes(close=True)
        await self._drop_references(end=True)
        for token in list(self._imported_tokens):
            try:
                await self._finalize(token)
            finally:
                self._imported_tokens.discard(token)
