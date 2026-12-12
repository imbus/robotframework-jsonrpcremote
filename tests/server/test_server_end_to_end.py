"""End-to-end tests of the real server over the protocol, without the client.

They show what the client cannot: it drops messages below its log level itself, it only uses
some of the fields of an error, and it does not see what the server logs.
"""

import asyncio
import pickle
import socket
import subprocess
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fake_server import wait_until

from jsonrpcpeer import JsonRpcPeer, JsonRpcResponseError
from robot_jsonrpcremote_protocol import (
    CALL_METHOD_REQUEST,
    END_SCOPE_REQUEST,
    FINALIZE_LIBRARY_REQUEST,
    GET_ATTRIBUTE_REQUEST,
    IMPORT_LIBRARY_REQUEST,
    INITIALIZE_REQUEST,
    INITIALIZED_NOTIFICATION,
    LOG_NOTIFICATION,
    OPERATION_REQUEST,
    REF_KEY,
    RELEASE_REFERENCES_NOTIFICATION,
    RUN_KEYWORD_REQUEST,
    SET_LOG_LEVEL_NOTIFICATION,
    START_SCOPE_REQUEST,
    ArgumentKind,
    CallMethodParams,
    ClientCapabilities,
    EndScopeParams,
    EndScopeResult,
    FinalizeLibraryParams,
    FinalizeLibraryResult,
    GetAttributeParams,
    ImportLibraryParams,
    ImportLibraryResult,
    InitializedParams,
    InitializeParams,
    InitializeResult,
    KeywordDefinition,
    LibraryDefinition,
    LogLevel,
    LogParams,
    OperationParams,
    ReleasedReference,
    ReleaseReferencesParams,
    RunKeywordErrorMode,
    RunKeywordParams,
    RunKeywordResult,
    ScopeKind,
    ScopeStatus,
    ServerCapabilities,
    ServerInfo,
    SetLogLevelParams,
    StartScopeParams,
    StartScopeResult,
)
from robot_jsonrpcremote_server.__version__ import __version__

# The types of the typed keywords of EndToEndLib, in a module of their own.
TYPES = """\
from dataclasses import dataclass
from enum import Enum


@dataclass
class Point:
    x: int
    y: int


class Color(Enum):
    RED = "red"
    GREEN = "green"
"""

LIBRARY = """\
import logging
from collections.abc import Iterable
from datetime import datetime

from end_to_end_types import Color, Point

from robot.api import ContinuableFailure, FatalError, SkipExecution, logger
from robot.api.deco import keyword


# An object of a class that has no form in the value format.
class Thing:
    pass


class EndToEndLib:
    def paint(self, color: Color, at: list[Point] | None = None) -> Point:
        return Point(len(color.name), len(at or []))

    def move(self, at: Point) -> Point:
        return Point(at.x + 1, at.y + 1)

    def repr_of_point(self, at: Point) -> str:
        return repr(at)

    def paint_named(self, *, at: Point, color: Color) -> str:
        return f"{color.name} at {at.x},{at.y}"

    def sum_points(self, label: str, *points: Point) -> Point:
        return Point(sum(point.x for point in points), sum(point.y for point in points))

    def names_of_colors(self, **colors: Color) -> str:
        return ", ".join(f"{name}={color.name}" for name, color in sorted(colors.items()))

    def names_of_points(self, **points: Point) -> str:
        return ", ".join(f"{name}={point.x},{point.y}" for name, point in sorted(points.items()))

    def make_point(self):
        return Point(1, 2)

    def unresolvable(self) -> "NoSuchType":  # noqa: F821
        return "x"

    def letters(self, text: str) -> Iterable[str]:
        return list(text)

    def when(self, when: datetime) -> datetime:
        return when

    def make_tuple(self):
        return (1, 2)

    def make_thing(self):
        return Thing()

    def log_at_each_level(self):
        logger.trace("library at TRACE")
        logger.debug("library at DEBUG")
        logger.info("library at INFO")

    def log_with_python_logging(self):
        logging.getLogger("library").debug("library at DEBUG")
        logging.getLogger("library").info("library at INFO")

    def log_a_warning_and_html(self):
        logger.warn("a warning")
        logger.info("<b>bold</b>", html=True)

    def fail_with_value_error(self):
        raise ValueError("bad value")

    def fail_with_assertion(self):
        raise AssertionError("boom")

    def fail_with_a_long_message(self):
        raise AssertionError("\\n".join(f"line {number}" for number in range(1, 101)))

    def skip_the_test(self):
        raise SkipExecution("not today")

    def fail_continuably(self):
        raise ContinuableFailure("go on")

    def fail_fatally(self):
        raise FatalError("stop all")

    def ping(self):
        return "pong"

    def repr_of(self, value):
        return repr(value)

    def repr_of_named(self, **values):
        return repr(values)

    @keyword("Do ${something}")
    def do_something(self, something):
        pass

    @keyword("${someone} Now")
    def someone_now(self, someone):
        pass

    @keyword("Do ${what} Now")
    def do_what_now(self, what):
        return repr(what)

    @keyword("Add ${count} Items")
    def add_items(self, count):
        return repr(count)

    @keyword("Copy ${name} To")
    def copy_to(self, name, target):
        return repr((name, target))

    @keyword("Wait ${seconds:\\\\d+} Seconds")
    def wait_seconds(self, seconds: int):
        return repr(seconds)

    @keyword(types=None)
    def repr_without_conversion(self, value: Point):
        return repr(value)
"""

MISSING_DEPENDENCY_LIBRARY = """\
import a_module_that_does_not_exist


class MissingDependencyLib:
    pass
"""

FAILING_INIT_LIBRARY = """\
class FailingInitLib:
    def __init__(self):
        raise ValueError("cannot start")
"""

CLOSING_LIBRARY = """\
from robot.api import logger


class _Closing:
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(self):
        self.ROBOT_LIBRARY_LISTENER = self

    def _close(self):
        logger.info(f"{self.ROBOT_LIBRARY_SCOPE} library was closed")


class SuiteScope(_Closing):
    ROBOT_LIBRARY_SCOPE = "SUITE"


class TestScope(_Closing):
    ROBOT_LIBRARY_SCOPE = "TEST"
"""

DESCRIBED_LIBRARY = """\
from robot.api.deco import keyword


class DescribedLib:
    "Documentation of the library."

    ROBOT_LIBRARY_VERSION = "1.2.3"
    ROBOT_LIBRARY_DOC_FORMAT = "TEXT"
    ROBOT_LIBRARY_SCOPE = "SUITE"

    @keyword(tags=["first tag", "second tag"])
    def full_signature(
        self,
        first: str,
        /,
        second: int = 5,
        *rest: str,
        named: bool = True,
        plain=None,
        nested=[1, {"a": 2}],
        **others: int,
    ):
        "Documentation of the keyword."
"""

INIT_VALUES_LIBRARY = """\
class InitValuesLib:
    def __init__(self, *args, items: list = None, **kwargs):
        self.values = (args, items, kwargs)

    def values_of_init(self):
        return repr(self.values)
"""

PATH_LIBRARY = """\
class PathLib:
    def from_a_path(self):
        return "from a path"
"""

SECOND_LIBRARY = """\
class SecondLib:
    def second_keyword(self):
        pass
"""

DEFAULTS_LIBRARY = """\
from enum import Enum, IntEnum


class Button(Enum):
    LEFT = 1
    RIGHT = 2


class Color(IntEnum):
    RED = 1


class DefaultsLib:
    def scalars(self, a=None, b="x", c=True, d=5, e=1.5):
        pass

    def containers(self, a=[1, 2], b={"a": 2}):
        pass

    def members(self, a=Button.LEFT, b=Color.RED):
        pass

    def floats(self, a=float("inf"), b=float("nan")):
        pass

    def call(self, f=lambda: 1):
        return f()

    def list_default(self, value=[1, 2]):
        return f"{type(value).__name__} {value}"

    def enum_default(self, button=Button.LEFT):
        return f"{type(button).__name__} {button.name}"
"""

MARKED_LIBRARY = """\
import time
from pathlib import Path


class MarkedLib:
    "Writes a line into the file `marker` when it is closed; its import takes `delay` seconds."

    ROBOT_LIBRARY_SCOPE = "SUITE"
    ROBOT_LISTENER_API_VERSION = 3
    # Robot creates the instance three times for an import with an alias; only the first one waits.
    _waited = set()

    def __init__(self, marker, delay=0):
        if marker not in MarkedLib._waited:
            MarkedLib._waited.add(marker)
            time.sleep(float(delay))
        self.marker = Path(marker)
        self.ROBOT_LIBRARY_LISTENER = self

    def _close(self):
        with self.marker.open("a") as file:
            file.write("closed\\n")
"""

MESSAGE_CACHE_LIBRARY = """\
from robot.output import LOGGER


class MessageCacheLib:
    def cached_messages_naming(self, name):
        "Counts the messages that Robot keeps in the server for loggers that register later."
        cache = LOGGER._message_cache
        return 0 if cache is None else sum(name in message.message for message in cache)
"""

# A GLOBAL library that returns the same cart to every client; its types come from the libraries of the Robot tests.
SHARED_LIBRARY = """\
from references_types import Cart


class SharedLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self):
        self._cart = Cart("shared")

    def shared_cart(self) -> Cart:
        return self._cart

    def count_shared_items(self, cart: Cart) -> int:
        if cart is not self._cart:
            raise AssertionError("This is not the shared cart.")
        return len(cart.items)
"""

IMPORT_WARNING_LIBRARY = """\
from robot.api import logger

logger.warn("ImportWarningLib: warning at the import of the module")


class ImportWarningLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self):
        logger.warn("no configuration found")
        logger.info("ImportWarningLib: info in the constructor")
        logger.debug("ImportWarningLib: debug in the constructor")

    def ping(self):
        return "pong"
"""

# Only for the test of a server with one execution, which imports a GLOBAL library and its module once.
ONE_CLIENT_WARNING_LIBRARY = """\
from robot.api import logger


class OneClientWarningLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self):
        logger.warn("OneClientWarningLib: warning in the constructor")
"""

FAILING_IMPORT_LIBRARY = """\
from robot.api import logger


class FailingImportLib:
    def __init__(self):
        logger.warn("FailingImportLib: warning before the failure")
        raise RuntimeError("cannot start")
"""

# A keyword that gives a type to an argument that it does not have, which Robot Framework cannot create.
BROKEN_KEYWORD_LIBRARY = """\
from robot.api.deco import keyword


class BrokenKeywordLib:
    @keyword(types={"missing": int})
    def add_items(self, count):
        pass

    def ping(self):
        return "pong"
"""

# A library whose constructor counts its calls; formatted with its name and its scope.
COUNTING_LIBRARY = """\
class {name}:
    ROBOT_LIBRARY_SCOPE = "{scope}"
    created = 0

    def __init__(self):
        type(self).created += 1

    def instances(self):
        return type(self).created

    def instance_id(self):
        return id(self)
"""

COUNTING_LISTENER_LIBRARY = """\
class _Listener:
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(self, ended):
        self.ended = ended

    def end_test(self, data, result):
        self.ended.append(result.name)


class CountingListenerLib:
    ROBOT_LIBRARY_SCOPE = "TEST"
    created = 0
    ended = []

    def __init__(self):
        CountingListenerLib.created += 1
        self.ROBOT_LIBRARY_LISTENER = _Listener(CountingListenerLib.ended)

    def instances(self):
        return CountingListenerLib.created

    def ended_tests(self):
        return list(CountingListenerLib.ended)
"""

# The libraries of the Robot tests, among them ReferencesLib and its types.
_ATESTS_LIBRARIES = Path(__file__).resolve().parents[2] / "atests" / "libraries"

# Files of the server's own code. The module search path may name the package, in a development install.
_FILES_OF_THE_SERVER = ("peer.py", "_endpoint.py", "_runner.py", "__main__.py")


def _accepts_connections(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), 1).close()
    except OSError:
        return False
    return True


@dataclass
class _Server:
    port: int
    stderr: Path

    def log(self) -> str:
        return self.stderr.read_text()

    def last_error(self) -> str:
        """What the server logged last at ERROR level, with the traceback that follows it."""
        return self.log().rpartition("[ERROR] ")[2]


@contextmanager
def _running_server(directory: Path, *arguments: str) -> Iterator[_Server]:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port: int = probe.getsockname()[1]
    stderr = directory / f"server-{free_port}.stderr"
    with stderr.open("w") as file:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "robot_jsonrpcremote_server",
                "--port",
                str(free_port),
                "--pythonpath",
                str(directory),
                *arguments,
            ],
            cwd=directory,
            stderr=file,
        )
    try:
        wait_until(lambda: _accepts_connections(free_port), timeout=20)
        yield _Server(free_port, stderr)
    finally:
        process.terminate()
        process.wait(10)


@pytest.fixture(scope="module")
def library_directory(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory: Path = tmp_path_factory.mktemp("library")
    (directory / "end_to_end_types.py").write_text(TYPES)
    (directory / "EndToEndLib.py").write_text(LIBRARY)
    (directory / "MissingDependencyLib.py").write_text(MISSING_DEPENDENCY_LIBRARY)
    (directory / "FailingInitLib.py").write_text(FAILING_INIT_LIBRARY)
    (directory / "ClosingLib.py").write_text(CLOSING_LIBRARY)
    (directory / "DescribedLib.py").write_text(DESCRIBED_LIBRARY)
    (directory / "SecondLib.py").write_text(SECOND_LIBRARY)
    (directory / "InitValuesLib.py").write_text(INIT_VALUES_LIBRARY)
    (directory / "DefaultsLib.py").write_text(DEFAULTS_LIBRARY)
    (directory / "MarkedLib.py").write_text(MARKED_LIBRARY)
    (directory / "MessageCacheLib.py").write_text(MESSAGE_CACHE_LIBRARY)
    (directory / "SharedLib.py").write_text(SHARED_LIBRARY)
    (directory / "ImportWarningLib.py").write_text(IMPORT_WARNING_LIBRARY)
    (directory / "OneClientWarningLib.py").write_text(ONE_CLIENT_WARNING_LIBRARY)
    (directory / "FailingImportLib.py").write_text(FAILING_IMPORT_LIBRARY)
    (directory / "BrokenKeywordLib.py").write_text(BROKEN_KEYWORD_LIBRARY)
    for name, scope in (
        ("CountingTestLib", "TEST"),
        ("CountingSuiteLib", "SUITE"),
        ("CountingGlobalLib", "GLOBAL"),
        # Only for the test of a server with one execution, which keeps the count of a module.
        ("SharedCountingLib", "GLOBAL"),
    ):
        (directory / f"{name}.py").write_text(COUNTING_LIBRARY.format(name=name, scope=scope))
    (directory / "CountingListenerLib.py").write_text(COUNTING_LISTENER_LIBRARY)
    return directory


@pytest.fixture(scope="module")
def server(library_directory: Path) -> Iterator[_Server]:
    with _running_server(library_directory, "EndToEndLib") as running:
        yield running


@pytest.fixture(scope="module")
def server_without_libraries(library_directory: Path) -> Iterator[_Server]:
    with _running_server(library_directory) as running:
        yield running


@pytest.fixture(scope="module")
def server_with_two_libraries(library_directory: Path) -> Iterator[_Server]:
    with _running_server(library_directory, "SecondLib", "EndToEndLib") as running:
        yield running


@pytest.fixture(scope="module")
def server_with_tracebacks(library_directory: Path) -> Iterator[_Server]:
    with _running_server(library_directory, "--send-tracebacks") as running:
        yield running


@pytest.fixture(scope="module")
def server_without_pickles(library_directory: Path) -> Iterator[_Server]:
    with _running_server(library_directory, "--no-pickles", "EndToEndLib") as running:
        yield running


@pytest.fixture(scope="module")
def references_server(library_directory: Path) -> Iterator[_Server]:
    # One execution for all sessions: some tests watch from one session what the server does with another.
    with _running_server(
        library_directory,
        "--no-session-processes",
        "--pythonpath",
        str(_ATESTS_LIBRARIES),
        "ReferencesLib",
        "SharedLib",
    ) as running:
        yield running


@pytest.fixture(scope="module")
def server_with_one_execution(library_directory: Path) -> Iterator[_Server]:
    with _running_server(library_directory, "--no-session-processes", "EndToEndLib") as running:
        yield running


@pytest.fixture(scope="module")
def server_with_one_execution_without_libraries(library_directory: Path) -> Iterator[_Server]:
    with _running_server(library_directory, "--no-session-processes") as running:
        yield running


@pytest.fixture(scope="module")
def server_without_object_access(library_directory: Path) -> Iterator[_Server]:
    with _running_server(
        library_directory, "--no-object-access", "--pythonpath", str(_ATESTS_LIBRARIES), "ReferencesLib"
    ) as running:
        yield running


@pytest.fixture(scope="module")
def port(server: _Server) -> int:
    return server.port


class _Session:
    """A connection to the server; records the forwarded log messages."""

    def __init__(self, peer: JsonRpcPeer) -> None:
        self.peer = peer
        self.token = ""
        self.messages: list[str] = []
        self.log_params: list[LogParams] = []

    async def on_log(self, params: LogParams) -> None:
        self.messages.append(params.message)
        self.log_params.append(params)

    async def initialize(self, log_level: str | None = None, pickle_protocol: int | None = None) -> InitializeResult:
        capabilities = ClientCapabilities(pickle_protocol=pickle_protocol)
        return await self.peer.send_request_typed(
            InitializeResult, INITIALIZE_REQUEST, InitializeParams(capabilities=capabilities, log_level=log_level)
        )

    async def handshake(self, log_level: str | None = None, pickle_protocol: int | None = None) -> None:
        await self.initialize(log_level, pickle_protocol)
        await self.peer.send_notification(INITIALIZED_NOTIFICATION, InitializedParams())

    async def import_library(
        self, name: str, args: list[Any] | None = None, kw_args: dict[str, Any] | None = None
    ) -> ImportLibraryResult:
        imported = await self.peer.send_request_typed(
            ImportLibraryResult, IMPORT_LIBRARY_REQUEST, ImportLibraryParams(name=name, args=args, kw_args=kw_args)
        )
        self.token = imported.token
        return imported

    async def finalize_library(self, token: str | None = None) -> FinalizeLibraryResult:
        return await self.peer.send_request_typed(
            FinalizeLibraryResult,
            FINALIZE_LIBRARY_REQUEST,
            FinalizeLibraryParams(token=self.token if token is None else token),
        )

    async def run_keyword(
        self, name: str, args: list[Any] | None = None, kwargs: dict[str, Any] | None = None
    ) -> RunKeywordResult:
        return await self.peer.send_request_typed(
            RunKeywordResult,
            RUN_KEYWORD_REQUEST,
            RunKeywordParams(library_token=self.token, name=name, args=args, kwargs=kwargs),
        )

    async def release(self, *references: dict[str, Any], count: int = 1) -> None:
        """Release ``references``, each for ``count`` results."""
        released = [ReleasedReference(ref=reference[REF_KEY], count=count) for reference in references]
        await self.peer.send_notification(RELEASE_REFERENCES_NOTIFICATION, ReleaseReferencesParams(references=released))

    async def get_attribute(self, reference: dict[str, Any], name: str) -> RunKeywordResult:
        return await self.peer.send_request_typed(
            RunKeywordResult, GET_ATTRIBUTE_REQUEST, GetAttributeParams(ref=reference[REF_KEY], name=name)
        )

    async def call_method(self, reference: dict[str, Any], name: str, *args: Any, **kwargs: Any) -> RunKeywordResult:
        return await self.peer.send_request_typed(
            RunKeywordResult,
            CALL_METHOD_REQUEST,
            CallMethodParams(ref=reference[REF_KEY], name=name, args=list(args), kwargs=kwargs),
        )

    async def operation(self, reference: dict[str, Any], operation: str, *args: Any, **kwargs: Any) -> RunKeywordResult:
        return await self.peer.send_request_typed(
            RunKeywordResult,
            OPERATION_REQUEST,
            OperationParams(ref=reference[REF_KEY], operation=operation, args=list(args), kwargs=kwargs or None),
        )

    def library_messages(self) -> list[str]:
        """The forwarded messages without Robot's own TRACE lines about arguments and return values."""
        return [message for message in self.messages if message.startswith("library at ")]


@asynccontextmanager
async def _connection(port: int) -> AsyncIterator[_Session]:
    """A connection to the server, before the handshake."""
    peer = JsonRpcPeer(*await asyncio.open_connection("127.0.0.1", port))
    session = _Session(peer)
    peer.register_notification_handler(LOG_NOTIFICATION, session.on_log)
    peer.start()
    try:
        yield session
    finally:
        await peer.stop()


@asynccontextmanager
async def _session(
    port: int, log_level: str | None = None, pickle_protocol: int | None = None, library: str = "EndToEndLib"
) -> AsyncIterator[_Session]:
    """A connection to the server, after the handshake and with the library imported."""
    async with _connection(port) as session:
        await session.handshake(log_level, pickle_protocol)
        await session.import_library(library)
        yield session


async def _error_of(call: Awaitable[Any]) -> JsonRpcResponseError:
    with pytest.raises(JsonRpcResponseError) as exc_info:
        await call
    return exc_info.value


async def test_a_tcp_server_with_one_execution_states_shared_execution(server_with_one_execution: _Server) -> None:
    async with _connection(server_with_one_execution.port) as session:
        result = await session.initialize()

    assert result.capabilities is not None
    assert result.capabilities.shared_execution is True


async def test_client_at_debug_gets_the_debug_message_and_not_the_trace_message(port: int) -> None:
    async with _session(port, "DEBUG") as session:
        await session.run_keyword("Log At Each Level")

    assert session.library_messages() == ["library at DEBUG", "library at INFO"]


async def test_client_without_a_log_level_gets_the_messages_from_info_on(port: int) -> None:
    async with _session(port) as session:
        await session.run_keyword("Log At Each Level")

    assert session.library_messages() == ["library at INFO"]


async def test_client_that_changes_its_log_level_gets_the_messages_from_the_new_level_on(port: int) -> None:
    async with _session(port, "INFO") as session:
        await session.peer.send_notification(SET_LOG_LEVEL_NOTIFICATION, SetLogLevelParams(log_level="TRACE"))
        await session.run_keyword("Log At Each Level")

    assert session.library_messages() == ["library at TRACE", "library at DEBUG", "library at INFO"]


async def test_log_level_also_applies_to_python_logging(port: int) -> None:
    async with _session(port, "DEBUG") as verbose, _session(port) as quiet:
        await verbose.run_keyword("Log With Python Logging")
        await quiet.run_keyword("Log With Python Logging")

    assert verbose.library_messages() == ["library at DEBUG", "library at INFO"]
    assert quiet.library_messages() == ["library at INFO"]


async def test_clients_at_different_log_levels_get_the_messages_of_their_own_level(port: int) -> None:
    async with _session(port, "TRACE") as verbose, _session(port, "INFO") as quiet:
        await verbose.run_keyword("Log At Each Level")
        await quiet.run_keyword("Log At Each Level")
        await verbose.run_keyword("Log At Each Level")

    assert quiet.library_messages() == ["library at INFO"]
    assert verbose.library_messages() == ["library at TRACE", "library at DEBUG", "library at INFO"] * 2


async def test_forwarded_message_keeps_its_level_and_html_and_leaves_the_console_to_the_client(port: int) -> None:
    async with _session(port) as session:
        await session.run_keyword("Log A Warning And Html")

    assert [(params.message, params.level, params.html, params.console) for params in session.log_params] == [
        ("a warning", LogLevel.WARN, False, None),
        ("<b>bold</b>", LogLevel.INFO, True, None),
    ]


@pytest.mark.parametrize(
    ("keyword", "message", "error_type", "mode", "raising_line"),
    [
        ("Fail With Value Error", "ValueError: bad value", "ValueError", None, 'raise ValueError("bad value")'),
        ("Fail With Assertion", "boom", "AssertionError", None, 'raise AssertionError("boom")'),
        ("Skip The Test", "not today", "SkipExecution", RunKeywordErrorMode.SKIP, 'raise SkipExecution("not today")'),
        (
            "Fail Continuably",
            "go on",
            "ContinuableFailure",
            RunKeywordErrorMode.CONTINUABLE,
            'raise ContinuableFailure("go on")',
        ),
        (
            "Fail Fatally",
            "FatalError: stop all",
            "FatalError",
            RunKeywordErrorMode.FATAL,
            'raise FatalError("stop all")',
        ),
    ],
)
async def test_failed_keyword_reports_its_message_type_traceback_and_mode(
    port: int, keyword: str, message: str, error_type: str, mode: RunKeywordErrorMode | None, raising_line: str
) -> None:
    async with _session(port) as session:
        error = (await session.run_keyword(keyword)).error

    assert error is not None
    assert (error.message, error.type, error.mode) == (message, error_type, mode)
    assert error.traceback is not None
    assert raising_line in error.traceback
    assert "robot/running" not in error.traceback


async def test_failed_keyword_reports_its_whole_message(port: int) -> None:
    async with _session(port) as session:
        error = (await session.run_keyword("Fail With A Long Message")).error

    assert error is not None
    assert error.message == "\n".join(f"line {number}" for number in range(1, 101))


async def test_traceback_reaches_the_client_only_in_the_error(port: int) -> None:
    async with _session(port, "DEBUG") as session:
        error = (await session.run_keyword("Fail With Value Error")).error

    assert error is not None
    assert error.traceback is not None
    assert session.messages == []


async def test_server_runs_keywords_after_a_fatal_failure(port: int) -> None:
    async with _session(port) as session:
        await session.run_keyword("Fail Fatally")
        result = await session.run_keyword("Ping")

    assert result.result == "pong"
    assert result.error is None


async def test_keyword_call_before_the_handshake_is_answered_with_not_initialized(server: _Server) -> None:
    async with _connection(server.port) as session:
        error = await _error_of(session.run_keyword("Ping"))

    assert error.code == -32000
    assert error.message not in server.log()


async def test_library_import_before_the_end_of_the_handshake_is_answered_with_not_initialized(server: _Server) -> None:
    async with _connection(server.port) as session:
        await session.initialize()
        error = await _error_of(session.import_library("EndToEndLib"))

    assert error.code == -32000
    assert error.message not in server.log()


async def test_keyword_that_does_not_exist_is_answered_with_keyword_not_found(server: _Server) -> None:
    async with _session(server.port) as session:
        error = await _error_of(session.run_keyword("Does Not Exist"))

    assert error.code == -32001
    assert error.message == "Keyword 'Does Not Exist' not found in library 'EndToEndLib'."
    assert error.message not in server.log()


def _keyword(imported: ImportLibraryResult, name: str) -> KeywordDefinition:
    assert imported.definition is not None
    return next(keyword for keyword in imported.definition.keywords if keyword.name == name)


async def test_the_definition_names_classes_with_their_module(port: int) -> None:
    async with _connection(port) as session:
        await session.handshake()
        imported = await session.import_library("EndToEndLib")

    paint = _keyword(imported, "Paint")
    assert [arg.type for arg in paint.args] == ["end_to_end_types.Color", "list[end_to_end_types.Point] | None"]


async def test_the_definition_gives_the_return_type(port: int) -> None:
    async with _connection(port) as session:
        await session.handshake()
        imported = await session.import_library("EndToEndLib")

    assert _keyword(imported, "Paint").return_type == "end_to_end_types.Point"


async def test_a_keyword_without_a_return_type_has_none(port: int) -> None:
    async with _connection(port) as session:
        await session.handshake()
        imported = await session.import_library("EndToEndLib")

    assert _keyword(imported, "Make Point").return_type is None


async def test_a_return_type_that_the_server_cannot_resolve_is_left_out(port: int) -> None:
    async with _connection(port) as session:
        await session.handshake()
        imported = await session.import_library("EndToEndLib")

    assert _keyword(imported, "Unresolvable").return_type is None


async def test_a_class_that_robot_framework_does_not_resolve_by_its_name_is_named_with_its_module(port: int) -> None:
    async with _session(port) as session:
        imported_types = _keyword(await session.import_library("EndToEndLib"), "Letters")
        result = await session.run_keyword("Letters", ["ab"])

    assert imported_types.return_type == "collections.abc.Iterable[str]"
    assert result.result == ["a", "b"]


async def test_the_definition_names_standard_types_as_robot_framework_does(port: int) -> None:
    async with _connection(port) as session:
        await session.handshake()
        imported = await session.import_library("EndToEndLib")

    when = _keyword(imported, "When")
    assert [arg.type for arg in when.args] == ["datetime"]
    assert when.return_type == "datetime"


async def test_a_dataclass_argument_becomes_its_class(port: int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of Point", [{"x": 1, "y": 2}])

    assert result.error is None
    assert result.result == "Point(x=1, y=2)"


async def test_a_keyword_without_types_gets_its_arguments_as_they_arrive(port: int) -> None:
    # @keyword(types=None) leaves the keyword without types, as BuiltIn's Get Variable Value on Robot Framework 7.2.
    async with _session(port) as session:
        positional = await session.run_keyword("Repr Without Conversion", [{"x": 1, "y": 2}])
        named = await session.run_keyword("Repr Without Conversion", kwargs={"value": {"x": 1, "y": 2}})

    assert positional.error is None
    assert positional.result == "{'x': 1, 'y': 2}"
    assert named.error is None
    assert named.result == "{'x': 1, 'y': 2}"


async def test_named_arguments_become_their_declared_types(port: int) -> None:
    async with _session(port) as session:
        named_only = await session.run_keyword("Paint Named", kwargs={"at": {"x": 1, "y": 2}, "color": "RED"})
        positional_or_named = await session.run_keyword("Paint", kwargs={"color": "RED", "at": [{"x": 1, "y": 2}]})

    assert named_only.error is None
    assert named_only.result == "RED at 1,2"
    # Paint returns a Point of the length of the name of the member and the number of points.
    assert positional_or_named.result == {"x": 3, "y": 1}


async def test_star_args_and_star_star_kwargs_become_their_declared_types(port: int) -> None:
    async with _session(port) as session:
        total = await session.run_keyword("Sum Points", ["total", {"x": 1, "y": 2}, {"x": 3, "y": 4}])
        names = await session.run_keyword("Names Of Colors", kwargs={"first": "RED", "second": "green"})
        # A dataclass, which Robot Framework cannot build itself.
        points = await session.run_keyword("Names Of Points", kwargs={"a": {"x": 1, "y": 2}})

    assert total.result == {"x": 4, "y": 6}
    assert points.error is None
    assert points.result == "a=1,2"
    # "green" is no name of a member: Robot Framework converts it, as for a local library.
    assert names.error is None
    assert names.result == "first=RED, second=GREEN"


async def test_an_enum_name_is_converted_as_by_a_local_library(port: int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Paint", ["red"])

    # Paint returns a Point whose x is the length of the name of the member.
    assert result.error is None
    assert result.result == {"x": 3, "y": 0}


async def test_an_enum_name_that_is_no_member_fails_with_robot_frameworks_message(port: int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Paint", ["BLUE"])

    assert result.error is not None
    assert result.error.message == (
        "ValueError: Argument 'color' got value 'BLUE' that cannot be converted to Color: "
        "Color does not have member 'BLUE'. Available: 'GREEN' and 'RED'"
    )


async def test_a_dataclass_form_that_does_not_fit_is_refused(port: int) -> None:
    async with _session(port) as session:
        error = await _error_of(session.run_keyword("Move", [{"x": 1}]))

    assert error.code == -32602
    assert error.message == (
        "Argument 'at' got value '{'x': 1}' (dictionary) that cannot be converted to end_to_end_types.Point: "
        "missing field 'y'"
    )


@pytest.mark.parametrize("pickle_protocol", [None, pickle.HIGHEST_PROTOCOL], ids=["no pickles", "pickles"])
async def test_a_declared_return_value_travels_in_its_form(port: int, pickle_protocol: int | None) -> None:
    async with _session(port, pickle_protocol=pickle_protocol) as session:
        result = await session.run_keyword("Move", [{"x": 1, "y": 2}])

    assert result.result == {"x": 2, "y": 3}


async def test_a_return_value_without_a_declared_type_is_tagged_or_pickled_by_client(port: int) -> None:
    async with _session(port) as not_reading, _session(port, pickle_protocol=pickle.HIGHEST_PROTOCOL) as reading:
        to_not_reading = await not_reading.run_keyword("Make Point")
        to_reading = await reading.run_keyword("Make Point")

    assert to_not_reading.result == {"__type__": "end_to_end_types.Point", "x": 1, "y": 2}
    assert isinstance(to_reading.result, dict)
    assert set(to_reading.result) == {"__pickled__"}


# A pickle whose unpickling would import a module that does not exist.
_PICKLE_OF_A_MISSING_MODULE = {"__pickled__": b"cmodule_that_does_not_exist\nThing\n.".hex()}


async def test_pickles_go_only_to_a_client_that_reads_them(port: int) -> None:
    async with _session(port, pickle_protocol=pickle.HIGHEST_PROTOCOL) as reading, _session(port) as not_reading:
        to_reading = await reading.run_keyword("Make Tuple")
        to_not_reading = await not_reading.run_keyword("Make Tuple")

    assert isinstance(to_reading.result, dict)
    assert set(to_reading.result) == {"__pickled__"}
    assert to_not_reading.result == {"__type__": "tuple", "value": [1, 2]}


async def test_a_pickle_argument_without_the_agreement_is_refused(port: int) -> None:
    async with _session(port) as session:
        error = await _error_of(session.run_keyword("Repr Of", [_PICKLE_OF_A_MISSING_MODULE]))

    # Not the ModuleNotFoundError of unpickling it.
    assert error.code == -32602
    assert error.message == "Argument 'value' is a pickle, but no pickles are agreed."


async def test_a_pickle_argument_to_a_server_without_pickles_is_refused(server_without_pickles: _Server) -> None:
    async with _session(server_without_pickles.port, pickle_protocol=pickle.HIGHEST_PROTOCOL) as session:
        error = await _error_of(session.run_keyword("Repr Of", [_PICKLE_OF_A_MISSING_MODULE]))

    assert error.code == -32602
    assert error.message == "Argument 'value' is a pickle, but the server reads no pickles."


async def test_a_return_value_without_a_form_is_a_reference_for_a_client_without_pickles(port: int) -> None:
    async with _session(port) as session:
        thing = await _result(session, "Make Thing")

    assert set(thing) == {REF_KEY, "type", "repr", "hash", "operations", "methods"}
    assert thing["type"] == "EndToEndLib.Thing"


async def test_a_return_value_without_a_form_is_a_reference_from_a_server_without_pickles(
    server_without_pickles: _Server,
) -> None:
    async with _session(server_without_pickles.port, pickle_protocol=pickle.HIGHEST_PROTOCOL) as session:
        thing = await _result(session, "Make Thing")

    assert set(thing) == {REF_KEY, "type", "repr", "hash", "operations", "methods"}
    assert thing["type"] == "EndToEndLib.Thing"


async def test_name_with_embedded_values_is_answered_with_keyword_not_found(port: int) -> None:
    async with _session(port) as session:
        error = await _error_of(session.run_keyword("Do It Now"))

    assert error.code == -32001
    assert error.message == "Keyword 'Do It Now' not found in library 'EndToEndLib'."


@pytest.mark.parametrize("value", ["3", [1, 2], "C:\\temp", "${amount}"])
async def test_keyword_with_embedded_arguments_gets_the_value(port: int, value: str | list[int]) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Add ${count} Items", [value])

    assert result.error is None
    assert result.result == repr(value)


@pytest.mark.parametrize(
    ("args", "kwargs"), [(["a", "b"], None), (["a"], {"target": "b"})], ids=["positional", "named"]
)
async def test_keyword_with_embedded_arguments_gets_further_arguments(
    port: int, args: list[str], kwargs: dict[str, str] | None
) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Copy ${name} To", args, kwargs)

    assert result.error is None
    assert result.result == repr(("a", "b"))


@pytest.mark.parametrize("value", ["5", 5])
async def test_embedded_argument_with_a_type_and_its_own_pattern(port: int, value: str | int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Wait ${seconds:\\d+} Seconds", [value])

    assert result.error is None
    assert result.result == "5"


async def test_keyword_whose_name_fits_other_keywords_is_found(port: int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Do ${what} Now", ["it"])

    assert result.error is None
    assert result.result == "'it'"


async def test_library_that_the_server_does_not_serve_is_refused_with_invalid_params(server: _Server) -> None:
    async with _connection(server.port) as session:
        await session.handshake()
        error = await _error_of(session.import_library("OtherLibrary"))

    assert error.code == -32602
    assert error.message == "Library 'OtherLibrary' is not available."
    assert error.message not in server.log()


async def test_import_without_a_name_is_refused_with_invalid_params(server_without_libraries: _Server) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        error = await _error_of(session.import_library(""))

    assert error.code == -32602
    assert "name cannot be empty" in error.message
    assert error.message not in server_without_libraries.log()


async def test_library_with_a_missing_dependency_is_reported_with_the_message_of_robot(
    server_without_libraries: _Server,
) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        error = await _error_of(session.import_library("MissingDependencyLib"))

    assert error.code == -32603
    assert "No module named 'a_module_that_does_not_exist'" in error.message
    assert "    import a_module_that_does_not_exist" in error.message
    assert "PYTHONPATH:" in error.message
    assert not [file for file in _FILES_OF_THE_SERVER if file in error.message]
    assert error.data is None


async def test_library_whose_initialization_fails_is_reported_with_the_message_of_robot(
    server_without_libraries: _Server,
) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        error = await _error_of(session.import_library("FailingInitLib"))

    assert error.code == -32603
    assert "ValueError: cannot start" in error.message
    assert 'raise ValueError("cannot start")' in error.message
    assert not [file for file in _FILES_OF_THE_SERVER if file in error.message]
    assert error.data is None


async def test_keyword_gets_nested_json_values_unchanged(port: int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of", [{"a": [1, 2]}])

    assert result.error is None
    assert result.result == "{'a': [1, 2]}"


async def test_keyword_gets_a_boolean_as_a_boolean(port: int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of", [True])

    assert result.error is None
    assert result.result == "True"


@pytest.mark.parametrize(
    "value",
    ["C:\\temp\\new", "\\d+", "end\\", "\\", "a\\nb", "${amount}", "@{items}", "&{map}", "%{PATH}", "${{1+1}}"],
)
async def test_keyword_gets_a_string_unchanged(port: int, value: str) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of", [value])

    assert result.error is None
    assert result.result == repr(value)


async def test_keyword_gets_an_equals_sign_in_a_positional_value(port: int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of", ["value=1"])

    assert result.error is None
    assert result.result == "'value=1'"


@pytest.mark.parametrize("value", [["C:\\temp", "${amount}"], {"path": "C:\\temp", "text": "${amount}"}])
async def test_keyword_gets_strings_in_a_list_or_a_dict_unchanged(port: int, value: list[str] | dict[str, str]) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of", [value])

    assert result.error is None
    assert result.result == repr(value)


@pytest.mark.parametrize("value", ["C:\\temp\\new", "${amount}"])
async def test_keyword_gets_a_named_string_unchanged(port: int, value: str) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of", kwargs={"value": value})

    assert result.error is None
    assert result.result == repr(value)


@pytest.mark.parametrize("name", ["a\\b", "${key}", "a=b"])
async def test_keyword_gets_the_name_of_a_named_argument_unchanged(port: int, name: str) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of Named", kwargs={name: "1"})

    assert result.error is None
    assert result.result == repr({name: "1"})


@asynccontextmanager
async def _session_with_builtin(server: _Server) -> AsyncIterator[_Session]:
    """A session with Robot's library BuiltIn imported, whose keywords run other keywords."""
    async with _connection(server.port) as session:
        await session.handshake()
        await session.import_library("BuiltIn")
        yield session


async def test_client_that_goes_away_during_a_keyword_leaves_no_error_in_the_log(
    server_without_libraries: _Server,
) -> None:
    async with _session_with_builtin(server_without_libraries) as leaving:
        keyword = asyncio.create_task(leaving.run_keyword("Sleep", ["0.5s"]))
        await asyncio.sleep(0.1)
        leaving.peer.writer.transport.abort()
        await asyncio.gather(keyword, return_exceptions=True)

    # The server runs one keyword at a time, so this one ends after the other one has ended.
    async with _session_with_builtin(server_without_libraries) as staying:
        await staying.run_keyword("Log", ["after"])
    await asyncio.sleep(0.2)

    assert "never retrieved" not in server_without_libraries.log()
    assert "Connection lost" not in server_without_libraries.log()


async def test_run_keywords_finds_and(server_without_libraries: _Server) -> None:
    async with _session_with_builtin(server_without_libraries) as session:
        result = await session.run_keyword("Run Keywords", ["Log", "first", "AND", "Log", "second"])

    assert result.error is None
    assert "first" in session.messages
    assert "second" in session.messages


async def test_run_keyword_if_finds_else(server_without_libraries: _Server) -> None:
    async with _session_with_builtin(server_without_libraries) as session:
        result = await session.run_keyword("Run Keyword If", [False, "Fail", "no", "ELSE", "Set Variable", "fine"])

    assert result.error is None
    assert result.result == "fine"


async def test_run_keyword_gets_a_string_unchanged(server_without_libraries: _Server) -> None:
    async with _session_with_builtin(server_without_libraries) as session:
        result = await session.run_keyword("Run Keyword", ["Set Variable", "C:\\temp\\new"])

    assert result.error is None
    assert result.result == "C:\\temp\\new"


@pytest.mark.parametrize("word", ["AND", "ELSE", "ELSE IF", "AS", "WITH NAME"])
async def test_keyword_gets_a_control_word_unchanged(port: int, word: str) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Repr Of", [word])

    assert result.error is None
    assert result.result == repr(word)


async def _values_of_init(server: _Server, args: list[Any] | None = None, kw_args: dict[str, Any] | None = None) -> Any:
    """What the __init__ of a library gets from an import with ``args`` and ``kw_args``."""
    async with _connection(server.port) as session:
        await session.handshake()
        await session.import_library("InitValuesLib", args, kw_args)
        result = await session.run_keyword("Values Of Init")

    assert result.error is None
    return result.result


@pytest.mark.parametrize("value", ["C:\\temp\\new", "${amount}"])
async def test_library_gets_a_string_unchanged(server_without_libraries: _Server, value: str) -> None:
    assert await _values_of_init(server_without_libraries, args=[value]) == repr(((value,), None, {}))


async def test_library_gets_an_equals_sign_in_a_positional_value(server_without_libraries: _Server) -> None:
    assert await _values_of_init(server_without_libraries, args=["key=value"]) == repr((("key=value",), None, {}))


@pytest.mark.parametrize("value", ["C:\\temp\\new", "${amount}"])
async def test_library_gets_a_named_string_unchanged(server_without_libraries: _Server, value: str) -> None:
    assert await _values_of_init(server_without_libraries, kw_args={"path": value}) == repr(((), None, {"path": value}))


@pytest.mark.parametrize("name", ["a\\b", "${key}", "a=b"])
async def test_library_gets_the_name_of_a_named_argument_unchanged(
    server_without_libraries: _Server, name: str
) -> None:
    assert await _values_of_init(server_without_libraries, kw_args={name: "1"}) == repr(((), None, {name: "1"}))


async def test_library_converts_a_named_list_with_a_backslash(server_without_libraries: _Server) -> None:
    values = await _values_of_init(server_without_libraries, kw_args={"items": ["C:\\temp"]})

    assert values == repr(((), ["C:\\temp"], {}))


@pytest.mark.parametrize(
    "folder",
    [
        "${folder}",
        pytest.param(
            "back\\new",
            marks=pytest.mark.skipif(
                sys.platform == "win32", reason="A name cannot hold a backslash there, and every path holds one."
            ),
        ),
    ],
)
async def test_library_from_a_path_is_imported(server_without_libraries: _Server, tmp_path: Path, folder: str) -> None:
    library = tmp_path / folder / "PathLib.py"
    library.parent.mkdir()
    library.write_text(PATH_LIBRARY)

    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        imported = await session.import_library(str(library))
        result = await session.run_keyword("From A Path")

    assert imported.definition.name == "PathLib"
    assert [keyword.name for keyword in imported.definition.keywords] == ["From A Path"]
    assert result.error is None
    assert result.result == "from a path"


async def test_definition_carries_the_name_of_the_library(port: int) -> None:
    async with _connection(port) as session:
        await session.handshake()
        imported = await session.import_library("EndToEndLib")

    assert imported.definition.name == "EndToEndLib"
    assert imported.token != "EndToEndLib"


async def test_two_imports_of_one_library_carry_the_same_name(port: int) -> None:
    async with _connection(port) as first, _connection(port) as second:
        await first.handshake()
        await second.handshake()
        one = await first.import_library("EndToEndLib")
        other = await second.import_library("EndToEndLib")

    assert one.definition.name == other.definition.name == "EndToEndLib"
    assert one.token != other.token


async def test_wrong_number_of_arguments_is_a_failure_of_the_keyword(port: int) -> None:
    async with _session(port) as session:
        result = await session.run_keyword("Ping", ["unexpected"])

    assert result.error is not None
    assert result.error.message.endswith("expected 0 arguments, got 1.")


async def test_unknown_library_token_is_answered_with_an_error_that_names_it_and_logged_with_its_traceback(
    server_without_libraries: _Server,
) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        session.token = "nope"
        error = await _error_of(session.run_keyword("Ping"))

    assert error.code == -32603
    assert "'nope'" in error.message
    assert error.data is None
    assert session.messages == []
    logged = server_without_libraries.last_error()
    assert logged.startswith(
        f"The handler of request '{RUN_KEYWORD_REQUEST}' failed\nTraceback (most recent call last):"
    )
    assert error.message in logged


async def test_server_with_the_option_sends_the_traceback_and_logs_it(server_with_tracebacks: _Server) -> None:
    async with _connection(server_with_tracebacks.port) as session:
        await session.handshake()
        session.token = "nope"
        error = await _error_of(session.run_keyword("Ping"))

    assert error.code == -32603
    assert "'nope'" in error.message
    assert str(error.data).startswith("Traceback (most recent call last):")
    assert "_runner.py" in str(error.data)
    logged = server_with_tracebacks.last_error()
    assert logged.startswith(
        f"The handler of request '{RUN_KEYWORD_REQUEST}' failed\nTraceback (most recent call last):"
    )
    assert error.message in logged


async def test_finalized_library_is_gone(port: int) -> None:
    async with _session(port) as session:
        await session.finalize_library()
        error = await _error_of(session.run_keyword("Ping"))

    assert error.code == -32603
    assert error.message == f"No library '{session.token}' found."


async def test_finalizing_an_unknown_token_or_twice_is_no_error(port: int) -> None:
    async with _session(port) as session:
        assert await session.finalize_library() == FinalizeLibraryResult()
        assert await session.finalize_library() == FinalizeLibraryResult()
        assert await session.finalize_library("unknown token") == FinalizeLibraryResult()


@pytest.mark.parametrize(("library", "scope"), [("ClosingLib.SuiteScope", "SUITE"), ("ClosingLib.TestScope", "TEST")])
async def test_finalizing_closes_the_listener_of_a_library(
    server_without_libraries: _Server, library: str, scope: str
) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await session.import_library(library)
        before = list(session.messages)
        await session.finalize_library()

    assert before == []
    assert session.messages == [f"{scope} library was closed"]


def _lines_in(marker: Path) -> int:
    """How often `MarkedLib` has written into ``marker``, that is, how often it was closed."""
    return len(marker.read_text().splitlines()) if marker.exists() else 0


async def _disconnect_while_importing(session: _Session, marker: Path) -> None:
    """Start an import that takes 1 s, and let the client go after 0.3 s without waiting for the answer."""
    importing = asyncio.create_task(session.import_library("MarkedLib", [str(marker), 1]))
    await asyncio.sleep(0.3)
    session.peer.writer.transport.abort()
    await asyncio.gather(importing, return_exceptions=True)


async def test_library_of_a_client_that_disconnects_is_finalized_once(
    server_without_libraries: _Server, tmp_path: Path
) -> None:
    marker = tmp_path / "closed"
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await session.import_library("MarkedLib", [str(marker)])

    wait_until(lambda: _lines_in(marker) >= 1, timeout=10)
    assert _lines_in(marker) == 1


async def test_library_whose_import_runs_when_the_client_disconnects_is_finalized_once(
    server_without_libraries: _Server, tmp_path: Path
) -> None:
    marker = tmp_path / "closed"
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await _disconnect_while_importing(session, marker)

    wait_until(lambda: _lines_in(marker) >= 1, timeout=10)
    assert _lines_in(marker) == 1


async def test_both_libraries_are_finalized_when_the_client_disconnects_during_the_second_import(
    server_without_libraries: _Server, tmp_path: Path
) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await session.import_library("MarkedLib", [str(first)])
        await _disconnect_while_importing(session, second)

    wait_until(lambda: _lines_in(first) >= 1 and _lines_in(second) >= 1, timeout=10)
    assert (_lines_in(first), _lines_in(second)) == (1, 1)


async def test_imports_leave_no_messages_in_the_server(server_without_libraries: _Server) -> None:
    for _ in range(100):
        async with _connection(server_without_libraries.port) as session:
            await session.handshake()
            await session.import_library("EndToEndLib")
            await session.finalize_library()

    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await session.import_library("MessageCacheLib")
        result = await session.run_keyword("Cached Messages Naming", ["EndToEndLib"])

    assert result.error is None
    assert result.result == 0


async def _definition_of_the_described_library(server: _Server) -> LibraryDefinition:
    async with _connection(server.port) as session:
        await session.handshake()
        return (await session.import_library("DescribedLib")).definition


async def test_library_definition_describes_the_library(server_without_libraries: _Server) -> None:
    definition = await _definition_of_the_described_library(server_without_libraries)

    assert definition.doc == "Documentation of the library."
    assert definition.doc_format == "TEXT"
    assert definition.scope == "SUITE"
    assert definition.version == "1.2.3"
    assert definition.source is not None
    assert Path(definition.source).name == "DescribedLib.py"
    assert isinstance(definition.lineno, int)


async def test_library_definition_describes_a_keyword(server_without_libraries: _Server) -> None:
    definition = await _definition_of_the_described_library(server_without_libraries)

    keyword = definition.keywords[0]
    assert keyword.name == "Full Signature"
    assert keyword.doc == "Documentation of the keyword."
    assert keyword.tags == ["first tag", "second tag"]
    assert keyword.source is not None
    assert Path(keyword.source).name == "DescribedLib.py"
    assert isinstance(keyword.lineno, int)


async def test_library_definition_describes_the_arguments(server_without_libraries: _Server) -> None:
    definition = await _definition_of_the_described_library(server_without_libraries)

    assert [(arg.name, arg.type, arg.has_default, arg.default, arg.kind) for arg in definition.keywords[0].args] == [
        ("first", "str", False, None, ArgumentKind.POSITIONAL_ONLY),
        ("", "", False, None, ArgumentKind.POSITIONAL_ONLY_MARKER),
        ("second", "int", True, 5, ArgumentKind.POSITIONAL_OR_NAMED),
        ("rest", "str", False, None, ArgumentKind.VAR_POSITIONAL),
        ("named", "bool", True, True, ArgumentKind.NAMED_ONLY),
        ("plain", "", True, None, ArgumentKind.NAMED_ONLY),
        ("nested", "", True, "[1, {'a': 2}]", ArgumentKind.NAMED_ONLY),
        ("others", "int", False, None, ArgumentKind.VAR_NAMED),
    ]


async def _defaults_of(server: _Server, keyword: str) -> list[Any]:
    """The defaults of the arguments of ``keyword`` in the definition of ``DefaultsLib``."""
    async with _connection(server.port) as session:
        await session.handshake()
        definition = (await session.import_library("DefaultsLib")).definition
    [found] = [kw for kw in definition.keywords if kw.name == keyword]
    return [arg.default for arg in found.args]


async def test_defaults_that_are_json_scalars_arrive_as_they_are(server_without_libraries: _Server) -> None:
    defaults = await _defaults_of(server_without_libraries, "Scalars")

    assert defaults == [None, "x", True, 5, 1.5]
    assert [type(default) for default in defaults] == [type(None), str, bool, int, float]


async def test_list_and_dict_defaults_arrive_as_their_text(server_without_libraries: _Server) -> None:
    assert await _defaults_of(server_without_libraries, "Containers") == ["[1, 2]", "{'a': 2}"]


async def test_enum_members_as_defaults_arrive_as_their_names(server_without_libraries: _Server) -> None:
    assert await _defaults_of(server_without_libraries, "Members") == ["LEFT", "RED"]


async def test_library_with_a_default_that_cannot_be_pickled_is_imported(server_without_libraries: _Server) -> None:
    [default] = await _defaults_of(server_without_libraries, "Call")

    assert isinstance(default, str)
    assert default.startswith("<function")


async def test_floats_that_json_cannot_carry_arrive_as_their_text(server_without_libraries: _Server) -> None:
    assert await _defaults_of(server_without_libraries, "Floats") == ["inf", "nan"]


async def test_keyword_called_without_the_argument_runs_with_its_real_default(
    server_without_libraries: _Server,
) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await session.import_library("DefaultsLib")
        result = await session.run_keyword("Call")

    assert result.error is None
    assert result.result == 1


async def _result_of_defaults_lib(server: _Server, keyword: str, args: list[Any]) -> RunKeywordResult:
    async with _connection(server.port) as session:
        await session.handshake()
        await session.import_library("DefaultsLib")
        return await session.run_keyword(keyword, args)


async def test_string_for_an_argument_with_a_list_default_becomes_a_list(server_without_libraries: _Server) -> None:
    result = await _result_of_defaults_lib(server_without_libraries, "List Default", ["[3, 4]"])

    assert result.error is None
    assert result.result == "list [3, 4]"


async def test_string_for_an_argument_with_an_enum_default_becomes_the_member(
    server_without_libraries: _Server,
) -> None:
    result = await _result_of_defaults_lib(server_without_libraries, "Enum Default", ["RIGHT"])

    assert result.error is None
    assert result.result == "Button RIGHT"


async def test_import_without_a_name_takes_the_first_library_of_the_server(server_with_two_libraries: _Server) -> None:
    async with _connection(server_with_two_libraries.port) as session:
        await session.handshake()
        imported = await session.import_library("")

    assert [keyword.name for keyword in imported.definition.keywords] == ["Second Keyword"]


async def test_initialize_reports_what_the_server_serves(server_with_two_libraries: _Server) -> None:
    async with _connection(server_with_two_libraries.port) as session:
        result = await session.initialize()

    assert result.capabilities == ServerCapabilities(
        support_exit=True,
        libraries=["SecondLib", "EndToEndLib"],
        pickle_protocol=pickle.HIGHEST_PROTOCOL,
        client_scopes=True,
    )
    assert result.server_info == ServerInfo(name="RobotJsonRpcRemoteServer", version=__version__)


# --- objects that stay on the server --------------------------------------------------------------------------------

PICKLE_AGREEMENTS = pytest.mark.parametrize(
    "pickle_protocol", [None, pickle.HIGHEST_PROTOCOL], ids=["no pickles", "pickles"]
)


async def _result(session: _Session, name: str, *args: Any) -> Any:
    """The return value of a keyword that must not fail."""
    result = await session.run_keyword(name, list(args))
    assert result.error is None, result.error
    return result.result


def _ref(reference: dict[str, Any]) -> dict[str, Any]:
    """A reference as a client sends it back: its text alone."""
    return {REF_KEY: reference[REF_KEY]}


async def _eventually(condition: Callable[[], Awaitable[bool]], timeout: float = 10) -> None:
    deadline = asyncio.get_running_loop().time() + timeout
    while not await condition():
        assert asyncio.get_running_loop().time() < deadline, "condition not met in time"
        await asyncio.sleep(0.05)


@PICKLE_AGREEMENTS
async def test_a_returned_object_comes_back_as_the_same_object(
    references_server: _Server, pickle_protocol: int | None
) -> None:
    async with _session(references_server.port, pickle_protocol=pickle_protocol, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart", "apple")
        await _result(session, "Add Item", _ref(cart), "one")
        # The whole reference as the server sent it: the server reads only its text.
        await _result(session, "Add Item", cart, "two")
        count = await _result(session, "Count Items", _ref(cart))
        same = await session.run_keyword("Same Cart", [_ref(cart)])

    assert set(cart) == {REF_KEY, "type", "repr", "hash", "operations", "methods"}
    assert cart["type"] == "references_types.Cart"
    assert cart["repr"] == "<Cart apple with 0 items>"
    assert count == 2
    assert same.error is None


async def test_an_object_that_only_the_server_holds_stays_usable(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart")
        await _result(session, "Wait A Moment", 0.1)
        alive = await _result(session, "Live Carts")
        count = await _result(session, "Count Items", _ref(cart))

    assert alive == 1
    assert count == 0


async def test_an_object_without_weak_references_comes_back_as_the_same_object(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Slotted Cart")
        count = await _result(session, "Count Slotted Items", _ref(cart))

    assert cart["type"] == "ReferencesLib.SlottedCart"
    assert count == 2


async def test_a_global_library_gives_each_client_its_own_reference(references_server: _Server) -> None:
    async with _session(references_server.port, library="SharedLib") as first:
        async with _session(references_server.port, library="SharedLib") as second:
            mine = await _result(first, "Shared Cart")
            theirs = await _result(second, "Shared Cart")
        # The second client is gone, with what its session kept.
        count = await _result(first, "Count Shared Items", _ref(mine))

    assert mine[REF_KEY] != theirs[REF_KEY]
    assert count == 0


async def test_a_thread_bound_object_is_used_released_and_dropped_in_its_thread(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as observer:
        before = await _result(observer, "Thread Bound Alive")
        async with _session(references_server.port, library="ReferencesLib") as session:
            released = await _result(session, "Open Thread Bound")
            await _result(session, "Open Thread Bound")
            used = await _result(session, "Use Thread Bound", _ref(released))
            await session.release(released)
            alive = await _result(session, "Thread Bound Alive")
        # The connection ended while its session still kept the other object.

        async def all_dropped() -> bool:
            return bool(await _result(observer, "Thread Bound Alive") == before)

        await _eventually(all_dropped)
        violations = await _result(observer, "Thread Violations")

    assert used == "used"
    assert alive == before + 1
    assert violations == []


async def test_an_object_returned_again_after_it_was_dropped_gets_a_new_reference(references_server: _Server) -> None:
    async with _session(references_server.port, library="SharedLib") as session:
        first = await _result(session, "Shared Cart")
        await session.release(first)
        again = await _result(session, "Shared Cart")
        count = await _result(session, "Count Shared Items", _ref(again))
        error = await _error_of(session.run_keyword("Count Shared Items", [_ref(first)]))

    assert again[REF_KEY] != first[REF_KEY]
    assert count == 0
    assert error.code == -32602


async def test_a_release_waits_for_the_call_that_came_before_it(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart")
        # The runner is busy while the call with the reference and then its release arrive.
        waiting = asyncio.ensure_future(session.run_keyword("Wait A Moment", [1.0]))
        await asyncio.sleep(0.1)
        counting = asyncio.ensure_future(session.run_keyword("Count Items", [_ref(cart)]))
        await asyncio.sleep(0.1)
        await session.release(cart)
        await waiting
        counted = await counting
        error = await _error_of(session.run_keyword("Count Items", [_ref(cart)]))

    assert counted.error is None
    assert counted.result == 0
    assert error.code == -32602


async def test_an_unknown_reference_is_refused_before_the_keyword_runs(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        error = await _error_of(session.run_keyword("Count Items", [{REF_KEY: "unknown"}]))

    assert error.code == -32602
    assert error.message == "Argument 'cart' refers to no object that this session holds."


async def test_a_reference_of_another_session_is_refused(references_server: _Server) -> None:
    async with (
        _session(references_server.port, library="ReferencesLib") as owner,
        _session(references_server.port, library="ReferencesLib") as other,
    ):
        cart = await _result(owner, "Open Cart")
        error = await _error_of(other.run_keyword("Count Items", [_ref(cart)]))

    assert error.code == -32602


async def test_a_dropped_reference_is_refused(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart")
        await session.release(cart)
        error = await _error_of(session.run_keyword("Count Items", [_ref(cart)]))

    assert error.code == -32602


async def test_a_library_converter_gets_the_original_object(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart", "apple")
        from_cart = await _result(session, "Cart Name From Ref", _ref(cart))
        from_name = await _result(session, "Cart Name From Ref", "pear")

    assert from_cart == "apple (the cart itself)"
    assert from_name == "pear"


# --- object requests ------------------------------------------------------------------------------------------------


def _value(result: RunKeywordResult) -> Any:
    """The value of the result of an object request that must not fail."""
    assert result.error is None, result.error
    return result.result


async def test_get_attribute_reads_the_attribute(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart", "apple")
        name = await session.get_attribute(cart, "name")

    assert _value(name) == "apple"


async def test_get_attribute_of_a_missing_name_is_an_attribute_error(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart", "apple")
        missing = await session.get_attribute(cart, "missing")

    assert missing.error is not None
    assert missing.error.type == "AttributeError"
    assert missing.error.message == "'Cart' object has no attribute 'missing'"


async def test_call_method_calls_the_method_with_its_arguments(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart", "first")
        other = await _result(session, "Open Cart", "second")
        added = await session.call_method(cart, "add_item", "apple")
        await _result(session, "Add Item", _ref(other), "pear")
        # A reference among the arguments stands for its object.
        merged = await session.call_method(cart, "merge", _ref(other))
        count = await _result(session, "Count Items", _ref(cart))
        left = await _result(session, "Count Items", _ref(other))

    assert _value(added) == 1
    assert _value(merged) == 2
    assert (count, left) == (2, 0)


async def test_operation_compares_and_gives_the_truth_value(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        label = await _result(session, "Open Label", "OK")
        cart = await _result(session, "Open Cart")
        equal = await session.operation(label, "eq", "OK")
        unequal = await session.operation(label, "eq", "NO")
        not_equal = await session.operation(label, "ne", "NO")
        truth = await session.operation(cart, "bool")
        length = await session.operation(cart, "len")

    assert (_value(equal), _value(unequal), _value(not_equal)) == (True, False, True)
    # An empty cart is false, as its length is 0.
    assert (_value(truth), _value(length)) == (False, 0)


async def test_operation_next_gives_one_item_and_ends_with_stop_iteration(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        numbers = await _result(session, "Numbers", 3)
        first = await session.operation(numbers, "next")
        produced = await _result(session, "Produced Items")
        rest = [await session.operation(numbers, "next") for _ in range(2)]
        end = await session.operation(numbers, "next")

    assert _value(first) == 1
    assert produced == [1]
    assert [_value(item) for item in rest] == [2, 3]
    assert end.error is not None
    assert end.error.type == "StopIteration"


async def test_an_object_in_a_result_is_a_reference_that_can_be_released(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart")
        lock = _value(await session.get_attribute(cart, "lock"))
        locked = await session.call_method(lock, "locked")
        # The cart holds the lock twice; a result counts once, however often the reference occurs in it.
        await session.call_method(cart, "add_item", _ref(lock))
        await session.call_method(cart, "add_item", _ref(lock))
        items = _value(await session.get_attribute(cart, "items"))
        await session.release(lock, count=2)
        error = await _error_of(session.call_method(lock, "locked"))

    assert lock["type"] == "_thread.lock"
    assert _value(locked) is False
    assert [item[REF_KEY] for item in items] == [lock[REF_KEY], lock[REF_KEY]]
    assert error.code == -32602


async def test_an_exception_of_a_method_is_the_error_of_the_result(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart", "apple")
        failed = await session.call_method(cart, "add_item", "bad item")
        name = await session.get_attribute(cart, "name")

    assert failed.error is not None
    assert (failed.error.type, failed.error.message) == ("ValueError", "bad item")
    assert failed.error.traceback is not None
    assert "raise ValueError" in failed.error.traceback
    # The session keeps working.
    assert _value(name) == "apple"


async def test_a_subclass_of_a_kept_error_goes_by_the_built_in_type(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        shelf = await _result(session, "Open Shelf")
        missing = await session.get_attribute(shelf, "missing")
        beyond = await session.operation(shelf, "getitem", 9)

    assert missing.error is not None
    assert (missing.error.type, missing.error.message) == (
        "AttributeError",
        "MissingItemError: the shelf has no missing",
    )
    assert beyond.error is not None
    assert (beyond.error.type, beyond.error.message) == ("IndexError", "list index out of range")


async def test_call_takes_named_arguments(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        greeter = await _result(session, "Open Greeter")
        greeting = await session.operation(greeter, "call", "Ada", greeting="Hi")

    assert _value(greeting) == "Hi, Ada"


async def test_named_arguments_of_another_operation_are_refused(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        recorder = await _result(session, "Open Recorder")
        error = await _error_of(session.operation(recorder, "eq", 1, other=2))
        uses = await _result(session, "Uses Of", _ref(recorder))

    assert error.code == -32602
    assert error.message == "'eq' takes no named arguments; only 'call' does."
    assert uses == []


async def test_a_slice_travels_without_pickles(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart")
        await _result(session, "Add Item", _ref(cart), "apple")
        await _result(session, "Add Item", _ref(cart), "pear")
        items = await session.operation(cart, "getitem", {"__type__": "slice", "value": [1, None, None]})

    assert _value(items) == ["pear"]


async def test_object_requests_run_in_the_runner_thread(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        before = await _result(session, "Thread Violations")
        bound = await _result(session, "Open Thread Bound")
        used = await session.call_method(bound, "use")
        thread = await session.get_attribute(bound, "thread")
        truth = await session.operation(bound, "bool")
        violations = await _result(session, "Thread Violations")

    assert _value(used) == "used"
    assert isinstance(_value(thread), int)
    assert _value(truth) is True
    assert violations == before


async def test_an_object_request_runs_after_the_call_before_it(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart", "old")
        # The runner is busy while the renaming and then the read arrive.
        waiting = asyncio.ensure_future(session.run_keyword("Wait A Moment", [0.5]))
        await asyncio.sleep(0.1)
        renaming = asyncio.ensure_future(session.run_keyword("Change Cart Name", [_ref(cart), "new"]))
        await asyncio.sleep(0.1)
        name = await session.get_attribute(cart, "name")
        await waiting
        await renaming

    assert _value(name) == "new"


@pytest.mark.parametrize(
    ("request_name", "name"),
    [
        ("get_attribute", "__class__"),
        ("get_attribute", "__dict__"),
        ("get_attribute", "_uses"),
        ("call_method", "__reduce__"),
    ],
    ids=["class", "dict", "private attribute", "private method"],
)
async def test_a_private_name_is_refused(references_server: _Server, request_name: str, name: str) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        recorder = await _result(session, "Open Recorder")
        error = await _error_of(getattr(session, request_name)(recorder, name))
        uses = await _result(session, "Uses Of", _ref(recorder))

    assert error.code == -32602
    assert error.message == f"'{name}' is no public name: object requests reach only names that do not start with '_'."
    assert uses == []


@pytest.mark.parametrize("request_name", ["get_attribute", "call_method", "operation"])
async def test_an_unknown_reference_is_refused(references_server: _Server, request_name: str) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        error = await _error_of(getattr(session, request_name)({REF_KEY: "unknown"}, "eq"))

    assert error.code == -32602
    assert error.message == "Reference 'unknown' refers to no object that this session holds."


async def test_an_unknown_operation_is_refused(references_server: _Server) -> None:
    async with _session(references_server.port, library="ReferencesLib") as session:
        recorder = await _result(session, "Open Recorder")
        error = await _error_of(session.operation(recorder, "add", 1))
        uses = await _result(session, "Uses Of", _ref(recorder))

    assert error.code == -32602
    assert error.message == "'add' is no operation of the protocol."
    assert uses == []


async def test_the_operations_of_the_server_are_those_of_the_protocol() -> None:
    from robot_jsonrpcremote_protocol import OPERATIONS
    from robot_jsonrpcremote_server._runner import OPERATIONS_OF_OBJECTS

    assert tuple(OPERATIONS_OF_OBJECTS) == OPERATIONS


@pytest.mark.parametrize(
    ("request_name", "args", "method"),
    [
        ("get_attribute", ["name"], "robot/get_attribute"),
        ("call_method", ["add_item", "apple"], "robot/call_method"),
        ("operation", ["bool"], "robot/operation"),
    ],
    ids=["get_attribute", "call_method", "operation"],
)
async def test_object_requests_are_refused_with_no_object_access(
    server_without_object_access: _Server, request_name: str, args: list[Any], method: str
) -> None:
    async with _session(server_without_object_access.port, library="ReferencesLib") as session:
        recorder = await _result(session, "Open Recorder")
        error = await _error_of(getattr(session, request_name)(recorder, *args))
        unknown = await _error_of(getattr(session, request_name)({REF_KEY: "unknown"}, *args))
        uses = await _result(session, "Uses Of", _ref(recorder))

    assert error.code == -32601
    assert error.message == f"Object access is turned off: the server was started with --no-object-access ({method})."
    # Refused before the reference is resolved.
    assert (unknown.code, unknown.message) == (error.code, error.message)
    assert uses == []


async def test_references_stay_usable_with_no_object_access(server_without_object_access: _Server) -> None:
    async with _session(server_without_object_access.port, library="ReferencesLib") as session:
        cart = await _result(session, "Open Cart", "apple")
        await _result(session, "Add Item", _ref(cart), "pear")
        count = await _result(session, "Count Items", _ref(cart))
        same = await session.run_keyword("Same Cart", [_ref(cart)])

    assert cart["type"] == "references_types.Cart"
    assert count == 1
    assert same.error is None


# --- messages of a library import ------------------------------------------------


def _logged(session: _Session) -> list[tuple[str, str]]:
    return [(params.level.value if params.level else "INFO", params.message) for params in session.log_params]


async def test_a_warning_in_the_constructor_reaches_the_importing_client(server_without_libraries: _Server) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await session.import_library("ImportWarningLib")
        # The handler of the notification ran before the answer to the import arrived.
        logged = _logged(session)

    assert ("WARN", "no configuration found") in logged


async def test_a_warning_at_the_import_of_the_module_reaches_the_importing_client(
    server_without_libraries: _Server,
) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await session.import_library("ImportWarningLib")
        logged = _logged(session)

    assert ("WARN", "ImportWarningLib: warning at the import of the module") in logged


async def test_an_error_about_a_keyword_that_robot_framework_cannot_create_reaches_the_client(
    server_without_libraries: _Server,
) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        await session.import_library("BrokenKeywordLib")
        logged = _logged(session)

    errors = [message for level, message in logged if level == "ERROR"]
    assert len(errors) == 1
    assert errors[0].startswith("Error in library 'BrokenKeywordLib': Adding keyword")


async def test_messages_of_an_import_below_warn_stay_on_the_server(server_without_libraries: _Server) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake(log_level="DEBUG")
        await session.import_library("ImportWarningLib")
        logged = _logged(session)

    assert {level for level, _ in logged} == {"WARN"}
    assert not [message for _, message in logged if message.startswith("Imported library")]


async def test_the_warning_of_an_import_that_fails_comes_before_the_error(server_without_libraries: _Server) -> None:
    async with _connection(server_without_libraries.port) as session:
        await session.handshake()
        error = await _error_of(session.import_library("FailingImportLib"))
        logged = _logged(session)

    assert "cannot start" in error.message
    assert ("WARN", "FailingImportLib: warning before the failure") in logged


async def test_only_the_importing_client_gets_the_warnings_of_an_import(
    server_with_one_execution_without_libraries: _Server,
) -> None:
    port = server_with_one_execution_without_libraries.port
    async with _session(port) as other, _connection(port) as importing:
        await importing.handshake()
        await importing.import_library("OneClientWarningLib")
        # A request of the other client after the import: a message for it would have arrived before the answer.
        await other.run_keyword("Paint", ["RED"])
        importing_logged, other_logged = _logged(importing), _logged(other)

    assert ("WARN", "OneClientWarningLib: warning in the constructor") in importing_logged
    assert not [message for _, message in other_logged if "OneClientWarningLib" in message]


# --- instances of an imported library --------------------------------------------


async def _keyword_result(session: _Session, name: str) -> Any:
    result = await session.run_keyword(name)
    assert result.error is None, result.error
    return result.result


async def test_an_import_creates_a_library_with_the_scope_test_twice(server_without_libraries: _Server) -> None:
    async with _session(server_without_libraries.port, library="CountingTestLib") as session:
        first = await _keyword_result(session, "Instance Id")
        second = await _keyword_result(session, "Instance Id")
        instances = await _keyword_result(session, "Instances")

    assert instances == 2
    assert first == second


async def test_an_import_creates_a_library_with_the_scope_suite_twice(server_without_libraries: _Server) -> None:
    async with _session(server_without_libraries.port, library="CountingSuiteLib") as session:
        instances = await _keyword_result(session, "Instances")

    assert instances == 2


async def test_an_import_creates_a_library_with_the_scope_global_once(server_without_libraries: _Server) -> None:
    async with _session(server_without_libraries.port, library="CountingGlobalLib") as session:
        instances = await _keyword_result(session, "Instances")

    assert instances == 1


async def test_the_listener_of_a_library_with_the_scope_test_hears_the_end_of_a_test(
    server_without_libraries: _Server,
) -> None:
    async with _session(server_without_libraries.port, library="CountingListenerLib") as session:
        for kind, id, name in ((ScopeKind.SUITE, "s1", "Shop"), (ScopeKind.TEST, "s1-t1", "First")):
            await session.peer.send_request_typed(
                StartScopeResult, START_SCOPE_REQUEST, StartScopeParams(kind=kind, id=id, name=name)
            )
        await session.peer.send_request_typed(
            EndScopeResult, END_SCOPE_REQUEST, EndScopeParams(kind=ScopeKind.TEST, id="s1-t1", status=ScopeStatus.PASS)
        )
        ended = await _keyword_result(session, "Ended Tests")
        instances = await _keyword_result(session, "Instances")

    assert ended == ["First"]
    assert instances == 3


async def test_a_global_library_in_one_execution_is_created_once_for_two_clients(
    server_with_one_execution_without_libraries: _Server,
) -> None:
    port = server_with_one_execution_without_libraries.port
    async with (
        _session(port, library="SharedCountingLib") as first,
        _session(port, library="SharedCountingLib") as second,
    ):
        ids = [await _keyword_result(first, "Instance Id"), await _keyword_result(second, "Instance Id")]
        instances = await _keyword_result(second, "Instances")

    assert instances == 1
    assert ids[0] == ids[1]
