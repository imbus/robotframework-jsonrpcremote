import asyncio
import builtins
import contextlib
import datetime
import io
import math
import operator
import pickle
import sys
import threading
import traceback
import typing
from concurrent.futures import Future, InvalidStateError
from pathlib import Path
from queue import Empty, Queue
from typing import Any, Callable, ClassVar, Final, Mapping, Protocol, Sequence, TypeVar, cast

from robot import result, running
from robot.api import TestSuite, get_model
from robot.api.interfaces import ListenerV3
from robot.conf import RobotSettings
from robot.errors import ExecutionFailed
from robot.output import LOGGER
from robot.running.arguments import ArgInfo, TypeInfo, typeconverters
from robot.running.librarykeywordrunner import LibraryKeywordRunner
from robot.running.namespace import IMPORTER
from robot.running.resourcemodel import Import
from robot.utils import NOT_SET, DotDict, ErrorDetails, escape, text

from jsonrpcpeer import JsonRpcErrorCode, JsonRpcResponseError
from robot_jsonrpcremote_protocol import (
    NOT_DECLARED,
    OBJECT_ERRORS,
    PICKLED_KEY,
    REF_KEY,
    TYPE_KEY,
    AnyType,
    ArgumentDefinition,
    ArgumentKind,
    EndScopeParams,
    KeywordDefinition,
    LibraryDefinition,
    PickleNotAgreedError,
    RobotJsonRpcErrorCode,
    RunKeywordError,
    RunKeywordErrorMode,
    SimpleType,
    StartScopeParams,
    UnknownReferenceError,
    ValueDoesNotFitError,
    ValueFormat,
    resolve_type_name,
    type_name,
)

from ._references import SessionReferences
from ._scopes import ClientScopes

_T = TypeVar("_T")

# The value format of a client that reads pickles, for a caller that agreed on none.
DEFAULT_VALUE_FORMAT = ValueFormat(pickle.HIGHEST_PROTOCOL, dict_types=(DotDict,))


def _shutting_down() -> JsonRpcResponseError:
    """The error for a command that the stopping server no longer runs."""
    return JsonRpcResponseError(RobotJsonRpcErrorCode.SHUTTING_DOWN, "server is shutting down")


class KeywordFailedError(Exception):
    """A keyword failed; ``error`` is what the server reports for it."""

    def __init__(self, error: RunKeywordError) -> None:
        super().__init__(error.message)
        self.error = error


REPL_SUITE = """\
*** Settings ***
Library  robot_jsonrpcremote_server.InternalRunner
*** Test Cases ***
json_rpc_remote_server_internal_run
    robot_jsonrpcremote_server.InternalRunner.json rpc remote server internal run
"""


class _HookListener(ListenerV3):
    instance: ClassVar["_HookListener"]

    def __init__(
        self,
        hook_callable: Callable[[], None],
        log_message_callable: Callable[[result.Message], None],
        message_callable: Callable[[result.Message], None],
    ) -> None:
        self._hook_callable = hook_callable
        self._log_message_callable = log_message_callable
        self._message_callable = message_callable
        _HookListener.instance = self

    def start_keyword(self, data: running.Keyword, result: result.Keyword) -> None:
        if data.name == "robot_jsonrpcremote_server.InternalRunner.json rpc remote server internal run":
            self._hook_callable()

    def log_message(self, message: result.Message) -> None:
        self._log_message_callable(message)

    def message(self, message: result.Message) -> None:
        # Messages of Robot Framework itself, such as the failure of a listener; also a warning or an error that
        # `log_message` has had.
        self._message_callable(message)


# `escape` also marks these words, but keywords such as Run Keywords look for them in their arguments.
_CONTROL_WORDS = frozenset(("AND", "ELSE", "ELSE IF", "AS", "WITH NAME"))


def _as_robot_data(value: Any) -> Any:
    """``value`` as data for Robot: it comes out unchanged when Robot resolves it.

    The client has already resolved what it sends, so Robot must not resolve it a second time.
    """
    if isinstance(value, str) and value in _CONTROL_WORDS:
        return value
    return escape(value)


# Robot Framework's names stay for the types of these modules, such as `int`, `Any` or `Sequence`.
_ROBOT_NAMED_MODULES = ("builtins", "typing", "collections.abc")


def _robot_resolves(name: str, cls: type) -> bool:
    """Whether Robot Framework resolves ``name`` back to ``cls``, as the client does with the text."""
    try:
        return TypeInfo.from_string(name).type is cls
    except Exception:
        return False


def _type_text(info: TypeInfo | None) -> str:
    """The text of a type in the library definition: as Robot Framework writes it, with classes named by module."""
    if info is None or not info.name:
        return ""
    if info.is_union:
        return " | ".join(_type_text(member) for member in info.nested or ())
    cls = info.type
    name: str
    if not isinstance(cls, type):
        name = info.name
    elif cls.__module__ not in _ROBOT_NAMED_MODULES:
        name = type_name(cls)
    elif _robot_resolves(info.name, cls):
        name = info.name
    else:
        # Robot Framework writes a name that it does not resolve itself, such as `Iterable`, or `object` before 7.5.
        name = f"{cls.__module__}.{cls.__qualname__}"
    if info.nested:
        return f"{name}[{', '.join(_type_text(item) for item in info.nested)}]"
    return name


def _default_of(arg: ArgInfo) -> SimpleType:
    """The default of ``arg`` for the library definition: a JSON scalar as it is, any other value as Libdoc shows it.

    The exact type decides: the members of an ``IntEnum`` are numbers, but Libdoc shows their names.
    """
    value = arg.default
    if type(value) in (type(None), str, bool, int) or (type(value) is float and math.isfinite(value)):
        return cast(SimpleType, value)
    return cast(SimpleType, arg.default_repr)


def _copy_without_instance(library: Any, name: str) -> Any:
    """``library`` under ``name``, as ``TestLibrary.copy`` makes it, but without creating an instance for the copy.

    ``copy`` reads the ``instance`` property, which creates an instance where there is none. This copy takes the
    instance as it is, possibly none.
    """
    copy = type(library)(library.code, library.init.copy(), name, library.real_name, library.source, library._logger)
    copy.instance = library._instance
    copy.keywords = [keyword.copy(owner=copy) for keyword in library.keywords]
    return copy


def _robot_import(namespace: Any, name: str, robot_args: list[Any], library_token: str | None) -> Any:
    """Import a library as a suite does in its settings, under ``library_token`` if given.

    The steps of ``Namespace._import_library``, with Robot Framework's cache of imports, without the instances that an
    alias and a test scope add: the copy for the token creates none, and the server starts no test scope for the
    library, since its internal test lasts as long as the session.
    """
    import_ = Import(Import.LIBRARY, name, robot_args)
    library = IMPORTER.import_library(namespace._resolve_name(import_), import_.args, None, namespace.variables)
    if library_token:
        library = _copy_without_instance(library, library_token)
    libraries = namespace._kw_store.libraries
    if library.name in libraries:
        return libraries[library.name]
    LOGGER.library_import(library, import_)
    libraries[library.name] = library
    library.scope_manager.start_suite()
    return library


def _robot_import_library(
    library_token: str | None, name: str, args: Sequence[Any], kw_args: Mapping[str, Any]
) -> LibraryDefinition:
    context: "running.context._ExecutionContext" = running.context.EXECUTION_CONTEXTS.current
    if context is None:
        raise RuntimeError("No execution context available for importing library.")

    # Positional values keep their JSON types. Named values become Robot's "name=value" entries, which
    # Robot converts using the library's __init__ signature, just like in a Library setting.
    robot_args = [_as_robot_data(arg) for arg in args]
    robot_args += [f"{_as_robot_data(key)}={_as_robot_data(str(value))}" for key, value in kw_args.items()]

    # The definition reads the sources of the keywords, which creates the instance of the session where there is
    # none: its constructor runs during the import, so that its warnings reach the client with the import.
    lib: "running.TestLibrary" = _robot_import(context.namespace, _as_robot_data(name), robot_args, library_token)

    def to_arg_def(arg_spec: "running.ArgumentSpec") -> list[ArgumentDefinition]:
        result: list[ArgumentDefinition] = []
        for arg in arg_spec:
            result.append(
                ArgumentDefinition(
                    name=arg.name,
                    type=_type_text(arg.type),
                    has_default=arg.default is not NOT_SET,
                    default=_default_of(arg) if arg.default is not NOT_SET else None,
                    kind=ArgumentKind.from_value(arg.kind),
                )
            )
        return result

    def to_kw_def(kw: "running.LibraryKeyword") -> KeywordDefinition:
        return KeywordDefinition(
            name=kw.name,
            args=to_arg_def(kw.args),
            doc=kw.doc,
            tags=list(kw.tags),
            source=str(kw.source),
            lineno=kw.lineno,
            # None for a type that the server cannot resolve itself: it encodes such a return value as undeclared.
            return_type=_type_text(kw.args.return_type) if _hint_of(kw.args.return_type) is not NOT_DECLARED else None,
        )

    return LibraryDefinition(
        # The name without the alias: the alias is the token of this import.
        name=lib.real_name,
        keywords=[to_kw_def(kw) for kw in lib.keywords],
        doc=lib.doc,
        doc_format=lib.doc_format,
        scope=lib.scope.name,
        version=lib.version,
        source=str(lib.source),
        lineno=lib.lineno,
    )


def _failure_mode(failure: ExecutionFailed) -> RunKeywordErrorMode | None:
    # In the order in which Robot evaluates the flags.
    if failure.skip:
        return RunKeywordErrorMode.SKIP
    if failure.exit:
        return RunKeywordErrorMode.FATAL
    if failure.continue_on_failure:
        return RunKeywordErrorMode.CONTINUABLE
    return None


def _run_keyword_error(failure: ExecutionFailed) -> RunKeywordError:
    """The error to report for ``failure``: Robot has formatted its message as for a local keyword."""
    # The exception of the keyword, which Robot was handling when it raised the failure. There is none
    # if a library ran the failing keyword itself and Robot aggregated its failures.
    original = failure.__context__
    return RunKeywordError(
        message=failure.message,
        type=type(original).__name__ if original is not None else None,
        traceback=(ErrorDetails(original).traceback or None) if original is not None else None,
        mode=_failure_mode(failure),
    )


# Robot Framework 7.5 gives this converter for a type that it cannot convert, where 7.2 gives none.
_UNKNOWN_CONVERTER: tuple[type, ...] = tuple(
    converter for converter in (getattr(typeconverters, "UnknownConverter", None),) if converter is not None
)


def _hint_part(info: TypeInfo) -> Any:
    """The type hint of a part of a parsed type; raises ``LookupError`` if it is not resolved."""
    if info.is_union:
        return typing.Union[tuple(_hint_part(member) for member in info.nested or ())]
    base = info.type
    if base is None:
        raise LookupError(info.name)
    if info.nested:
        return base[tuple(_hint_part(item) for item in info.nested)]
    return base


def _hint_of(info: TypeInfo | None) -> Any:
    """The type hint of a declared type, or ``NOT_DECLARED`` if there is none or a part of it is not resolved."""
    if info is None or not info.name:
        return NOT_DECLARED
    try:
        return _hint_part(info)
    except (LookupError, TypeError):
        return NOT_DECLARED


def _robot_converts(type_name_: str) -> bool:
    """Whether Robot Framework converts a value to the named type itself, as it would for a local library."""
    try:
        cls = resolve_type_name(type_name_)
    except LookupError:
        return False
    converter = typeconverters.TypeConverter.converter_for(TypeInfo.from_type_hint(cls))
    return converter is not None and not isinstance(converter, _UNKNOWN_CONVERTER)


def _decode_arguments(
    kw: "running.LibraryKeyword",
    args: list[AnyType],
    kwargs: dict[str, AnyType],
    value_format: ValueFormat,
    server_reads_pickles: bool,
) -> tuple[list[Any], dict[str, Any]]:
    """The arguments of a call from the value format of its client; one that is refused fails the call."""
    spec = kw.args
    positional = list(spec.positional)
    # None where the keyword turns its type conversion off, with @keyword(types=None).
    types = spec.types or {}

    def decode(data: AnyType, label: str, argument: str | None) -> Any:
        hint = _hint_of(types.get(argument) if argument is not None else None)
        return _decode_argument(data, label, hint, value_format, server_reads_pickles, robot_converts=True)

    named = set(positional) | set(spec.named_only)
    decoded_args = []
    for index, data in enumerate(args):
        argument = positional[index] if index < len(positional) else spec.var_positional
        decoded_args.append(decode(data, argument or str(index + 1), argument))
    decoded_kwargs = {key: decode(data, key, key if key in named else spec.var_named) for key, data in kwargs.items()}
    return decoded_args, decoded_kwargs


def _decode_argument(
    data: AnyType, label: str, hint: Any, value_format: ValueFormat, server_reads_pickles: bool, robot_converts: bool
) -> Any:
    """An argument from the value format of its client; ``robot_converts`` if Robot Framework converts it later."""
    try:
        # Unchecked: Robot Framework converts what decoding leaves, as for a local library.
        return value_format.decode(data, hint, check=False)
    except PickleNotAgreedError:
        reason = "no pickles are agreed" if server_reads_pickles else "the server reads no pickles"
        raise JsonRpcResponseError(
            JsonRpcErrorCode.INVALID_PARAMS, f"Argument '{label}' is a pickle, but {reason}."
        ) from None
    except UnknownReferenceError:
        # Not for Robot Framework to convert: the library would get the reference instead of an object.
        raise JsonRpcResponseError(
            JsonRpcErrorCode.INVALID_PARAMS, f"Argument '{label}' refers to no object that this session holds."
        ) from None
    except ValueDoesNotFitError as error:
        if robot_converts and _robot_converts(error.type_name) and not (type(data) is dict and _has_marker(data)):
            # Robot Framework converts the value itself, or fails as it would for a local library.
            return data
        raise JsonRpcResponseError(JsonRpcErrorCode.INVALID_PARAMS, error.describe("Argument", label)) from None


def _has_marker(data: dict[str, Any]) -> bool:
    return PICKLED_KEY in data or TYPE_KEY in data or REF_KEY in data


def _encode_return_value(value: Any, declared: TypeInfo | None, value_format: ValueFormat) -> AnyType:
    # A value that cannot travel as one stays on the server, as a reference: no return value fails for lack of pickles.
    return value_format.encode(value, _hint_of(declared))


def _robot_run_keyword(
    library_token: str,
    name: str,
    args: list[AnyType],
    kwargs: dict[str, AnyType],
    value_format: ValueFormat = DEFAULT_VALUE_FORMAT,
    server_reads_pickles: bool = True,
) -> AnyType | None:
    context: "running.context._ExecutionContext" = running.context.EXECUTION_CONTEXTS.current
    if context is None:
        raise RuntimeError("No execution context available for running keyword.")

    lib: "running.TestLibrary" = context.namespace._kw_store.get_library(library_token)

    # A keyword with embedded arguments is called by the name from its definition, with the values as
    # arguments. `find_keywords` also returns other keywords whose patterns fit that name, and it accepts
    # a name with values in it, so for these keywords only the exact name counts.
    kws: "list[running.LibraryKeyword]" = [kw for kw in lib.find_keywords(name) if not kw.embedded or kw.name == name]
    if not kws:
        raise JsonRpcResponseError(
            RobotJsonRpcErrorCode.KEYWORD_NOT_FOUND, f"Keyword '{name}' not found in library '{lib.real_name}'."
        )

    kw: "running.LibraryKeyword" = kws[0]

    decoded_args, decoded_kwargs = _decode_arguments(kw, args, kwargs, value_format, server_reads_pickles)
    runner = LibraryKeywordRunner(kw) if kw.embedded else kw.create_runner(name)
    keyword_data = running.Keyword(
        name=kw.name,
        args=[_as_robot_data(a) for a in decoded_args],
        named_args={_as_robot_data(k): _as_robot_data(v) for k, v in decoded_kwargs.items()},
    )

    keyword_result = result.Keyword(kw.name)
    try:
        r = runner.run(keyword_data, keyword_result, context)
    except ExecutionFailed as failure:
        raise KeywordFailedError(_run_keyword_error(failure)) from None
    finally:
        # The result keeps the arguments, and it is a reference cycle with its body. Without them, an object that a
        # session kept goes as soon as the session drops it, in this thread, and not in a later collection in
        # whatever thread runs it.
        keyword_result.args = ()

    return _encode_return_value(r, kw.args.return_type, value_format)


# What `robot/operation` does with the object, its first operand, and the other operands; by the names of OPERATIONS.
OPERATIONS_OF_OBJECTS: Final[dict[str, Callable[..., object]]] = {
    "eq": operator.eq,
    "ne": operator.ne,
    "lt": operator.lt,
    "le": operator.le,
    "gt": operator.gt,
    "ge": operator.ge,
    "bool": bool,
    "len": len,
    "contains": operator.contains,
    "getitem": operator.getitem,
    "iter": iter,
    "next": next,
    "call": operator.call,
}

# What an object request does with the object, the decoded positional arguments and the decoded named arguments.
ObjectAction = Callable[[object, list[Any], dict[str, Any]], object]

# The built-in exceptions that the error of an object request names, also for an exception of a subclass.
_KEPT_ERRORS: Final[tuple[type[Exception], ...]] = tuple(getattr(builtins, name) for name in OBJECT_ERRORS)


def _object_error(error: Exception) -> RunKeywordError:
    """The error of the result of an object request that ``error`` failed.

    An exception of a subclass of one of ``OBJECT_ERRORS`` goes by that built-in type, with its own name in front of
    its text, so that the client raises the type that Python relies on.
    """
    cls = type(error)
    kept = next((base for base in cls.__mro__ if base in _KEPT_ERRORS), None)
    if kept is None or kept is cls:
        name, message = cls.__name__, str(error)
    else:
        name, message = kept.__name__, f"{cls.__name__}: {error}"
    return RunKeywordError(message=message, type=name, traceback=ErrorDetails(error).traceback)


def _robot_object_request(
    references: SessionReferences,
    ref: str,
    action: ObjectAction,
    args: list[AnyType],
    kwargs: dict[str, AnyType],
    value_format: ValueFormat,
    server_reads_pickles: bool,
) -> AnyType:
    """Apply ``action`` to the object that the session keeps for ``ref``, and encode what it gives.

    An exception of the object is the error of the result, as for a failed keyword.
    """
    try:
        target = references.resolve({REF_KEY: ref}, {})
    except UnknownReferenceError:
        raise JsonRpcResponseError(
            JsonRpcErrorCode.INVALID_PARAMS, f"Reference '{ref}' refers to no object that this session holds."
        ) from None
    decoded_args = [
        _decode_argument(data, str(index), NOT_DECLARED, value_format, server_reads_pickles, robot_converts=False)
        for index, data in enumerate(args, start=1)
    ]
    decoded_kwargs = {
        key: _decode_argument(data, key, NOT_DECLARED, value_format, server_reads_pickles, robot_converts=False)
        for key, data in kwargs.items()
    }
    try:
        value = action(target, decoded_args, decoded_kwargs)
    except Exception as error:
        # Also a StopIteration, the end of an iterator, which no future may carry.
        raise KeywordFailedError(_object_error(error)) from None
    return value_format.encode(value)


def _robot_finalize_library(library_token: str) -> None:
    context: "running.context._ExecutionContext" = running.context.EXECUTION_CONTEXTS.current
    if context is None:
        raise RuntimeError("No execution context available for finalizing library.")

    # Libraries are imported under their token into the shared keyword store
    # (keyed by name == alias == token). Dropping the entry releases the instance.
    store = context.namespace._kw_store
    lib = store.libraries.pop(library_token, None)
    if lib is None:
        return

    # Best-effort: let the library's scope manager tear the instance down.
    scope_manager = getattr(lib, "scope_manager", None)
    if scope_manager is not None:
        with contextlib.suppress(Exception):
            scope_manager.end_suite()


def _robot_set_log_level(level: str) -> None:
    context: "running.context._ExecutionContext" = running.context.EXECUTION_CONTEXTS.current
    if context is None:
        raise RuntimeError("No execution context available for setting the log level.")

    context.output.set_log_level(level)


def _clear_frames(error: BaseException) -> None:
    """Clear the local variables of the frames of ``error``, of its cause and of its context, in this thread.

    The error goes to the thread of the event loop, where it joins a reference cycle with the future that carries it.
    Without its locals, it holds no argument of a keyword, so an object that a session dropped goes in this thread,
    and not in a later collection in another one. The tracebacks keep their lines.
    """
    seen: set[int] = set()
    pending: list[BaseException | None] = [error]
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        traceback.clear_frames(current.__traceback__)
        pending += [current.__cause__, current.__context__]


class LogMessageSubscriber(Protocol):
    # The log level at which the commands of this subscriber run.
    log_level: str

    def log_message(self, message: str, level: str, html: bool, timestamp: datetime.datetime) -> None: ...


class RobotRemoteContext:
    def __init__(
        self,
        variables: Sequence[str] = (),
        variablefiles: Sequence[str] = (),
        pythonpath: Sequence[str] = (),
        outputdir: str | None = None,
        output: str | None = None,
        report: str | None = None,
        log: str | None = None,
    ) -> None:
        self.variables = variables
        self.variablefiles = variablefiles
        self.pythonpath = pythonpath
        self.outputdir = outputdir
        self.output = output
        self.report = report
        self.log = log

        self._stopped = threading.Event()
        # Guards submitting a command against the drain at the end of the hook loop, so a
        # command is either run by the loop, failed by the drain, or rejected on submit.
        self._lock = threading.Lock()
        # Set once the hook loop has ended; no command is run after that.
        self._closed = False
        self._runner_thread = threading.current_thread()
        self._command_queue: Queue[tuple[Callable[[], Any], Future[Any], LogMessageSubscriber | None]] = Queue()
        # The subscriber whose command is currently executing on the runner thread.
        # Log messages are routed only to it, so concurrent clients don't see each
        # other's logs. No lock needed: only ever accessed on the runner thread.
        self._active_subscriber: LogMessageSubscriber | None = None
        # Whether the last message of the running command reported a failure. Same thread as above.
        self._failure_logged = False
        # Whether the warnings and errors that Robot Framework gives to `message` go to the subscriber of the running
        # command: while it imports a library or handles a report of the client's scopes. And the message that
        # `log_message` forwarded last, which Robot Framework passes to `message` next if it is a warning or an error.
        # Same thread.
        self._forwarding_messages = False
        self._last_forwarded: result.Message | None = None
        # The settings of the Robot Framework execution, once it runs; the client's scopes make variables from them.
        self._robot_settings: RobotSettings | None = None
        # The client's scopes of the sessions that are open; only used on the runner thread.
        self._open_client_scopes: list[ClientScopes] = []

    def _hook_loop(self) -> None:
        # Robot keeps every message of the framework for loggers that register later. All of them have
        # registered by now, and the run of the server does not end, so the messages of every library
        # import would stay. `rebot` turns the cache off the same way.
        LOGGER.disable_message_cache()
        try:
            while not self._stopped.is_set():
                try:
                    command, future, subscriber = self._command_queue.get(timeout=0.1)
                except Empty:
                    continue
                self._active_subscriber = subscriber
                self._failure_logged = False
                try:
                    # Robot has one log level, and the commands of several clients run one after another.
                    _robot_set_log_level(subscriber.log_level if subscriber is not None else "INFO")
                    result = command()
                    future.set_result(result)
                except Exception as e:
                    _clear_frames(e)
                    future.set_exception(e)
                finally:
                    self._active_subscriber = None
        finally:
            self._close()
            self._close_client_scopes()

    def _close_client_scopes(self) -> None:
        """End the client's scopes of the sessions that are still open, as when the server stops: Robot Framework ends
        the internal test and suite next, in the namespace's own variable scopes."""
        while self._open_client_scopes:
            scopes = self._open_client_scopes.pop()
            try:
                self._forwarding(scopes.close)
            except Exception:
                LOGGER.error(f"Ending the scopes of a client failed: {ErrorDetails().message}")

    def _close(self) -> None:
        """Reject further commands and fail the queued ones: no loop will run them anymore."""
        queued: list[Future[Any]] = []
        with self._lock:
            self._closed = True
            while True:
                try:
                    queued.append(self._command_queue.get_nowait()[1])
                except Empty:
                    break
        # Outside the lock: failing a future runs its callbacks.
        for future in queued:
            with contextlib.suppress(InvalidStateError):
                future.set_exception(_shutting_down())

    def _submit(self, command: Callable[[], _T], subscriber: LogMessageSubscriber | None) -> Future[_T]:
        future: Future[_T] = Future()
        with self._lock:
            if self._closed or self._stopped.is_set():
                raise _shutting_down()
            self._command_queue.put((command, future, subscriber))
        return future

    def _log_message(self, message: result.Message) -> None:
        # Robot logs the traceback of a failure at DEBUG right after its FAIL or SKIP message. The
        # error of the keyword call carries the traceback, and the client logs it from there.
        follows_failure, self._failure_logged = self._failure_logged, message.level in ("FAIL", "SKIP")
        if follows_failure and message.level == "DEBUG":
            return

        subscriber = self._active_subscriber
        if subscriber is not None:
            self._last_forwarded = message
            subscriber.log_message(message.message, message.level, message.html, message.timestamp)

    def _framework_message(self, message: result.Message) -> None:
        """Forward a warning or an error that Robot Framework gives to the hook `message` to the client of the command
        that forwards them: during a library import, the messages of the library and those of Robot Framework about
        it; during a report of the client's scopes, such as the failure of a library's listener."""
        subscriber = self._active_subscriber
        if (
            subscriber is None
            or not self._forwarding_messages
            or message.level not in ("WARN", "ERROR")
            or message is self._last_forwarded
        ):
            return
        subscriber.log_message(message.message, message.level, message.html, message.timestamp)

    def _forwarding(self, action: Callable[[], _T]) -> _T:
        """Run ``action`` in the runner thread, with the warnings and errors of the hook `message` going to the client
        of the command: Robot Framework gives them there instead of to `log_message` during a library import."""
        self._forwarding_messages = True
        try:
            return action()
        finally:
            self._forwarding_messages = False
            self._last_forwarded = None

    def run(self) -> None:
        # Make the configured pythonpath directories importable so libraries can
        # be loaded from them (e.g. via the server's --pythonpath / -P option).
        for path in self.pythonpath:
            if path and path not in sys.path:
                sys.path.insert(0, str(path))

        curdir = Path.cwd()
        options: dict[str, object] = {
            "variable": list(self.variables),
            "variablefile": list(self.variablefiles),
        }

        settings = RobotSettings(
            options=options,
            outputdir=self.outputdir or str(curdir),
            console="NONE",
            output=self.output,
            log=self.log,
            report=self.report,
            quiet=True,
            listener=[
                _HookListener(self._hook_loop, self._log_message, self._framework_message),
            ],
        )
        self._robot_settings = settings

        LOGGER.unregister_console_logger()

        # Robot cuts a long failure message for its report. This server writes no report: it sends the
        # whole message, and the Robot Framework run of the client decides what its report shows.
        text.MAX_ERROR_LINES = None

        with io.StringIO(REPL_SUITE) as suite_io:
            model = get_model(suite_io, curdir=str(curdir).replace("\\", "\\\\"))

        suite = TestSuite.from_model(model)
        suite.configure(**settings.suite_config)
        suite.run(settings)

    def stop(self) -> None:
        # Without the lock: a signal handler calls this on the runner thread, which may
        # hold the lock at that moment.
        self._stopped.set()

    async def import_library(
        self,
        name: str,
        args: Sequence[Any],
        kw_args: Mapping[str, Any],
        library_token: str,
        subscriber: LogMessageSubscriber | None = None,
    ) -> LibraryDefinition:
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("import_library cannot be called from the runner thread.")

        future = self._submit(
            lambda: self._forwarding(lambda: _robot_import_library(library_token, name, args, kw_args)), subscriber
        )

        return await asyncio.wrap_future(future)

    async def run_keyword(
        self,
        library_token: str,
        name: str,
        args: list[AnyType],
        kwargs: dict[str, AnyType],
        subscriber: LogMessageSubscriber | None = None,
        value_format: ValueFormat = DEFAULT_VALUE_FORMAT,
        server_reads_pickles: bool = True,
    ) -> AnyType | None:
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("run_keyword cannot be called from the runner thread.")

        future = self._submit(
            lambda: _robot_run_keyword(library_token, name, args, kwargs, value_format, server_reads_pickles),
            subscriber,
        )

        return await asyncio.wrap_future(future)

    async def object_request(
        self,
        references: SessionReferences,
        ref: str,
        action: ObjectAction,
        args: list[AnyType],
        kwargs: dict[str, AnyType],
        subscriber: LogMessageSubscriber | None = None,
        value_format: ValueFormat = DEFAULT_VALUE_FORMAT,
        server_reads_pickles: bool = True,
    ) -> AnyType:
        """Run an object request in the runner thread, after the commands that were submitted before it."""
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("object_request cannot be called from the runner thread.")

        future = self._submit(
            lambda: _robot_object_request(references, ref, action, args, kwargs, value_format, server_reads_pickles),
            subscriber,
        )

        return await asyncio.wrap_future(future)

    async def release_references(
        self,
        references: SessionReferences,
        released: list[tuple[str, int]],
        subscriber: LogMessageSubscriber | None = None,
    ) -> None:
        """Apply a release of the client in the runner thread, after the commands that were submitted before it."""
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("release_references cannot be called from the runner thread.")

        future = self._submit(lambda: references.release(released), subscriber)

        await asyncio.wrap_future(future)

    async def drop_references(
        self, references: SessionReferences, end: bool = True, subscriber: LogMessageSubscriber | None = None
    ) -> None:
        """Drop every object of a session in the runner thread; with ``end``, its connection has ended."""
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("drop_references cannot be called from the runner thread.")

        future = self._submit(lambda: references.drop_all(end), subscriber)

        await asyncio.wrap_future(future)

    async def open_client_scopes(self, subscriber: LogMessageSubscriber | None = None) -> ClientScopes:
        """Give the session variable scopes of its own, in which it follows the client's scopes."""
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("open_client_scopes cannot be called from the runner thread.")

        def open_scopes() -> ClientScopes:
            context = running.context.EXECUTION_CONTEXTS.current
            if context is None or self._robot_settings is None:
                raise RuntimeError("No execution context available for following the client's scopes.")
            scopes = ClientScopes(self._robot_settings, context)
            self._open_client_scopes.append(scopes)
            return scopes

        return await asyncio.wrap_future(self._submit(open_scopes, subscriber))

    async def start_scope(
        self, scopes: ClientScopes, params: StartScopeParams, subscriber: LogMessageSubscriber | None = None
    ) -> None:
        """Start a scope of the client in the runner thread, after the commands that were submitted before it."""
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("start_scope cannot be called from the runner thread.")

        await asyncio.wrap_future(self._submit(lambda: self._forwarding(lambda: scopes.start(params)), subscriber))

    async def end_scope(
        self, scopes: ClientScopes, params: EndScopeParams, subscriber: LogMessageSubscriber | None = None
    ) -> None:
        """End a scope of the client in the runner thread, after the commands that were submitted before it."""
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("end_scope cannot be called from the runner thread.")

        await asyncio.wrap_future(self._submit(lambda: self._forwarding(lambda: scopes.end(params)), subscriber))

    async def end_client_scopes(
        self, scopes: ClientScopes, close: bool, subscriber: LogMessageSubscriber | None = None
    ) -> None:
        """End the scopes of the client that are still open; with ``close``, put the namespace's variables back."""
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("end_client_scopes cannot be called from the runner thread.")

        def end() -> None:
            if close:
                if scopes in self._open_client_scopes:
                    self._open_client_scopes.remove(scopes)
                self._forwarding(scopes.close)
            else:
                self._forwarding(scopes.end_all)

        await asyncio.wrap_future(self._submit(end, subscriber))

    async def finalize_library(self, library_token: str, subscriber: LogMessageSubscriber | None = None) -> None:
        if threading.current_thread() == self._runner_thread:
            raise RuntimeError("finalize_library cannot be called from the runner thread.")

        future = self._submit(lambda: _robot_finalize_library(library_token), subscriber)

        await asyncio.wrap_future(future)
