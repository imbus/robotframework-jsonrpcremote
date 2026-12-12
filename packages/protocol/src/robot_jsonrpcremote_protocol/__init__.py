from abc import abstractmethod
from dataclasses import dataclass
from enum import Enum, IntEnum
from typing import Any, Final, TypeAlias

from jsonrpcpeer import JsonRpcEndpoint, JsonRpcErrorCode, JsonRpcResponseError, rpc_notification, rpc_request

from .values import NOT_DECLARED as NOT_DECLARED
from .values import PICKLED_KEY as PICKLED_KEY
from .values import REF_HASH_KEY as REF_HASH_KEY
from .values import REF_KEY as REF_KEY
from .values import REF_METHODS_KEY as REF_METHODS_KEY
from .values import REF_OPERATIONS_KEY as REF_OPERATIONS_KEY
from .values import REF_REPR_KEY as REF_REPR_KEY
from .values import REF_TYPE_KEY as REF_TYPE_KEY
from .values import TYPE_KEY as TYPE_KEY
from .values import VALUE_KEY as VALUE_KEY
from .values import HasJsonForm as HasJsonForm
from .values import JsonValue as JsonValue
from .values import PickleNotAgreedError as PickleNotAgreedError
from .values import ReferenceForm as ReferenceForm
from .values import References as References
from .values import UnknownReferenceError as UnknownReferenceError
from .values import UnresolvedType as UnresolvedType
from .values import ValueCannotTravelError as ValueCannotTravelError
from .values import ValueDoesNotFitError as ValueDoesNotFitError
from .values import ValueFormat as ValueFormat
from .values import agreed_pickle_protocol as agreed_pickle_protocol
from .values import reference_to as reference_to
from .values import resolve_type_name as resolve_type_name
from .values import type_name as type_name
from .values import unresolved_type as unresolved_type

SimpleType: TypeAlias = str | int | float | bool | None
AnyType: TypeAlias = SimpleType | list[Any] | dict[str, Any]


class RobotJsonRpcErrorCode(IntEnum):
    NOT_INITIALIZED = -32000
    KEYWORD_NOT_FOUND = -32001
    # A request that the server no longer runs because it is stopping; a client may try again with a new connection.
    SHUTTING_DOWN = -32002


class ArgumentKind(str, Enum):
    POSITIONAL_ONLY = "POSITIONAL_ONLY"
    POSITIONAL_OR_NAMED = "POSITIONAL_OR_NAMED"
    POSITIONAL_ONLY_MARKER = "POSITIONAL_ONLY_MARKER"
    NAMED_ONLY_MARKER = "NAMED_ONLY_MARKER"
    VAR_POSITIONAL = "VAR_POSITIONAL"
    NAMED_ONLY = "NAMED_ONLY"
    VAR_NAMED = "VAR_NAMED"

    @staticmethod
    def from_value(value: str) -> "ArgumentKind":
        for kind in ArgumentKind:
            if kind.value == value:
                return kind

        raise ValueError(f"Unknown ArgumentKind value: {value}")


class RunKeywordErrorMode(str, Enum):
    CONTINUABLE = "CONTINUABLE"
    FATAL = "FATAL"
    SKIP = "SKIP"


class LogLevel(str, Enum):
    TRACE = "TRACE"
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"
    CONSOLE = "CONSOLE"
    HTML = "HTML"


@dataclass
class ClientInfo:
    name: str
    version: str


@dataclass
class ClientCapabilities:
    supports_log: bool | None = None
    supports_trace: bool | None = None
    # The highest pickle protocol that the client reads; without it, the client reads no pickles.
    pickle_protocol: int | None = None


@dataclass
class InitializeParams:
    capabilities: ClientCapabilities | None = None
    client_info: ClientInfo | None = None
    initialization_options: AnyType | None = None
    trace: str | None = None
    log_level: str | None = None


@dataclass
class InitializedParams:
    pass


@dataclass
class SetLogLevelParams:
    log_level: str


@dataclass
class ServerInfo:
    name: str
    version: str


@dataclass
class ArgumentDefinition:
    name: str
    type: str | None = None
    has_default: bool | None = None
    default: AnyType | None = None
    required: bool = True
    kind: ArgumentKind | None = None
    doc: str | None = None


@dataclass
class KeywordDefinition:
    name: str
    args: list[ArgumentDefinition]
    doc: str | None = None
    tags: list[str] | None = None
    source: str | None = None
    lineno: int | None = None
    # The declared return type, written as the types of the arguments are; none if the keyword declares none.
    return_type: str | None = None


@dataclass
class LibraryDefinition:
    name: str
    keywords: list[KeywordDefinition]
    doc: str | None = None
    doc_format: str | None = None
    scope: str | None = None
    version: str | None = None
    source: str | None = None
    lineno: int | None = None


@dataclass
class ServerCapabilities:
    support_exit: bool | None = None
    libraries: list[str] | None = None
    # The highest pickle protocol that the server reads; without it, the server reads no pickles.
    pickle_protocol: int | None = None
    # True if the server runs the sessions of several clients in one Robot Framework execution, so that a GLOBAL
    # library and the state of a library module outlive a session; without it, each session runs apart.
    shared_execution: bool | None = None
    # True if the server handles `robot/start_scope` and `robot/end_scope`; without it, the client sends neither.
    client_scopes: bool | None = None


@dataclass
class InitializeResult:
    capabilities: ServerCapabilities | None = None
    server_info: ServerInfo | None = None


@dataclass
class ImportLibraryParams:
    name: str
    args: list[AnyType] | None = None
    kw_args: dict[str, AnyType] | None = None


@dataclass
class ImportLibraryResult:
    token: str
    definition: LibraryDefinition


@dataclass
class FinalizeLibraryParams:
    token: str


@dataclass
class FinalizeLibraryResult:
    pass


@dataclass
class ShutdownParams:
    pass


@dataclass
class ShutdownResult:
    pass


@dataclass
class ExitParams:
    pass


@dataclass
class RunKeywordParams:
    library_token: str
    name: str
    args: list[AnyType] | None = None
    kwargs: dict[str, AnyType] | None = None


@dataclass
class RunKeywordError:
    message: str
    type: str | None = None
    traceback: str | None = None
    mode: RunKeywordErrorMode | None = None


@dataclass
class RunKeywordResult:
    result: AnyType | None = None
    error: RunKeywordError | None = None


@dataclass
class ReleasedReference:
    # The text of a reference that the server sent.
    ref: str
    # The number of results that carried the reference since the client last released it; each counts once.
    count: int


@dataclass
class ReleaseReferencesParams:
    references: list[ReleasedReference]


@dataclass
class GetAttributeParams:
    # The text of a reference that the server sent.
    ref: str
    name: str


@dataclass
class CallMethodParams:
    # The text of a reference that the server sent.
    ref: str
    name: str
    # Encoded as the arguments of a keyword call.
    args: list[AnyType] | None = None
    kwargs: dict[str, AnyType] | None = None


@dataclass
class OperationParams:
    # The text of a reference that the server sent.
    ref: str
    # One of OPERATIONS.
    operation: str
    # The other operands, encoded as the arguments of a keyword call.
    args: list[AnyType] | None = None
    # The named arguments of `call`, the only operation that takes some.
    kwargs: dict[str, AnyType] | None = None


# The operations of `robot/operation`: the comparisons and the truth value, which every object has, and those that a
# reference names in its `operations`.
OPERATIONS: Final = ("eq", "ne", "lt", "le", "gt", "ge", "bool", "len", "contains", "getitem", "iter", "next", "call")

# The built-in exceptions that the error of an object request names, also for an exception of a subclass, so that the
# client raises them as such: Python relies on them in `hasattr()`, iteration, item access and its operators.
OBJECT_ERRORS: Final = ("AttributeError", "IndexError", "KeyError", "StopIteration", "TypeError")


@dataclass
class LogParams:
    message: str
    level: LogLevel | None = None
    html: bool | None = None
    console: bool | None = None
    timestamp: str | None = None


class ScopeKind(str, Enum):
    SUITE = "suite"
    TEST = "test"
    KEYWORD = "keyword"


class KeywordType(str, Enum):
    """Where a user keyword runs, as Robot Framework names it in the result."""

    KEYWORD = "KEYWORD"
    SETUP = "SETUP"
    TEARDOWN = "TEARDOWN"


class ScopeStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    SKIP = "SKIP"
    NOT_RUN = "NOT RUN"


@dataclass
class StartScopeParams:
    """The start of a suite, test or user keyword of the client's run."""

    kind: ScopeKind
    # The id of its result in Robot Framework, unique within the run, also for each call of a keyword in a loop.
    id: str
    name: str
    full_name: str | None = None
    doc: str | None = None
    tags: list[str] | None = None
    source: str | None = None
    lineno: int | None = None
    # Only of a keyword: its arguments and the variables that it assigns, as written, ...
    args: list[str] | None = None
    assign: list[str] | None = None
    # ... the name of the resource file that defines it, none for a keyword of the suite file itself, and whether it
    # runs as a setup, a teardown or a keyword.
    owner: str | None = None
    type: KeywordType | None = None


@dataclass
class StartScopeResult:
    pass


@dataclass
class EndScopeParams:
    """The end of a scope whose start the client reported."""

    kind: ScopeKind
    id: str
    status: ScopeStatus
    message: str | None = None
    # ISO 8601.
    start_time: str | None = None
    end_time: str | None = None


@dataclass
class EndScopeResult:
    pass


INITIALIZE_REQUEST = "robot/initialize"
INITIALIZED_NOTIFICATION = "robot/initialized"

IMPORT_LIBRARY_REQUEST = "robot/import_library"
FINALIZE_LIBRARY_REQUEST = "robot/finalize_library"
RUN_KEYWORD_REQUEST = "robot/run_keyword"

GET_ATTRIBUTE_REQUEST = "robot/get_attribute"
CALL_METHOD_REQUEST = "robot/call_method"
OPERATION_REQUEST = "robot/operation"

RELEASE_REFERENCES_NOTIFICATION = "robot/release_references"

START_SCOPE_REQUEST = "robot/start_scope"
END_SCOPE_REQUEST = "robot/end_scope"

SHUTDOWN_REQUEST = "robot/shutdown"
EXIT_NOTIFICATION = "robot/exit"

LOG_NOTIFICATION = "robot/log"
SET_LOG_LEVEL_NOTIFICATION = "robot/set_log_level"
TRACE_NOTIFICATION = "robot/trace"


def _no_object_access(method: str) -> JsonRpcResponseError:
    return JsonRpcResponseError(JsonRpcErrorCode.METHOD_NOT_FOUND, f"This server offers no object access ({method}).")


class ServerEndpoint(JsonRpcEndpoint):
    """What a server implements and a client calls."""

    @rpc_request(INITIALIZE_REQUEST)
    @abstractmethod
    async def initialize(self, params: InitializeParams) -> InitializeResult: ...

    @rpc_notification(INITIALIZED_NOTIFICATION)
    @abstractmethod
    async def initialized(self, params: InitializedParams) -> None: ...

    @rpc_notification(SET_LOG_LEVEL_NOTIFICATION)
    @abstractmethod
    async def set_log_level(self, params: SetLogLevelParams) -> None: ...

    @rpc_request(IMPORT_LIBRARY_REQUEST)
    @abstractmethod
    async def import_library(self, params: ImportLibraryParams) -> ImportLibraryResult: ...

    @rpc_request(RUN_KEYWORD_REQUEST)
    @abstractmethod
    async def run_keyword(self, params: RunKeywordParams) -> RunKeywordResult: ...

    @rpc_notification(RELEASE_REFERENCES_NOTIFICATION)
    async def release_references(self, params: ReleaseReferencesParams) -> None:
        """The client no longer holds these references; a server that sends no references never gets this."""

    # The requests about the objects that a server keeps. A server that sends no references, or that turns the access
    # off, refuses them as methods that it does not have.

    @rpc_request(GET_ATTRIBUTE_REQUEST)
    async def get_attribute(self, params: GetAttributeParams) -> RunKeywordResult:
        """Read an attribute of an object that the session keeps."""
        raise _no_object_access(GET_ATTRIBUTE_REQUEST)

    @rpc_request(CALL_METHOD_REQUEST)
    async def call_method(self, params: CallMethodParams) -> RunKeywordResult:
        """Call a method of an object that the session keeps."""
        raise _no_object_access(CALL_METHOD_REQUEST)

    @rpc_request(OPERATION_REQUEST)
    async def operation(self, params: OperationParams) -> RunKeywordResult:
        """Apply one of ``OPERATIONS`` to an object that the session keeps."""
        raise _no_object_access(OPERATION_REQUEST)

    # The start and end of the client's scopes. The client sends them only to a server that states `client_scopes`;
    # one that does not answers them without following them.

    @rpc_request(START_SCOPE_REQUEST)
    async def start_scope(self, params: StartScopeParams) -> StartScopeResult:
        """A suite, test or user keyword of the client's run has started."""
        return StartScopeResult()

    @rpc_request(END_SCOPE_REQUEST)
    async def end_scope(self, params: EndScopeParams) -> EndScopeResult:
        """A scope whose start the client reported has ended."""
        return EndScopeResult()

    @rpc_request(FINALIZE_LIBRARY_REQUEST)
    @abstractmethod
    async def finalize_library(self, params: FinalizeLibraryParams) -> FinalizeLibraryResult: ...

    @rpc_request(SHUTDOWN_REQUEST)
    @abstractmethod
    async def shutdown(self, params: ShutdownParams) -> ShutdownResult: ...

    @rpc_notification(EXIT_NOTIFICATION)
    @abstractmethod
    async def exit(self, params: ExitParams) -> None: ...


class ClientEndpoint(JsonRpcEndpoint):
    """What a client implements and a server calls."""

    @rpc_notification(LOG_NOTIFICATION)
    @abstractmethod
    async def log(self, params: LogParams) -> None: ...
