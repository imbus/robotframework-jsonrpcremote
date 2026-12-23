import asyncio
import builtins
import concurrent.futures
import contextlib
import functools
import inspect
import logging
import os
import pickle
import shlex
import sys
import time
import types
import typing
import weakref
from collections.abc import Awaitable, Callable, Coroutine, Iterator, Mapping, Sequence
from dataclasses import dataclass, fields
from enum import Enum
from threading import Event, Lock, RLock, Thread, current_thread
from typing import Any, ClassVar, TypeAlias, TypeVar, cast
from urllib.parse import urlparse

from robot import result, running
from robot.api import TypeInfo, logger
from robot.api.interfaces import Arguments, Tags, TypeHints
from robot.errors import RemoteError
from robot.libraries.BuiltIn import BuiltIn, RobotNotRunningError
from robot.output.librarylogger import LOGGING_THREADS
from robot.utils import DotDict, safe_str, secs_to_timestr, timestr_to_secs

from jsonrpcpeer import (
    JsonRpcPeer,
    JsonRpcResponseError,
    create_pipe_subprocess,
    create_stdio_subprocess,
    open_pipe_connection,
)
from robot_jsonrpcremote_protocol import (
    NOT_DECLARED,
    OBJECT_ERRORS,
    REF_HASH_KEY,
    REF_KEY,
    REF_METHODS_KEY,
    REF_OPERATIONS_KEY,
    REF_REPR_KEY,
    REF_TYPE_KEY,
    AnyType,
    ArgumentDefinition,
    ArgumentKind,
    CallMethodParams,
    ClientCapabilities,
    ClientEndpoint,
    ClientInfo,
    EndScopeParams,
    ExitParams,
    FinalizeLibraryParams,
    GetAttributeParams,
    ImportLibraryParams,
    InitializedParams,
    InitializeParams,
    KeywordDefinition,
    KeywordType,
    LibraryDefinition,
    LogParams,
    OperationParams,
    PickleNotAgreedError,
    ReferenceForm,
    References,
    ReleasedReference,
    ReleaseReferencesParams,
    RobotJsonRpcErrorCode,
    RunKeywordError,
    RunKeywordErrorMode,
    RunKeywordParams,
    RunKeywordResult,
    ScopeKind,
    ScopeStatus,
    ServerCapabilities,
    ServerEndpoint,
    ServerInfo,
    SetLogLevelParams,
    ShutdownParams,
    StartScopeParams,
    UnresolvedType,
    ValueCannotTravelError,
    ValueDoesNotFitError,
    ValueFormat,
    agreed_pickle_protocol,
    resolve_type_name,
    unresolved_type,
)

from .__version__ import __version__

_T = TypeVar("_T")
_V = TypeVar("_V")

# Standard logging: the session's worker thread runs outside Robot Framework's logging.
_logger = logging.getLogger(__name__)

# `logger.write` accepts `console` only since Robot Framework 7.4.
_LOGGER_WRITE_HAS_CONSOLE = "console" in inspect.signature(logger.write).parameters

# How often ending a session checks whether the worker has ended while it waits for a teardown step.
_TEARDOWN_POLL_INTERVAL = 0.05

# In front of the DEBUG and TRACE messages from the server, to tell them from the client's own at these levels.
_REMOTE_MARK = "[remote] "


def _write_log(message: str, level: str, html: bool, console: bool | None) -> None:
    """Write a log message forwarded by the server, on every supported Robot Framework version."""
    if _LOGGER_WRITE_HAS_CONSOLE:
        logger.write(message, level, html, console)  # type: ignore[arg-type]
        return
    logger.write(message, level, html)  # type: ignore[arg-type]
    if console:
        logger.console(message)


class _LogSink:
    """Hands the server's log messages to Robot Framework on a thread it accepts messages from.

    Messages arrive on a session's worker thread, where Robot Framework drops them. While a keyword call
    runs, they are written on Robot Framework's event loop; otherwise they wait until the test thread
    drains them. One sink serves all sessions of a library instance, so the messages of a session that
    failed to start are not lost with it. The lock keeps the order in which the messages arrived.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._pending: list[tuple[str, str, bool, bool | None]] = []

    def submit(self, message: str, level: str, html: bool, console: bool | None) -> None:
        with self._lock:
            if self._loop is not None:
                try:
                    self._loop.call_soon_threadsafe(_write_log, message, level, html, console)
                    return
                except RuntimeError:
                    # The loop is closed already; the message waits for the next drain instead.
                    pass
            self._pending.append((message, level, html, console))

    def attach(self, loop: asyncio.AbstractEventLoop) -> None:
        """On the test thread when a keyword call starts: write the pending messages, then use `loop`."""
        with self._lock:
            self._drain_locked()
            self._loop = loop

    def detach(self) -> None:
        with self._lock:
            self._loop = None

    def drain(self) -> None:
        """Write the pending messages on the calling thread. Never raises."""
        with self._lock:
            self._drain_locked()

    def _drain_locked(self) -> None:
        pending, self._pending = self._pending, []
        for message in pending:
            with contextlib.suppress(Exception):
                _write_log(*message)


def _time_option(name: str, value: float | str) -> float:
    """Parse the option ``name``, given in seconds or as a Robot Framework time string such as ``1 minute``."""
    try:
        seconds: float = timestr_to_secs(value, round_to=None)
    except ValueError as error:
        raise ValueError(f"Invalid value for {name}: {error}") from None
    if seconds < 0:
        raise ValueError(f"Invalid value for {name}: {value!r} is negative.")
    return seconds


def _describe_error(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}" if str(error) else type(error).__name__


def _is_connection_failure(error: BaseException) -> bool:
    """Whether another connection attempt could succeed: the server was not reached, or it is stopping.

    A refused, reset or closed connection, a pipe or command that does not exist and the timeout of an attempt are
    ``OSError``s. Any other answer of the server, and a URI that the client cannot use, would fail the same way again.
    """
    if isinstance(error, JsonRpcResponseError):
        return error.code == RobotJsonRpcErrorCode.SHUTTING_DOWN
    return isinstance(error, OSError)


def _robot_log_level() -> str | None:
    """The current log level of the Robot Framework run; ``None`` outside a run, for example under Libdoc."""
    try:
        return cast(str, BuiltIn().get_variable_value("${LOG LEVEL}"))
    except RobotNotRunningError:
        return None


def _keyword_failure(error: RunKeywordError) -> RemoteError:
    """The exception for a failed remote keyword, which Robot Framework reports like the failure of a local one."""
    failure = RemoteError(
        error.message,
        _REMOTE_MARK + error.traceback if error.traceback else "",
        fatal=error.mode is RunKeywordErrorMode.FATAL,
        continuable=error.mode is RunKeywordErrorMode.CONTINUABLE,
    )
    failure.ROBOT_SKIP_EXECUTION = error.mode is RunKeywordErrorMode.SKIP
    return failure


def _response_failure(error: JsonRpcResponseError, context: str = "") -> RemoteError:
    """The exception for an error response, which Robot Framework reports like a failed keyword; ``context`` goes in
    front of the message of the server."""
    return _keyword_failure(
        RunKeywordError(message=context + error.message, traceback=str(error.data) if error.data is not None else None)
    )


def _hint_of(info: TypeInfo) -> Any:
    """The type hint of a parsed type text; raises ``LookupError`` if a part of it does not resolve."""
    if info.is_union:
        return typing.Union[tuple(_hint_of(member) for member in info.nested or ())]
    base = info.type
    if base is None:
        # A name that Robot Framework does not know, such as `mytypes.Point`: a class of the remote library. One
        # that is not installed becomes a placeholder, so that a return value that needs it fails.
        try:
            base = resolve_type_name(info.name)
        except LookupError as error:
            base = unresolved_type(info.name, str(error))
    if info.nested:
        return base[tuple(_hint_of(item) for item in info.nested)]
    return base


def _type_hint(text: str) -> Any:
    """The type hint for a type text of the library definition, or ``NOT_DECLARED`` if a part does not resolve."""
    try:
        return _hint_of(TypeInfo.from_string(text))
    except (LookupError, ValueError, TypeError):
        return NOT_DECLARED


def _has_unresolved(hint: Any) -> bool:
    """Whether a type hint holds a placeholder for a class that is not installed on the client."""
    if isinstance(hint, type) and issubclass(hint, UnresolvedType):
        return True
    return any(_has_unresolved(argument) for argument in typing.get_args(hint))


class RemoteObject:
    """An object that stays on the server, as a keyword of a remote library returned it.

    It shows the server's description of the object, and travels back to the keywords of its own session as the
    reference to the object, so that they get the object itself. Reading one of its attributes, calling one of its
    methods, comparing it and its truth value ask the server, which answers with the current state of the object;
    each read asks again. Of ``len()``, ``in``, ``[]``, iteration and calling, it has exactly those that its object has.
    ``str()``, ``repr()`` and ``hash()`` stay local. The server keeps the object as long as the suite can reach a
    remote object for it.
    """

    __slots__ = ("__weakref__", "_count", "_hash", "_methods", "_ref", "_references", "_repr", "_type")

    # The operations of the object that this class of remote objects forwards: those of its reference.
    _operations: ClassVar[frozenset[str]] = frozenset()

    def __init__(
        self,
        ref: str,
        type_name: str,
        shown: str,
        references: "_RemoteObjects",
        count: list[int],
        hashed: int | None = None,
        methods: frozenset[str] = frozenset(),
    ) -> None:
        self._ref = ref
        self._type = type_name
        self._repr = shown
        self._references = references
        # The results that carried the reference since this remote object was made; shared with its finalizer.
        self._count = count
        # The hash of the object on the server, so that objects that the server finds equal have equal hashes.
        self._hash = hashed
        self._methods = methods

    def __repr__(self) -> str:
        return self._repr

    def __str__(self) -> str:
        return self._repr

    # The comparisons give what the operator gave on the server, usually a ``bool``.

    def __eq__(self, other: object) -> Any:
        if isinstance(other, RemoteObject):
            if other._references is not self._references:
                # The servers of two sessions cannot compare their objects.
                return False
            if other._ref == self._ref:
                return True
        return self._references.compare(self, "eq", other)

    def __ne__(self, other: object) -> Any:
        if isinstance(other, RemoteObject):
            if other._references is not self._references:
                return True
            if other._ref == self._ref:
                return False
        return self._references.compare(self, "ne", other)

    def __lt__(self, other: object) -> Any:
        return self._references.operation(self, "lt", other)

    def __le__(self, other: object) -> Any:
        return self._references.operation(self, "le", other)

    def __gt__(self, other: object) -> Any:
        return self._references.operation(self, "gt", other)

    def __ge__(self, other: object) -> Any:
        return self._references.operation(self, "ge", other)

    def __bool__(self) -> bool:
        return bool(self._references.operation(self, "bool"))

    def __hash__(self) -> int:
        if self._hash is None:
            raise TypeError(f"A remote object of '{self._type}' is unhashable, as its object on the server is.")
        return self._hash

    def __getattr__(self, name: str) -> Any:
        # Only called for attributes that the remote object does not have, so for every name of its object.
        type_name = object.__getattribute__(self, "_type")
        if name.startswith("_"):
            raise AttributeError(
                f"A remote object of '{type_name}' has no attribute '{name}' here: names that start with '_' stay "
                "on the server."
            )
        references = object.__getattribute__(self, "_references")
        if name in object.__getattribute__(self, "_methods"):
            # Getting the method asks nothing, but like any use, it fails for a session that has ended.
            references.check_session(self)
            return RemoteMethod(self, name)
        return references.get_attribute(self, name)

    def __copy__(self) -> "RemoteObject":
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> "RemoteObject":
        return self

    def __reduce_ex__(self, protocol: typing.SupportsIndex) -> typing.NoReturn:
        raise TypeError(f"A remote object of '{self._type}' travels only to the keywords of its own session.")


class RemoteMethod:
    """A method of an object that stays on the server: calling it calls the method there, with one request."""

    __slots__ = ("_name", "_remote")

    def __init__(self, remote: RemoteObject, name: str) -> None:
        self._remote = remote
        self._name = name

    def __call__(self, *args: object, **kwargs: object) -> Any:
        return self._remote._references.call_method(self._remote, self._name, args, kwargs)

    def __repr__(self) -> str:
        return f"<remote method {self._name} of {self._remote!r}>"

    def __reduce_ex__(self, protocol: typing.SupportsIndex) -> typing.NoReturn:
        raise TypeError(
            f"The method '{self._name}' of a remote object of '{self._remote._type}' does not travel: call it, or "
            "pass the remote object."
        )


# The special methods of the operations that a reference may name, which only the remote objects of objects that have
# them have.


def _remote_len(self: RemoteObject) -> int:
    return cast(int, self._references.operation(self, "len"))


def _remote_contains(self: RemoteObject, item: object) -> bool:
    return bool(self._references.operation(self, "contains", item))


def _remote_getitem(self: RemoteObject, key: object) -> Any:
    return self._references.operation(self, "getitem", key)


def _remote_iter(self: RemoteObject) -> Iterator[Any]:
    if "next" in self._operations:
        # An iterator is its own iterator, as on the server.
        return cast(Iterator[Any], self)
    return iter(self._references.operation(self, "iter"))


def _remote_next(self: RemoteObject) -> Any:
    return self._references.operation(self, "next")


def _remote_call(self: RemoteObject, *args: object, **kwargs: object) -> Any:
    return self._references.operation(self, "call", *args, **kwargs)


_SPECIAL_METHODS: dict[str, tuple[str, Callable[..., Any]]] = {
    "call": ("__call__", _remote_call),
    "contains": ("__contains__", _remote_contains),
    "getitem": ("__getitem__", _remote_getitem),
    "iter": ("__iter__", _remote_iter),
    "len": ("__len__", _remote_len),
    "next": ("__next__", _remote_next),
}

# A class of remote objects for each set of operations, so that a remote object has exactly the special methods that
# its object has, as `isinstance()` checks and Robot Framework see them.
_REMOTE_CLASSES: dict[frozenset[str], type[RemoteObject]] = {frozenset(): RemoteObject}
_REMOTE_CLASSES_LOCK = Lock()


def _remote_class(operations: Sequence[str]) -> type[RemoteObject]:
    """The class of the remote objects whose objects have ``operations``; an operation that it does not know counts
    as none."""
    known = frozenset(operation for operation in operations if operation in _SPECIAL_METHODS)
    with _REMOTE_CLASSES_LOCK:
        cls = _REMOTE_CLASSES.get(known)
        if cls is None:
            namespace: dict[str, Any] = {"__slots__": (), "__module__": RemoteObject.__module__, "_operations": known}
            for operation in sorted(known):
                special, function = _SPECIAL_METHODS[operation]
                namespace[special] = function
            cls = _REMOTE_CLASSES[known] = type("RemoteObject", (RemoteObject,), namespace)
    return cls


# The built-in exceptions that the client raises as such for an object request, by their names.
_KEPT_ERRORS: dict[str, type[Exception]] = {name: getattr(builtins, name) for name in OBJECT_ERRORS}


# What the suite tried with an operation, in words, for the message of a refused request; ``<object>`` stands for the
# description of the remote object.
_OPERATION_WORDS: dict[str, str] = {
    "eq": "compare <object> with ==",
    "ne": "compare <object> with !=",
    "lt": "compare <object> with <",
    "le": "compare <object> with <=",
    "gt": "compare <object> with >",
    "ge": "compare <object> with >=",
    "bool": "get the truth value of <object>",
    "len": "get the length of <object>",
    "contains": "look for an item in <object>",
    "getitem": "get an item of <object>",
    "iter": "iterate over <object>",
    "next": "get the next item of <object>",
    "call": "call <object>",
}


def _operation_words(operation: str, remote: RemoteObject) -> str:
    """What applying ``operation`` to ``remote`` tries, in words."""
    words = _OPERATION_WORDS.get(operation, f"apply '{operation}' to <object>")
    return words.replace("<object>", remote._repr)


def _object_failure(error: RunKeywordError) -> Exception:
    """The exception for what the object on the server raised: with its own type where Python relies on it."""
    kept = _KEPT_ERRORS.get(error.type) if error.type is not None else None
    if kept is not None:
        raised = StopIteration() if kept is StopIteration else kept(error.message)
        if error.traceback:
            # Robot Framework logs the notes with the traceback, as it logs the details of a RemoteError.
            raised.add_note(_REMOTE_MARK + error.traceback)
        return raised
    message = f"{error.type}: {error.message}" if error.type else error.message
    failure: Exception = RemoteError(message, _REMOTE_MARK + error.traceback if error.traceback else "")
    return failure


class _ForeignRemoteObjectError(TypeError):
    """A remote object of another session, which cannot travel in this one."""

    def __init__(self, remote: RemoteObject) -> None:
        self.type_name = remote._type
        self.ended = remote._references.ended
        belongs = (
            "a session that has ended" if self.ended else "a session of another suite, test or import of JsonRpcRemote"
        )
        super().__init__(f"A remote object of '{self.type_name}' belongs to {belongs}.")
        self.belongs = belongs


class _RemoteObjects(References[RemoteObject]):
    """The references of one session on the client: the remote objects that stand for them, and their release.

    The release callback of a remote object runs in whatever thread drops its last reference, also inside the
    garbage collector, so it only records the release under the lock and schedules a flush on the session's loop.
    The lock is reentrant, since that thread may hold it already.
    """

    def __init__(self, resources: "_SessionResources", session: Callable[[], "_Session | None"]) -> None:
        super().__init__()
        self._resources = resources
        # The session, by a weak reference: the remote objects must not keep it.
        self._session = session
        self._lock = RLock()
        self._objects: weakref.WeakValueDictionary[str, RemoteObject] = weakref.WeakValueDictionary()
        # The counts to release, by the text of the reference, in the order in which they were released.
        self._pending: dict[str, int] = {}
        self._flush_scheduled = False
        # Keeps the flushes alive while they run; asyncio holds only weak references to tasks.
        self._flushes: set[asyncio.Task[None]] = set()
        # Set once the session has ended: the server drops its objects then, so there is nothing more to release.
        self.ended = False

    def reference_of(self, value: object) -> ReferenceForm | None:
        if not isinstance(value, RemoteObject):
            return None
        if value._references is not self:
            raise _ForeignRemoteObjectError(value)
        return {REF_KEY: value._ref}

    def resolve(self, data: ReferenceForm, carried: dict[str, RemoteObject]) -> RemoteObject:
        text = data[REF_KEY]
        type_name = data.get(REF_TYPE_KEY, "object")
        shown = data.get(REF_REPR_KEY, f"<{type_name} object>")
        with self._lock:
            remote = self._objects.get(text)
            if remote is None:
                count = [0]
                cls = _remote_class(data.get(REF_OPERATIONS_KEY, []))
                methods = frozenset(data.get(REF_METHODS_KEY, []))
                remote = cls(text, type_name, shown, self, count, data.get(REF_HASH_KEY), methods)
                weakref.finalize(remote, self._released, text, count).atexit = False
                self._objects[text] = remote
            else:
                # The latest description of the object.
                remote._repr = shown
        carried[text] = remote
        return remote

    def count(self, carried: dict[str, RemoteObject]) -> None:
        with self._lock:
            for remote in carried.values():
                remote._count[0] += 1

    def close(self) -> None:
        """The session has ended. Without the lock: it may run while a stuck thread holds it."""
        self.ended = True

    # --- object requests, from Robot Framework's thread ------------------------------------------------------------

    def get_attribute(self, remote: RemoteObject, name: str) -> Any:
        session = self._session_of(remote)
        params = GetAttributeParams(ref=remote._ref, name=name)
        action = f"read the attribute '{name}' of {remote._repr}"
        return self._send(session, lambda server: server.get_attribute(params), action)

    def call_method(self, remote: RemoteObject, name: str, args: Sequence[object], kwargs: Mapping[str, object]) -> Any:
        session = self._session_of(remote)
        encoded_kwargs = {key: _encode_operand(session, value, key) for key, value in kwargs.items()}
        params = CallMethodParams(
            ref=remote._ref,
            name=name,
            args=[_encode_operand(session, value, str(index)) for index, value in enumerate(args, start=1)],
            kwargs=encoded_kwargs,
        )
        # Without the arguments, which may hold secrets.
        logger.debug(f"Calling the method '{name}' of a remote object of '{remote._type}'.")
        action = f"call the method '{name}' of {remote._repr}"
        return self._send(session, lambda server: server.call_method(params), action)

    def operation(self, remote: RemoteObject, operation: str, *args: object, **kwargs: object) -> Any:
        """Apply ``operation`` to the object of ``remote``, with the other operands ``args`` and, for ``call``, the
        named arguments ``kwargs``."""
        session = self._session_of(remote)
        params = OperationParams(
            ref=remote._ref,
            operation=operation,
            args=[_encode_operand(session, value, str(index)) for index, value in enumerate(args, start=1)],
            kwargs={key: _encode_operand(session, value, key) for key, value in kwargs.items()} or None,
        )
        return self._send(session, lambda server: server.operation(params), _operation_words(operation, remote))

    def compare(self, remote: RemoteObject, operation: str, other: object) -> Any:
        """``==`` or ``!=`` on the server; ``NotImplemented`` for a value that cannot travel, as Python expects of a
        comparison that does not apply, so that it compares by identity."""
        session = self._session_of(remote)
        try:
            operand = _encode_operand(session, other, "1")
        except Exception:
            return NotImplemented
        params = OperationParams(ref=remote._ref, operation=operation, args=[operand])
        return self._send(session, lambda server: server.operation(params), _operation_words(operation, remote))

    def check_session(self, remote: RemoteObject) -> "_Session":
        """The session of ``remote``; a ``TypeError`` if it has ended."""
        session = self._session()
        if self.ended or session is None:
            raise TypeError(f"A remote object of '{remote._type}' belongs to a session that has ended.")
        return session

    def _session_of(self, remote: RemoteObject) -> "_Session":
        """The session to ask about ``remote``; raises without a request if there is none to ask."""
        session = self.check_session(remote)
        if current_thread() is self._resources.thread:
            # It would wait for its own thread.
            raise RuntimeError(
                f"A remote object of '{remote._type}' cannot ask the server on the event loop of its session."
            )
        return session

    def _send(
        self, session: "_Session", request: Callable[[ServerEndpoint], Awaitable[RunKeywordResult]], action: str
    ) -> Any:
        """Send ``request`` on the session's loop, wait for its result, and give its value. A refusal of the server
        fails with ``action``, what the suite tried in words, in front of the message of the server."""
        log_level = _robot_log_level()
        call = session.submit(session.object_request(request, log_level))
        try:
            try:
                result = call.result()
            except BaseException:
                # Also when the wait is interrupted, as by a timeout of Robot Framework: the request goes on, and the
                # session releases the references of its result. On Windows, the timeout may only come once the
                # result is there, which then nobody decodes.
                if not call.cancel():
                    session.release_unread(call)
                raise
        except JsonRpcResponseError as error:
            raise _response_failure(error, f"Cannot {action}: ") from None
        except (ConnectionError, concurrent.futures.CancelledError) as error:
            if not session.lost:
                raise
            raise session.lost_error() from error
        finally:
            # The messages that the object logged on the server, while no keyword call writes them. Only in a thread
            # whose messages Robot Framework takes; otherwise they wait for the next drain there.
            if current_thread().name in LOGGING_THREADS:
                session.client_endpoint.log_sink.drain()
        if result.error is not None:
            raise _object_failure(result.error)
        try:
            return session.value_format.decode(result.result, check=False)
        except PickleNotAgreedError:
            reason = "rpc_pickles is off" if not session.reads_pickles else "no pickles are agreed"
            raise TypeError(f"The server sent the value as a pickle, but {reason}.") from None

    def unread(self, texts: set[str]) -> None:
        """Release the references of a result that the client did not decode in full, or not at all, once each."""
        for text in texts:
            self._release(text, 1)

    def _released(self, text: str, count: list[int]) -> None:
        """The callback of a remote object that Python collected, in whatever thread that happened."""
        if count[0] != 0:
            self._release(text, count[0])

    def _release(self, text: str, count: int) -> None:
        """Release ``count`` results of the reference ``text``, in whatever thread; a flush on the loop sends it."""
        with self._lock:
            loop = self._resources.loop
            if self.ended or loop is None:
                return
            self._pending[text] = self._pending.get(text, 0) + count
            if self._flush_scheduled:
                return
            try:
                loop.call_soon_threadsafe(self._start_flush)
            except RuntimeError:
                # The loop is closed: the session has ended, and the server drops its objects.
                self._pending.clear()
                return
            self._flush_scheduled = True

    def _start_flush(self) -> None:
        # On the session's loop. The flush takes the pending releases only when it runs, so a keyword call that
        # flushes first sends them ahead of its request.
        task = asyncio.get_running_loop().create_task(self.flush())
        self._flushes.add(task)
        task.add_done_callback(self._flushes.discard)

    async def flush(self) -> None:
        """Send the pending releases in one notification, on the session's loop."""
        with self._lock:
            pending, self._pending = self._pending, {}
            self._flush_scheduled = False
            endpoint = self._resources.endpoint
            if not pending or self.ended or endpoint is None:
                return
        params = ReleaseReferencesParams(
            references=[ReleasedReference(ref=text, count=count) for text, count in pending.items()]
        )
        # The connection may be gone; the server drops the objects of the session then.
        with contextlib.suppress(Exception):
            await endpoint.server.release_references(params)


def _encode_operand(session: "_Session", value: object, label: str) -> AnyType:
    """An argument of an object request in the value format of the session; one that may not travel fails here."""
    try:
        return session.value_format.encode(value)
    except _ForeignRemoteObjectError as error:
        raise TypeError(
            f"Argument {label} holds a remote object of '{error.type_name}' that belongs to {error.belongs}."
        ) from None
    except ValueCannotTravelError as error:
        raise TypeError(
            f"Argument {label} of type '{error.type_name}' cannot be sent: it is not JSON, "
            f"and {_without_pickles(session)}."
        ) from None


def _accepts_text(hint: Any) -> bool:
    """Whether a type hint accepts ``str`` somewhere, also as a member of a union or as the type of items."""
    return hint is str or any(_accepts_text(argument) for argument in typing.get_args(hint))


def _with_remote_objects(hint: Any) -> Any:
    """``hint`` with ``RemoteObject`` next to each ``str`` in it.

    Robot Framework turns any value into a string where a type accepts one, also a remote object. With the class of
    the remote object next to it, the remote object goes to the server unchanged, and Robot Framework converts the
    object there, as for a local library.
    """
    if hint is str:
        return typing.Union[str, RemoteObject]
    origin, arguments = typing.get_origin(hint), typing.get_args(hint)
    if origin is None or not arguments:
        return hint
    converted = tuple(_with_remote_objects(argument) for argument in arguments)
    if origin in (typing.Union, types.UnionType):
        return typing.Union[converted]
    try:
        return origin[converted]
    except TypeError:
        return hint


def _without_pickles(session: "_Session") -> str:
    """Why the session sends and unpickles no pickles."""
    return "rpc_pickles is off" if not session.reads_pickles else "the server reads no pickles"


_POSITIONAL_KINDS = (ArgumentKind.POSITIONAL_ONLY, ArgumentKind.POSITIONAL_OR_NAMED, None)
_NAMED_KINDS = (ArgumentKind.POSITIONAL_OR_NAMED, ArgumentKind.NAMED_ONLY, None)


def _encode_arguments(
    session: "_Session",
    keyword: KeywordDefinition,
    args: Sequence[Any],
    named: Mapping[str, Any],
    declared_type: Callable[[str | None], Any],
) -> tuple[list[Any], dict[str, Any]]:
    """The arguments of a call in the value format of the session; one that may not travel fails the call."""
    positional = [arg for arg in keyword.args if arg.kind in _POSITIONAL_KINDS]
    var_positional = next((arg for arg in keyword.args if arg.kind == ArgumentKind.VAR_POSITIONAL), None)
    by_name = {arg.name: arg for arg in keyword.args if arg.kind in _NAMED_KINDS}
    var_named = next((arg for arg in keyword.args if arg.kind == ArgumentKind.VAR_NAMED), None)

    def encode(value: Any, argument: ArgumentDefinition | None, label: str) -> Any:
        declared = declared_type(argument.type) if argument is not None else NOT_DECLARED
        try:
            return session.value_format.encode(value, declared)
        except _ForeignRemoteObjectError as error:
            raise TypeError(
                f"Argument '{label}' holds a remote object of '{error.type_name}' that belongs to {error.belongs}."
            ) from None
        except ValueCannotTravelError as error:
            raise TypeError(
                f"Argument '{label}' of type '{error.type_name}' cannot be sent: it is not JSON, "
                f"and {_without_pickles(session)}."
            ) from None

    encoded_args = []
    for index, value in enumerate(args):
        argument = positional[index] if index < len(positional) else var_positional
        encoded_args.append(encode(value, argument, argument.name if argument is not None else str(index + 1)))
    encoded_named = {key: encode(value, by_name.get(key, var_named), key) for key, value in named.items()}
    return encoded_args, encoded_named


def _decode_return_value(
    session: "_Session", keyword: KeywordDefinition, data: Any, declared_type: Callable[[str | None], Any]
) -> Any:
    """The return value of a call from the value format of the session, by the declared return type."""
    try:
        # Unchecked: Robot Framework converts what decoding leaves, as for a local library.
        return session.value_format.decode(data, declared_type(keyword.return_type), check=False)
    except PickleNotAgreedError:
        reason = "rpc_pickles is off" if not session.reads_pickles else "no pickles are agreed"
        raise TypeError(f"The server sent the return value as a pickle, but {reason}.") from None
    except ValueDoesNotFitError as error:
        raise ValueError(error.describe("Return value")) from None


def _attempts(count: int) -> str:
    return f"{count} attempt" if count == 1 else f"{count} attempts"


def _state_after_reimport(
    definition: LibraryDefinition | None, started_server: bool, capabilities: ServerCapabilities | None
) -> str:
    """The end of the warning after a reconnect: what the new import means for the library's server-side state."""
    shared_execution = capabilities is not None and capabilities.shared_execution is True
    if definition is not None and definition.scope == "GLOBAL" and shared_execution and not started_server:
        # A server that runs all sessions in one Robot Framework execution keeps one instance of a GLOBAL library
        # for the lifetime of its process. A server that the client started is a new process after a reconnect.
        return (
            "the remote library was imported again; its library scope is GLOBAL, "
            "so its server-side state is kept unless the server restarted."
        )
    return "the remote library was imported again, so its server-side state was reset."


def _definition_changes(registered: LibraryDefinition | None, current: LibraryDefinition | None) -> str:
    """Describe how ``current`` differs from ``registered``; empty if they are equal."""
    if registered is None or current is None:
        return "" if registered is current else "the definition is missing"
    old = {keyword.name: keyword for keyword in registered.keywords}
    new = {keyword.name: keyword for keyword in current.keywords}
    changes = [
        f"{label}: {', '.join(names)}"
        for label, names in (
            ("keywords added", [name for name in new if name not in old]),
            ("keywords removed", [name for name in old if name not in new]),
            ("keywords changed", [name for name in new if name in old and new[name] != old[name]]),
            (
                "library attributes changed",
                [
                    field.name
                    for field in fields(registered)
                    if field.name != "keywords" and getattr(registered, field.name) != getattr(current, field.name)
                ],
            ),
        )
        if names
    ]
    if changes:
        return "; ".join(changes)
    return "" if registered.keywords == current.keywords else "the order of the keywords changed"


# A scope of the client's run, by its result in Robot Framework.
_ScopeResult: TypeAlias = result.TestSuite | result.TestCase | result.Keyword

# A report of a scope's start or end to the server.
_ScopeReport: TypeAlias = StartScopeParams | EndScopeParams


def _kind_of(scope: _ScopeResult) -> ScopeKind:
    if isinstance(scope, result.TestSuite):
        return ScopeKind.SUITE
    if isinstance(scope, result.TestCase):
        return ScopeKind.TEST
    return ScopeKind.KEYWORD


def _suites_and_test(node: Any) -> list[_ScopeResult]:
    """The suites and the test that run around ``node``, a result of Robot Framework and one of them itself, outermost
    first. Its ``parent`` chain reaches the outermost suite, also through the suites that do not import the library."""
    scopes: list[_ScopeResult] = []
    while node is not None:
        if isinstance(node, (result.TestSuite, result.TestCase)):
            scopes.append(node)
        node = node.parent
    scopes.reverse()
    return scopes


def _start_of_suite_or_test(scope: "result.TestSuite | result.TestCase") -> StartScopeParams:
    source = str(scope.source) if scope.source else None
    if isinstance(scope, result.TestSuite):
        return StartScopeParams(
            kind=ScopeKind.SUITE,
            id=scope.id,
            name=scope.name,
            full_name=scope.full_name,
            doc=scope.doc or None,
            source=source,
        )
    return StartScopeParams(
        kind=ScopeKind.TEST,
        id=scope.id,
        name=scope.name,
        full_name=scope.full_name,
        doc=scope.doc or None,
        tags=list(scope.tags) or None,
        source=source,
        lineno=scope.lineno,
    )


def _start_of_keyword(data: running.Keyword, scope: result.Keyword) -> StartScopeParams:
    """The start of a user keyword: arguments and assignment as written, the place of the call, as listeners get it."""
    keyword_type = scope.type if scope.type in (item.value for item in KeywordType) else KeywordType.KEYWORD
    return StartScopeParams(
        kind=ScopeKind.KEYWORD,
        id=scope.id,
        name=scope.name or "",
        full_name=scope.full_name,
        doc=scope.doc or None,
        tags=list(scope.tags) or None,
        source=str(data.source) if data.source else None,
        lineno=data.lineno,
        args=[arg if isinstance(arg, str) else safe_str(arg) for arg in scope.args],
        assign=list(data.assign),
        owner=scope.owner,
        type=KeywordType(keyword_type),
    )


def _end_of(scope: _ScopeResult) -> EndScopeParams:
    status = scope.status if scope.status in (item.value for item in ScopeStatus) else ScopeStatus.FAIL
    return EndScopeParams(
        kind=_kind_of(scope),
        id=scope.id,
        status=ScopeStatus(status),
        message=scope.message or None,
        start_time=scope.start_time.isoformat() if scope.start_time is not None else None,
        end_time=scope.end_time.isoformat() if scope.end_time is not None else None,
    )


def _report_peer_problem(log_sink: _LogSink, uri: str, problem: str) -> None:
    """Write a problem that the peer reports to Robot Framework: it drops what the peer logs on the worker thread."""
    log_sink.submit(f"Problem with a message from '{uri}': {problem}", "ERROR", False, None)


class _ClientEndpoint(ClientEndpoint):
    def __init__(self, log_sink: _LogSink | None = None, log_level: str | None = None) -> None:
        self.log_sink = log_sink if log_sink is not None else _LogSink()
        # The log level to report when the session starts, and from then on the one reported last.
        self.log_level = log_level
        # Set after initialize/import so the graceful teardown can finalize the
        # library and decide whether the server supports the exit notification.
        self.library_token: str | None = None
        self.server_capabilities: ServerCapabilities | None = None

    @property
    def server(self) -> ServerEndpoint:
        """The server at the other end of the connection; the peer keeps this one object."""
        return self.remote(ServerEndpoint)

    async def log(self, params: LogParams) -> None:
        level = params.level.value if params.level is not None else "INFO"
        message = _REMOTE_MARK + params.message if level in ("DEBUG", "TRACE") else params.message
        self.log_sink.submit(message, level, params.html or False, params.console)

    async def report_log_level(self, log_level: str | None) -> None:
        """Tell the server ``log_level`` if it is not the level reported last."""
        if log_level is None or log_level == self.log_level:
            return

        self.log_level = log_level
        await self.server.set_log_level(SetLogLevelParams(log_level=log_level))

    async def graceful_shutdown(self, timeout: float | None) -> None:
        """Best-effort protocol teardown: finalize_library -> shutdown -> exit.

        Runs while a session is being stopped. It must neither hang (the peer has no
        request timeout) nor raise (it may run from a finalizer or with a half-closed
        connection), so every step is time-bounded and its errors are suppressed.
        """
        if self.rpc_peer is None:
            return

        if self.library_token is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(
                    self.server.finalize_library(FinalizeLibraryParams(token=self.library_token)), timeout
                )

        with contextlib.suppress(Exception):
            await asyncio.wait_for(self.server.shutdown(ShutdownParams()), timeout)

        if self.server_capabilities is not None and self.server_capabilities.support_exit:
            with contextlib.suppress(Exception):
                await self.server.exit(ExitParams())


def _split_command(command: str) -> list[str]:
    """Split the command of a ``stdio:`` or ``pipe:`` URI as a POSIX shell does; on Windows, a backslash is ordinary."""
    lexer = shlex.shlex(command, posix=True)
    lexer.whitespace_split = True
    lexer.commenters = ""
    if sys.platform == "win32":
        lexer.escape = ""
    return list(lexer)


# The schemes whose URI can be a list: those with a command.
_LIST_SCHEMES = ("pipe:", "stdio:")


def _uri_from_list(uri: Sequence[object]) -> str:
    """The string form of a URI given as a list: its scheme, followed by its command as a POSIX shell quotes it.

    The first element is the scheme, alone or in front of the program; the others are the arguments.
    ``_split_command()`` gives the command back, element by element, with the rules of every platform.
    """
    elements = [str(element) for element in uri]
    first = elements[0] if elements else ""
    for scheme in _LIST_SCHEMES:
        if not first.lower().startswith(scheme):
            continue
        program = first[len(scheme) :]
        command = [program, *elements[1:]] if program else elements[1:]
        # The scheme followed by // names a pipe or is refused, as in a string URI.
        if command and not program.startswith("//"):
            joined = shlex.join(command)
            if joined.startswith("//"):
                # A program such as //server/share/tool.exe, which pipe:// would turn into the name of a pipe.
                joined = "'" + command[0].replace("'", "'\"'\"'") + "'" + joined[len(shlex.quote(command[0])) :]
            return scheme + joined
        break
    raise ValueError(
        "A list for uri must hold the command of a pipe: or stdio: URI, "
        f"as in ['pipe:', 'robot-jsonrpcremote-server', 'MyLibrary'], not {list(uri)!r}."
    )


class _SessionResources:
    """Mutable runtime state shared with the session finalizer.

    Held separately from ``_Session`` so the finalizer can reference it without
    capturing ``self`` -- a bound-method/self reference would keep the session
    alive and prevent the finalizer from ever running on garbage collection.
    """

    __slots__ = ("ended", "endpoint", "loop", "peer", "process", "thread")

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.peer: JsonRpcPeer | None = None
        self.thread: Thread | None = None
        self.endpoint: _ClientEndpoint | None = None
        # The server subprocess that the session started, for a stdio: or pipe: URI with a command.
        self.process: asyncio.subprocess.Process | None = None
        # Set once the session's worker has ended; its loop runs nothing more after that.
        self.ended = Event()


def _run_on_loop(
    resources: _SessionResources,
    loop: asyncio.AbstractEventLoop,
    make_coro: Callable[[], Coroutine[Any, Any, Any]],
    timeout: float | None,
) -> None:
    """Run the coroutine ``make_coro`` creates on the worker's ``loop`` and wait for it. Never raises.

    The coroutine is created on the loop, and only while the worker still runs its session there,
    so a loop that is finishing or closed leaves none unawaited. Waiting ends when the coroutine is
    done, when the worker has ended, or after ``timeout``.
    """
    done = Event()
    # Keeps the task alive while it runs; asyncio holds only weak references to tasks.
    tasks: list[asyncio.Task[Any]] = []

    def finished(task: asyncio.Task[Any]) -> None:
        if not task.cancelled():
            # Retrieved: the teardown is best effort, its errors are of no use to anybody.
            task.exception()
        done.set()

    def start() -> None:
        # On the worker's loop: once the worker has finished its session, there is nothing to tear down.
        if resources.loop is not loop:
            done.set()
            return
        task = loop.create_task(make_coro())
        tasks.append(task)
        task.add_done_callback(finished)

    try:
        loop.call_soon_threadsafe(start)
    except RuntimeError:
        # The loop is closed.
        return
    deadline = None if timeout is None else time.monotonic() + timeout
    while not done.wait(_TEARDOWN_POLL_INTERVAL):
        # A worker that has ended runs nothing more: waiting longer cannot help.
        if resources.ended.is_set() or (deadline is not None and time.monotonic() >= deadline):
            return


def _finalize_session(resources: _SessionResources, timeout: float | None) -> None:
    """Stop the peer and join the worker thread. Idempotent, self-free and never raises.

    Each step is bounded by ``timeout``, since the worker may not process the teardown.
    The backstop for a started server and the release of the resources always run.
    """
    peer = resources.peer
    loop = resources.loop
    thread = resources.thread
    try:
        if peer is not None and loop is not None:
            # Best-effort graceful protocol teardown (finalize/shutdown/exit) while the
            # connection is still alive, before tearing down the transport.
            endpoint = resources.endpoint
            if endpoint is not None:
                _run_on_loop(resources, loop, functools.partial(endpoint.graceful_shutdown, timeout), timeout)
            _run_on_loop(resources, loop, peer.stop, timeout)
        if thread is not None:
            # join() raises if the worker thread itself ends the session.
            with contextlib.suppress(Exception):
                thread.join(timeout)
    finally:
        # Backstop in case close_connection never reaped the server subprocess.
        process = resources.process
        if process is not None and process.returncode is None:
            with contextlib.suppress(Exception):
                process.kill()
        resources.loop = None
        resources.peer = None
        resources.thread = None
        resources.endpoint = None
        resources.process = None


class _Session:
    def __init__(
        self,
        uri: str,
        library_name: str | None,
        library_args: Sequence[Any] | None,
        library_kw_args: dict[str, Any] | None,
        timeout: float | None = 30.0,
        log_sink: _LogSink | None = None,
        log_level: str | None = None,
        pickles: bool = True,
        client_scopes: bool = True,
    ) -> None:
        self._uri = uri
        # Whether the client reads pickles; with rpc_pickles=False, it states none in `initialize`.
        self.reads_pickles = pickles
        # Whether the client may report its scopes; with rpc_client_scopes=False, it reports none.
        self._client_scopes = client_scopes
        # Whether the session gets the reports of the client's scopes: the server offered them in `initialize`.
        self.follows_scopes = False
        # The scopes whose start the session got and whose end it did not, outermost first; only used on the test
        # thread.
        self.known_scopes: list[_ScopeResult] = []
        # The value format that the session agreed with the server in `initialize`.
        self.value_format = ValueFormat()
        self._library_name = library_name
        self._library_args = library_args
        self._library_kw_args = library_kw_args
        self._timeout = timeout

        self._res = _SessionResources()
        # The remote objects of the session; they refer to the resources, never to the session.
        self.references = _RemoteObjects(self._res, weakref.ref(self))
        self.initialized = Event()
        # Set once the worker has ended; from then on, the session runs no more calls. Shared with
        # the resources, so that ending the session stops waiting for a worker that has ended.
        self.ended = self._res.ended
        # Calls handed to the worker that are not done yet; guarded by _calls_lock.
        self._calls: set[concurrent.futures.Future[Any]] = set()
        self._calls_lock = Lock()
        self._finalizer = weakref.finalize(self, _finalize_session, self._res, self._timeout)

        self.server_capabilities: ServerCapabilities | None = None
        self.server_info: ServerInfo | None = None
        self.library_definition: LibraryDefinition | None = None
        self.library_token: str | None = None
        # Why the session failed to start (connecting or the handshake); nothing else.
        self.start_error: BaseException | None = None
        # Why the connection of the started session ended, unless it closed cleanly.
        self.connection_error: BaseException | None = None
        # Exit code of the server that the session started, once close_connection() has released it.
        self.process_returncode: int | None = None
        # Whether the session started its server process, for a stdio: or pipe: URI with a command; the
        # resources drop the process once it is reaped, so they cannot tell it later.
        self.started_server = False
        # Set when the client ends the session itself; the end of its connection is then no loss.
        self.closed_by_client = False

        self.client_endpoint = _ClientEndpoint(log_sink, log_level)
        self._res.endpoint = self.client_endpoint

    @property
    def peer(self) -> JsonRpcPeer:
        if self._res.peer is None:
            raise RuntimeError("Peer is not initialized yet")

        return self._res.peer

    @property
    def loop(self) -> asyncio.AbstractEventLoop:
        if self._res.loop is None:
            raise RuntimeError("Event loop is not initialized yet")

        return self._res.loop

    def _run(self) -> None:
        try:
            if sys.platform == "win32":
                # Whatever event loop policy a library has set: only the proactor can start a server over stdio
                # and use named pipes.
                asyncio.run(self._run_client(), loop_factory=asyncio.ProactorEventLoop)
            else:
                asyncio.run(self._run_client())
        except (Exception, asyncio.CancelledError):
            # Raising it would only make the thread print it: the error has already reached
            # the caller it concerns, as start_error or as the error of the failed call, and a
            # cancellation that ends the session concerns no caller.
            _logger.debug("Session for '%s' ended with an error", self._uri, exc_info=True)
        finally:
            self._end()

    def _end(self) -> None:
        """Mark the session as ended and fail the calls that its worker will never run."""
        self.references.close()
        with self._calls_lock:
            self.ended.set()
            stranded = [call for call in self._calls if not call.done()]
        # Outside the lock: failing a call runs its done-callback, which takes the lock.
        for call in stranded:
            with contextlib.suppress(concurrent.futures.InvalidStateError):
                call.set_exception(self._closed_error())

    async def _run_client(self) -> None:
        self._res.loop = asyncio.get_event_loop()
        try:
            try:
                try:
                    await self._start_peer()

                    await self._initialize_server()
                except Exception as e:
                    self.start_error = e
                if self.start_error is not None:
                    # Release the connection and a server that the session started before the failure is
                    # reported, so a failed start leaves nothing behind. Not in the except block:
                    # wait_closed() can raise the cause of the start error again, and Python would
                    # make the start error its context, a cycle that crashes Robot Framework.
                    with contextlib.suppress(Exception):
                        await self.close_connection()
                    raise self.start_error
            finally:
                self.initialized.set()

            try:
                if self._res.peer is not None:
                    try:
                        await self._res.peer.completion
                    except Exception as e:
                        self.connection_error = e
                        raise
            finally:
                await self.close_connection()
        finally:
            self._res.loop = None
            self._res.peer = None
            self._res.thread = None

    async def _start_peer(self) -> None:
        self._res.peer = JsonRpcPeer(
            *await self.create_connection(),
            # Not a bound method of the session: the resources hold the peer and must not refer to the session.
            on_problem=functools.partial(_report_peer_problem, self.client_endpoint.log_sink, self._uri),
        )

        self._res.peer.attach_endpoint(self.client_endpoint)

        self._res.peer.start()

    async def _initialize_server(self) -> None:
        initialize_result = await self.client_endpoint.server.initialize(
            InitializeParams(
                capabilities=ClientCapabilities(
                    pickle_protocol=pickle.HIGHEST_PROTOCOL if self.reads_pickles else None
                ),
                client_info=ClientInfo(name="RobotFramework JsonRpcRemote Client", version=__version__),
                log_level=self.client_endpoint.log_level,
            )
        )

        self.server_capabilities = initialize_result.capabilities
        self.server_info = initialize_result.server_info
        self.follows_scopes = (
            self._client_scopes
            and initialize_result.capabilities is not None
            and initialize_result.capabilities.client_scopes is True
        )
        own = pickle.HIGHEST_PROTOCOL if self.reads_pickles else None
        theirs = initialize_result.capabilities.pickle_protocol if initialize_result.capabilities else None
        self.value_format = ValueFormat(
            agreed_pickle_protocol(own, theirs), dict_types=(DotDict,), references=self.references
        )
        self.client_endpoint.server_capabilities = initialize_result.capabilities

        await self.client_endpoint.server.initialized(InitializedParams())

        import_result = await self.client_endpoint.server.import_library(
            ImportLibraryParams(
                name=self._library_name or "",
                args=list(self._library_args) if self._library_args is not None else None,
                kw_args=dict(self._library_kw_args) if self._library_kw_args else None,
            )
        )
        self.library_definition = import_result.definition
        self.library_token = import_result.token
        self.client_endpoint.library_token = import_result.token

    async def create_connection(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        # TODO: support further URI schemes/transports (websockets).
        parsed_uri = urlparse(self._uri)

        if parsed_uri.scheme == "tcp":
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(
                    parsed_uri.hostname,
                    parsed_uri.port if parsed_uri.port is not None else 8271,
                ),
                timeout=self._timeout,
            )
            return reader, writer

        if parsed_uri.scheme == "pipe":
            return await self._create_pipe_connection()

        if parsed_uri.scheme == "stdio":
            return await self._create_stdio_connection()

        raise ValueError(
            f"Unsupported URI scheme '{parsed_uri.scheme}'; supported schemes are 'tcp', 'pipe' and 'stdio'."
        )

    async def _create_pipe_connection(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Connect to the pipe of a ``pipe://<name>`` URI, or start the server of a ``pipe:<command>`` URI.

        The server gets a pipe of its own, and ``--pipe=<address>`` as its last argument.
        """
        rest = self._uri[len("pipe:") :]
        if rest.startswith("//"):
            name = rest[2:]
            if not name:
                raise ValueError("pipe URI must include a pipe name after the two slashes, as in 'pipe://<name>'.")
            return await asyncio.wait_for(open_pipe_connection(name), timeout=self._timeout)

        argv = _split_command(rest)
        if not argv:
            raise ValueError(
                "pipe URI must include a server command, as in 'pipe:<command>', or a pipe name, as in 'pipe://<name>'."
            )
        try:
            process, reader, writer = await asyncio.wait_for(
                # stdin: neither the server nor its child processes read the console of robot. stdout: where the
                # output of a stdio server goes too; not sys.stderr, which Robot Framework replaces during a keyword.
                create_pipe_subprocess(*argv, stdin=asyncio.subprocess.DEVNULL, stdout=2),
                timeout=self._timeout,
            )
        except FileNotFoundError as error:
            # pipe:robot, with the two slashes forgotten, would otherwise only say that robot was not found.
            raise FileNotFoundError(
                error.errno,
                f"{error.strerror}: {argv[0]!r} (pipe://<name> connects to a server that listens on a pipe)",
            ) from None
        self._res.process = process
        self.started_server = True
        return reader, writer

    async def _create_stdio_connection(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        """Spawn the server from a ``stdio:<command>`` URI and talk over its stdin/stdout."""
        rest = self._uri[len("stdio:") :]
        if rest.startswith("//"):
            # Two slashes mean a connection, as in pipe://<name>; a stdio URI has a command.
            raise ValueError(f"The command of a stdio URI follows 'stdio:' directly: write 'stdio:{rest[2:]}'.")
        argv = _split_command(rest)
        if not argv:
            raise ValueError(
                "stdio URI must include a server command, e.g. 'stdio:robot-jsonrpcremote-server --stdio Lib'."
            )

        process, reader, writer = await asyncio.wait_for(create_stdio_subprocess(*argv), timeout=self._timeout)
        self._res.process = process
        self.started_server = True
        return reader, writer

    async def close_connection(self) -> None:
        if self._res.peer is not None:
            self._res.peer.reader.feed_eof()
            self._res.peer.writer.close()
            with contextlib.suppress(Exception):
                try:
                    await self._res.peer.writer.wait_closed()
                except asyncio.CancelledError:
                    # All callers of wait_closed() share one close future, so another caller can
                    # cancel this wait; the session still releases its server below. Only a
                    # cancellation of the worker itself goes on.
                    task = asyncio.current_task()
                    if task is not None and task.cancelling():
                        raise

        # Closing the writer ended the input of a stdio server or the connection of a pipe
        # server; reap it, escalating to terminate/kill if it does not exit within the timeout.
        process = self._res.process
        if process is not None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(process.wait(), self._timeout)
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.terminate()
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(process.wait(), self._timeout)
            if process.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                # Wait for the killed process too, so its exit code is known.
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(process.wait(), self._timeout)
            self.process_returncode = process.returncode
            self._res.process = None

    def start(self) -> None:
        if self._res.thread is not None and self._res.thread.is_alive():
            return

        self._res.thread = Thread(target=self._run, daemon=True)
        self._res.thread.start()

    def stop(self) -> None:
        # First: the connection ends during the teardown, and that is no loss.
        self.closed_by_client = True
        # The server drops the objects of the session when its connection ends: nothing more to release.
        self.references.close()
        _finalize_session(self._res, self._timeout)

    @property
    def lost(self) -> bool:
        """Whether the connection of this started session ended without the client closing it."""
        if self.library_token is None or self.closed_by_client:
            return False
        # The read loop stops as soon as the connection ends, before the worker has cleaned up.
        peer = self._res.peer
        return self.ended.is_set() or peer is None or not peer.running

    def loss_cause(self) -> str:
        """Describe why the connection of this lost session ended."""
        # Wait for the worker to finish, bounded: close_connection() records the exit code of a started server.
        self.ended.wait(self._timeout)
        error = self.connection_error
        cause = "the connection was closed by the server" if error is None else _describe_error(error)
        if self.process_returncode is not None:
            cause += f" (server process exited with code {self.process_returncode})"
        return cause

    def lost_error(self, keyword: str | None = None) -> ConnectionError:
        """The error for a call on this lost session, or for ``keyword``, running when it was lost."""
        running = f" while running keyword '{keyword}'" if keyword is not None else ""
        return ConnectionError(f"Connection to '{self._uri}' was lost{running}: {self.loss_cause()}")

    def submit(self, coro: Coroutine[Any, Any, _T]) -> concurrent.futures.Future[_T]:
        """Run ``coro`` on the session's event loop.

        Raises ``ConnectionError`` if the session has not started or has ended. A call
        that the worker never runs, because it ends first, fails with it, too.
        """
        call: concurrent.futures.Future[_T] | None = None
        with self._calls_lock:
            loop = self._res.loop
            if loop is not None and not self.ended.is_set():
                # Scheduling raises RuntimeError if the loop has been closed meanwhile.
                with contextlib.suppress(RuntimeError):
                    call = asyncio.run_coroutine_threadsafe(coro, loop)
                    self._calls.add(call)
        if call is None:
            # Closed, so that it is not reported as never awaited.
            coro.close()
            raise self._closed_error()
        # Outside the lock: the callback runs right here if the call is already done.
        call.add_done_callback(self._call_done)
        return call

    def _call_done(self, call: concurrent.futures.Future[Any]) -> None:
        with self._calls_lock:
            self._calls.discard(call)

    def _closed_error(self) -> ConnectionError:
        return ConnectionError(f"Connection to '{self._uri}' is closed")

    async def report_scopes(self, reports: Sequence[_ScopeReport]) -> None:
        """Report starts and ends of the client's scopes, in order, each after the answer to the one before."""
        server = self.client_endpoint.server
        for report in reports:
            if isinstance(report, StartScopeParams):
                await server.start_scope(report)
            else:
                await server.end_scope(report)

    async def run_keyword(
        self,
        name: str,
        args: list[Any],
        named: dict[str, Any],
        log_level: str | None = None,
        scope_reports: Sequence[_ScopeReport] = (),
    ) -> RunKeywordResult:
        if self.library_token is None:
            raise RuntimeError("Library token is not initialized yet")

        # Releases that are pending go ahead of the request, whether or not their own flush has run yet.
        await self.references.flush()
        await self.client_endpoint.report_log_level(log_level)
        # The session knows the scopes in which the keyword runs before it runs.
        await self.report_scopes(scope_reports)
        return await self._result_of(
            self.client_endpoint.server.run_keyword(
                RunKeywordParams(library_token=self.library_token, name=name, args=args, kwargs=named)
            )
        )

    async def object_request(
        self, request: Callable[[ServerEndpoint], Awaitable[RunKeywordResult]], log_level: str | None
    ) -> RunKeywordResult:
        """Send a request about a remote object, after the pending releases, as a keyword call does."""
        await self.references.flush()
        await self.client_endpoint.report_log_level(log_level)
        return await self._result_of(request(self.client_endpoint.server))

    async def _result_of(self, request: Awaitable[RunKeywordResult]) -> RunKeywordResult:
        """The result of ``request``. If the caller stops waiting for it, as on a timeout of Robot Framework, the
        request goes on, and the references in its result are released when it arrives: the server counted them."""
        call = asyncio.ensure_future(request)
        try:
            return await asyncio.shield(call)
        except asyncio.CancelledError:
            call.add_done_callback(self.release_unread)
            raise

    def release_unread(
        self, call: "asyncio.Future[RunKeywordResult] | concurrent.futures.Future[RunKeywordResult]"
    ) -> None:
        """Release the references in the result of ``call``, which is done and which nobody decodes."""
        if call.cancelled() or call.exception() is not None:
            return
        result = call.result().result
        if result is not None:
            self.references.unread(self.value_format.references_in(result))


class SessionScope(Enum):
    TEST = "TEST"
    SUITE = "SUITE"
    GLOBAL = "GLOBAL"


def _scope_option(name: str, value: SessionScope | str) -> SessionScope:
    """Convert ``rpc_scope`` the way Robot Framework converts an argument to ``SessionScope``; errors name ``name``.

    Robot Framework passes a string through for the hint ``SessionScope | str``, and a library
    built on the client may pass one from Python, so the client converts it itself.
    """
    return cast(SessionScope, TypeInfo.from_type_hint(SessionScope).convert(value, name=name))


def _truth_option(name: str, value: bool | str) -> bool:
    """Convert a truth value as Robot Framework converts an argument to ``bool``; errors name ``name``.

    Robot Framework leaves a text that is no truth value as it is, and a number, such as ``${0}``, which counts as
    Python counts it. It gives ``None`` for the text ``none``, which turns the option off, as on the server.
    """
    converted = TypeInfo.from_type_hint(bool).convert(value, name=name)
    if converted is not None and not isinstance(converted, (bool, int, float)):
        raise ValueError(f"Invalid value for {name}: {value!r} is no truth value.")
    return bool(converted)


def _option(name: str, value: _V | str | None, default: _V, convert: Callable[[str, _V | str], _T]) -> _T:
    """The option ``name`` of an import: its value in the import, the text of its environment variable, or
    ``default``; ``convert`` gets the name to show in an error with the value."""
    if value is not None:
        return convert(name, value)
    variable = "ROBOT_JSONRPC_" + name.removeprefix("rpc_").upper()
    text = os.environ.get(variable)
    return convert(name, default) if text is None else convert(variable, text)


@dataclass
class _Outage:
    """From a lost connection or a failed connection attempt to the next successful connection."""

    # time.monotonic() when the client began to connect again.
    since: float
    failed_attempts: int = 0
    # Set when the connect retry window passed without a connection; from then on, each call tries once.
    window_spent: bool = False


@dataclass
class _SessionSlot:
    """What the client holds for one suite or test, or for the run: its session, or why it has none."""

    # The result of the suite or test to which the session belongs; None for the run with rpc_scope=GLOBAL, and
    # outside a run.
    owner: _ScopeResult | None
    session: _Session | None = None
    # Set once a keyword call has asked for the session; until then, the slot passes on to the next scope that runs.
    used: bool = False
    # Why the connection of the last session was lost, until a new session replaces it.
    loss: str | None = None
    # The error for every call after the library definition changed.
    incompatible: str | None = None


class JsonRpcRemote:
    ROBOT_LIBRARY_VERSION = __version__
    ROBOT_LIBRARY_SCOPE = "GLOBAL"
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(
        self,
        # The list first: Robot Framework tries the types in order, and with str first, it would turn a list
        # that holds a number, such as ${8271}, into the repr of the whole list.
        uri: list[str] | str = "tcp://127.0.0.1:8271",
        library_name: str | None = None,
        *library_args: Any,
        # The options are None where the import does not give them: they come from the environment or their defaults.
        rpc_timeout: float | str | None = None,
        rpc_scope: SessionScope | str | None = None,
        rpc_connect_retry_timeout: float | str | None = None,
        rpc_connect_retry_interval: float | str | None = None,
        rpc_pickles: bool | None = None,
        rpc_client_scopes: bool | None = None,
        **library_kw_args: Any,
    ) -> None:
        # First: __del__ runs even if the options below are rejected.
        # The slots of the suites and the test that run and have one, outermost first.
        self._slots: list[_SessionSlot] = []
        self._log_sink = _LogSink()
        self._outage: _Outage | None = None

        # A list is the command of a pipe: or stdio: URI; from here on, the client works with its string form.
        self._uri = uri if isinstance(uri, str) else _uri_from_list(uri)
        self._timeout = _option("rpc_timeout", rpc_timeout, 10.0, _time_option)
        self._scope = _option("rpc_scope", rpc_scope, SessionScope.SUITE, _scope_option)
        self._retry_timeout = _option("rpc_connect_retry_timeout", rpc_connect_retry_timeout, 0.0, _time_option)
        self._retry_interval = _option("rpc_connect_retry_interval", rpc_connect_retry_interval, 1.0, _time_option)
        if self._retry_timeout > 0 and self._retry_interval <= 0:
            raise ValueError("Invalid value for rpc_connect_retry_interval: must be greater than 0 with connect retry.")
        self._pickles = _option("rpc_pickles", rpc_pickles, True, _truth_option)
        self._client_scopes = _option("rpc_client_scopes", rpc_client_scopes, True, _truth_option)
        # The user keywords that run, with the data of their calls, as far as the listener saw them start since the
        # import; outermost first.
        self._user_keywords: list[tuple[result.Keyword, running.Keyword]] = []

        self._library_name = library_name
        self._library_args = library_args
        self._library_kw_args = library_kw_args or None

        self.ROBOT_LIBRARY_LISTENER = self
        # The type hints of the type texts of the definition, by text, resolved once.
        self._declared_types: dict[str, Any] = {}

        # Robot Framework registers the keywords from this definition and never asks again.
        self._registered_definition: LibraryDefinition | None = None
        self._registered_definition = self._start_session().library_definition

    def __del__(self) -> None:
        self._stop_session()

    def _start_session(self) -> _Session:
        try:
            return self._ensure_session()
        except JsonRpcResponseError as error:
            raise _response_failure(error) from None
        finally:
            # Back on the test thread: log messages that arrived meanwhile, e.g. from the import, reach Robot.
            self._log_sink.drain()

    def _owner_of(self, scopes: list[_ScopeResult]) -> _ScopeResult | None:
        """The suite or test to which a session belongs, by ``rpc_scope``, while the suites and the test ``scopes``
        run, outermost first."""
        if self._scope is SessionScope.GLOBAL:
            return None
        if self._scope is SessionScope.SUITE:
            scopes = [scope for scope in scopes if isinstance(scope, result.TestSuite)]
        return scopes[-1] if scopes else None

    def _slot_of(self, scopes: list[_ScopeResult]) -> _SessionSlot | None:
        """The slot of the innermost of ``scopes``, if it has one. A slot that no keyword call has used passes on to
        it, so that the session of the import serves the first suite or test."""
        if not self._slots:
            return None
        owner = self._owner_of(scopes)
        slot = self._slots[-1]
        if slot.owner is not owner:
            if slot.used:
                return None
            slot.owner = owner
        return slot

    def _current_slot(self) -> _SessionSlot:
        """The slot of the suite or test that runs now, a new one if it has none."""
        context = running.context.EXECUTION_CONTEXTS.current
        scopes = _suites_and_test(context.test or context.suite) if context is not None else []
        # One may be left from a call after the end of its suite or test, such as by a listener.
        self._end_slots(scopes)
        slot = self._slot_of(scopes)
        if slot is None:
            slot = _SessionSlot(self._owner_of(scopes))
            self._slots.append(slot)
        return slot

    def _ensure_session(self) -> _Session:
        slot = self._current_slot()
        if slot.incompatible is not None:
            raise ConnectionError(slot.incompatible)

        if slot.session is not None and slot.session.lost:
            if self._retry_timeout <= 0:
                # Kept until it ends with its rpc_scope, so every call until then fails the same way.
                raise slot.session.lost_error()
            # Replaced right away; the cause is kept for the warning after the reconnect.
            lost, slot.session = slot.session, None
            if self._outage is None:
                self._outage = _Outage(time.monotonic())
            slot.loss = lost.loss_cause()
            lost.stop()

        if slot.session is None:
            started = time.monotonic()
            session = self._connect_with_retry()
            # Without an outage after a loss, another suite or test has connected since then.
            outage, self._outage = self._outage or _Outage(started), None
            duration = f"{time.monotonic() - outage.since:.1f}s ({_attempts(outage.failed_attempts + 1)})"
            if slot.loss is not None:
                self._check_definition(slot, session)
                state = _state_after_reimport(
                    self._registered_definition, session.started_server, session.server_capabilities
                )
                logger.warn(f"Connection to '{self._uri}' was lost: {slot.loss}. Reconnected after {duration}; {state}")
                slot.loss = None
            elif outage.failed_attempts > 0 and self._retry_timeout > 0:
                logger.info(f"Connected to '{self._uri}' after {duration}.")
            slot.session = session

        return slot.session

    def _check_definition(self, slot: _SessionSlot, session: _Session) -> None:
        """Stop ``session`` and raise if its library definition is not the one Robot Framework registered."""
        changes = _definition_changes(self._registered_definition, session.library_definition)
        if changes:
            session.stop()
            slot.incompatible = (
                f"Reconnected to '{self._uri}', but the library definition changed since the library was "
                f"imported ({changes}); the library cannot be used until its session ends according to rpc_scope."
            )
            raise ConnectionError(slot.incompatible)

    def _connect_with_retry(self) -> _Session:
        """Connect; with connect retry, try again every interval until the window has passed.

        Only a connection failure is tried again; any other failure is raised at once, as without connect retry, and
        is no failed attempt of an outage. Once a window has passed without a connection, every call makes one
        attempt until a connection succeeds again.
        """
        started = time.monotonic()
        retry = self._retry_timeout > 0 and not (self._outage is not None and self._outage.window_spent)
        deadline = started + self._retry_timeout
        attempts = 0
        while True:
            attempts += 1
            try:
                return self._connect()
            except Exception as error:
                if not _is_connection_failure(error):
                    raise
                if self._outage is None:
                    self._outage = _Outage(started)
                self._outage.failed_attempts += 1
                if not retry:
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._outage.window_spent = True
                    raise ConnectionError(
                        f"Could not connect to '{self._uri}' within {secs_to_timestr(self._retry_timeout)} "
                        f"({_attempts(attempts)}): {_describe_error(error)}"
                    ) from error
            time.sleep(min(self._retry_interval, remaining))

    def _connect(self) -> _Session:
        """Start a new session; return it only once it has started, otherwise raise why it did not."""
        session = _Session(
            self._uri,
            self._library_name,
            self._library_args,
            self._library_kw_args,
            self._timeout,
            self._log_sink,
            _robot_log_level(),
            pickles=self._pickles,
            client_scopes=self._client_scopes,
        )
        session.start()

        if not session.initialized.wait(self._timeout):
            # Read the cause before stopping: stopping fails the pending handshake on its own.
            cause = session.start_error
            # Leave no worker thread or half-open connection behind. Stopping is best effort:
            # the timeout is the error that matters here.
            with contextlib.suppress(Exception):
                session.stop()
            raise TimeoutError("Timeout waiting for JsonRpcRemote session to initialize") from cause

        if session.start_error is not None:
            raise session.start_error

        return session

    @property
    def _session(self) -> _Session:
        return self._start_session()

    def _end_slots(self, scopes: list[_ScopeResult]) -> None:
        """End the slots that belong to none of the suites and the test ``scopes``, which still run; innermost first."""
        if self._scope is SessionScope.GLOBAL:
            return
        # Outside a run, a slot has no owner.
        owners: list[_ScopeResult | None] = [*scopes] or [None]
        while self._slots and not any(self._slots[-1].owner is owner for owner in owners):
            self._stop_slot()

    def _stop_slot(self) -> None:
        """End the innermost slot with its session. The next session is no reconnect, and its library definition is not
        checked: the loss goes with the slot."""
        slot = self._slots.pop()
        try:
            if slot.session is not None:
                slot.session.stop()
        finally:
            # Log messages from the end of the session, e.g. while the server finalized the library.
            self._log_sink.drain()

    def _stop_session(self) -> None:
        """End every slot with its session, innermost first."""
        while self._slots:
            self._stop_slot()

    def _running_scopes(self, around: Any) -> list[_ScopeResult]:
        """The client's scopes that run: the suites and the test around the result ``around``, and the user keywords
        that the listener saw start since the import; outermost first."""
        return [*_suites_and_test(around), *(keyword for keyword, _ in self._user_keywords)]

    def _start_of(self, scope: _ScopeResult) -> StartScopeParams:
        if isinstance(scope, result.Keyword):
            data = next(data for keyword, data in self._user_keywords if keyword is scope)
            return _start_of_keyword(data, scope)
        return _start_of_suite_or_test(scope)

    def _scope_reports(self, session: _Session, running_scopes: list[_ScopeResult]) -> list[_ScopeReport]:
        """The reports that bring what ``session`` knows of the client's scopes to ``running_scopes``.

        The ends of the scopes that it knows and that no longer run come first, innermost first, then the starts of
        the scopes that run and that it does not know, outermost first. This also covers the scopes whose events the
        listener does not get: suites that do not import the library, and those that ran before a session started.
        """
        known = session.known_scopes
        same = 0
        for known_scope, running_scope in zip(known, running_scopes):
            if known_scope is not running_scope:
                break
            same += 1
        reports: list[_ScopeReport] = [_end_of(scope) for scope in reversed(known[same:])]
        reports += [self._start_of(scope) for scope in running_scopes[same:]]
        known[same:] = running_scopes[same:]
        return reports

    def _report_scopes(self, around: Any, ended: Any = None) -> None:
        """Report what changed in the client's scopes to the session of the suite or test that runs, if it has one that
        follows them, and wait for the answers; ``around`` is the result of the innermost suite or test that runs, or
        ``None``. After the end of the suite or test ``ended``, its session gets the report.

        Called by the listener on the test thread; starts no session. The messages that the server sends meanwhile,
        such as the failure of a listener on the server, are written after the answers, on the test thread.
        """
        slot = self._slot_of(_suites_and_test(around if ended is None else ended))
        session = slot.session if slot is not None else None
        if session is None or not session.follows_scopes or session.lost:
            return
        reports = self._scope_reports(session, self._running_scopes(around))
        if not reports:
            return
        try:
            session.submit(session.report_scopes(reports)).result()
        except JsonRpcResponseError as error:
            raise _response_failure(error) from None
        except ConnectionError:
            if not session.lost:
                raise
            # The next keyword call reports the loss; the session that replaces it learns the scopes that run.
        finally:
            self._log_sink.drain()

    def _start_suite(self, data: running.TestSuite, scope: result.TestSuite) -> None:
        self._report_scopes(scope)

    def _start_test(self, data: running.TestCase, scope: result.TestCase) -> None:
        self._report_scopes(scope)

    def _start_user_keyword(self, data: running.Keyword, implementation: Any, scope: result.Keyword) -> None:
        if not self._client_scopes:
            return
        self._user_keywords.append((scope, data))
        self._report_scopes(scope.parent)

    def _end_user_keyword(self, data: running.Keyword, implementation: Any, scope: result.Keyword) -> None:
        # A keyword that started before the import is not among them.
        for index in range(len(self._user_keywords) - 1, -1, -1):
            if self._user_keywords[index][0] is scope:
                del self._user_keywords[index:]
                break
        else:
            return
        self._report_scopes(scope.parent)

    def _end_test(self, data: running.TestCase, scope: result.TestCase) -> None:
        self._end_scope(scope)

    def _end_suite(self, data: running.TestSuite, scope: result.TestSuite) -> None:
        self._end_scope(scope)

    def _end_scope(self, scope: "result.TestSuite | result.TestCase") -> None:
        # The end is reported first, so that the session hears the real end and not the end of the session.
        self._report_scopes(scope.parent, ended=scope)
        self._end_slots(_suites_and_test(scope.parent))

    def _close(self) -> None:
        # The end of the run for this library: the suites around it whose ends the listener does not get end, too.
        self._report_scopes(None)

    @property
    def _library_definition(self) -> LibraryDefinition:
        if self._session.library_definition is None:
            raise RuntimeError("Library definition is not available")

        return self._session.library_definition

    def _get_keyword_definition(self, name: str) -> KeywordDefinition:
        keyword = next((kw for kw in self._library_definition.keywords if kw.name == name), None)
        if keyword is None:
            if name == "__init__":
                # Special case for __init__ documentation
                return KeywordDefinition(name="__init__", args=[])
            raise ValueError(f"Keyword '{name}' not available in the library definition of the remote server")

        return keyword

    def get_keyword_names(self) -> Sequence[str]:
        return [keyword.name for keyword in self._library_definition.keywords]

    def get_keyword_documentation(self, name: str) -> str | None:
        if name == "__intro__":
            return self._library_definition.doc

        return self._get_keyword_definition(name).doc

    def get_keyword_arguments(self, name: str) -> Arguments | None:
        keyword = self._get_keyword_definition(name)

        def arg_tuple(arg: ArgumentDefinition) -> str | tuple[str, object]:
            if arg.kind == ArgumentKind.POSITIONAL_ONLY_MARKER:
                return "/"
            if arg.kind == ArgumentKind.NAMED_ONLY_MARKER:
                return "*"

            name = arg.name
            if arg.kind == ArgumentKind.VAR_POSITIONAL:
                name = "*" + name
            elif arg.kind == ArgumentKind.VAR_NAMED:
                name = "**" + name

            if arg.has_default:
                # As it arrives: decoding a pickle would run code from the server, and needs its classes.
                return (name, arg.default)

            return name

        return [arg_tuple(arg) for arg in keyword.args] if keyword.args is not None else None

    def _declared_type(self, text: str | None) -> Any:
        """The type hint of a type text of the definition, resolved once; ``NOT_DECLARED`` if it does not resolve."""
        if not text:
            return NOT_DECLARED
        if text not in self._declared_types:
            self._declared_types[text] = _type_hint(text)
        return self._declared_types[text]

    def get_keyword_types(self, name: str) -> TypeHints | None:
        type_hints: dict[str, Any] = {}
        # Outside a run, as under Libdoc, the types are those of the server.
        running = _robot_log_level() is not None
        for arg in self._get_keyword_definition(name).args:
            if arg.type:
                # The class itself, so that Robot Framework converts on the client and Libdoc describes it; the
                # text as it is where a class is not installed on the client.
                declared = self._declared_type(arg.type)
                missing = declared is NOT_DECLARED or _has_unresolved(declared)
                if running and declared is not NOT_DECLARED and _accepts_text(declared):
                    type_hints[arg.name] = _with_remote_objects(declared)
                else:
                    type_hints[arg.name] = arg.type if missing else declared

        return type_hints if type_hints else None

    def get_keyword_tags(self, name: str) -> Tags | None:
        return self._get_keyword_definition(name).tags

    def get_keyword_source(self, name: str) -> str | None:
        keyword = self._get_keyword_definition(name)
        # Without a path, Robot Framework would pair the line with the source file of this library.
        return f"{keyword.source}:{keyword.lineno}" if keyword.source and keyword.lineno else keyword.source

    def _scope_reports_before_call(self, session: _Session) -> list[_ScopeReport]:
        """What a session that follows the scopes must learn before a keyword call, such as a new session after a
        reconnect or after the end of an rpc_scope."""
        context = running.context.EXECUTION_CONTEXTS.current
        if not session.follows_scopes or context is None:
            return []
        return self._scope_reports(session, self._running_scopes(context.test or context.suite))

    async def run_keyword(self, name: str, args: Sequence[Any], named: Mapping[str, Any]) -> Any:
        # First, so that a session that is lost already stays with the suite or test of this call.
        self._current_slot().used = True
        # Read once: the call stays with this session, and the `finally` cannot start a new one.
        session = self._session
        # A keyword that the definition of this session lacks is sent without declared types: the server says
        # whether it has it.
        keyword = next(
            (kw for kw in self._library_definition.keywords if kw.name == name), KeywordDefinition(name=name, args=[])
        )
        # Before anything is sent: an argument that may not travel fails the call here.
        encoded_args, encoded_named = _encode_arguments(session, keyword, args, named, self._declared_type)
        scope_reports = self._scope_reports_before_call(session)
        self._log_sink.attach(asyncio.get_event_loop())
        try:
            result = await asyncio.wrap_future(
                session.submit(
                    session.run_keyword(name, encoded_args, encoded_named, _robot_log_level(), scope_reports)
                )
            )

            if result.error is not None:
                raise _keyword_failure(result.error)

            return _decode_return_value(session, keyword, result.result, self._declared_type)
        except JsonRpcResponseError as error:
            raise _response_failure(error) from None
        except (ConnectionError, asyncio.CancelledError) as error:
            # On a healthy session, raise it unchanged: a CancelledError then means that Robot
            # cancelled the keyword, for example on a timeout.
            if not session.lost:
                raise
            # Not sent again: the server may have run it.
            raise session.lost_error(name) from error
        finally:
            self._log_sink.detach()
