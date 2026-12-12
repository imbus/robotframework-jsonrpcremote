"""Tests of how the server follows the client's scopes, over the protocol and without the client.

A real server runs, with a session process for each connection; each test makes a connection of its own.
"""

import asyncio
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest
from fake_server import wait_until

from jsonrpcpeer import JsonRpcPeer
from robot_jsonrpcremote_protocol import (
    END_SCOPE_REQUEST,
    IMPORT_LIBRARY_REQUEST,
    INITIALIZE_REQUEST,
    INITIALIZED_NOTIFICATION,
    LOG_NOTIFICATION,
    RUN_KEYWORD_REQUEST,
    START_SCOPE_REQUEST,
    EndScopeParams,
    EndScopeResult,
    ImportLibraryParams,
    ImportLibraryResult,
    InitializedParams,
    InitializeParams,
    InitializeResult,
    KeywordType,
    LogParams,
    RunKeywordParams,
    RunKeywordResult,
    ScopeKind,
    ScopeStatus,
    StartScopeParams,
    StartScopeResult,
)

LIBRARY = '''
import gc
import threading
import time

from robot.libraries.BuiltIn import BuiltIn
from robot.running.context import EXECUTION_CONTEXTS


class _Kept:
    """Records when it is deleted, in which thread and whether the session's execution still runs."""

    def __init__(self, record, name):
        self._record = record
        self._name = name

    def __del__(self):
        running = EXECUTION_CONTEXTS.current is not None
        self._record(f"deleted {self._name} in {threading.current_thread().name}, execution running: {running}")


class _Listener:
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(self, record):
        self.record = record
        self.fail_in_end_test = False
        self.end_test_takes = 0.0

    def start_suite(self, data, result):
        self.record(f"start_suite {result.full_name} source={data.source}")

    def end_suite(self, data, result):
        self.record(f"end_suite {result.full_name} {result.status} {result.message!r}")

    def start_test(self, data, result):
        test_name = BuiltIn().get_variable_value("${TEST NAME}")
        self.record(
            f"start_test {result.full_name} tags={list(result.tags)} lineno={data.lineno} source={data.source} "
            f"TEST NAME={test_name}"
        )

    def end_test(self, data, result):
        time.sleep(self.end_test_takes)
        test_name = BuiltIn().get_variable_value("${TEST NAME}")
        self.record(f"end_test {result.full_name} {result.status} {result.message!r} TEST NAME={test_name}")
        if self.fail_in_end_test:
            raise RuntimeError("cleanup failed")

    def start_user_keyword(self, data, implementation, result):
        self.record(
            f"start_user_keyword {result.full_name} args={list(data.args)} assign={list(result.assign)} "
            f"type={result.type} lineno={data.lineno} source={data.source}"
        )

    def end_user_keyword(self, data, implementation, result):
        self.record(f"end_user_keyword {result.full_name} {result.status} {result.message!r}")


class ScopesTestLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self, events=None):
        self._events_file = events
        self.events = []
        self.ROBOT_LIBRARY_LISTENER = _Listener(self._record)

    def _record(self, text):
        self.events.append(text)
        if self._events_file:
            with open(self._events_file, "a") as file:
                file.write(text + "\\n")

    def set_variable_in_scope(self, name, value, scope):
        builtin = BuiltIn()
        variable = "${%s}" % name
        if scope == "LOCAL":
            builtin.set_local_variable(variable, value)
        elif scope == "TEST":
            builtin.set_test_variable(variable, value)
        elif scope == "SUITE":
            builtin.set_suite_variable(variable, value)
        elif scope == "SUITES":
            builtin.set_suite_variable(variable, value, "children=True")
        else:
            builtin.set_global_variable(variable, value)

    def read_variable(self, name):
        return BuiltIn().get_variable_value("${%s}" % name)

    def names(self):
        builtin = BuiltIn()
        return [builtin.get_variable_value("${SUITE NAME}"), builtin.get_variable_value("${TEST NAME}")]

    def keep_object_in_test_variable(self, name):
        BuiltIn().set_test_variable("${kept}", _Kept(self._record, name))

    def keep_object_in_global_variable(self, name):
        BuiltIn().set_global_variable("${kept_globally}", _Kept(self._record, name))

    def runner_thread(self):
        return threading.current_thread().name

    def turn_off_garbage_collector(self):
        gc.disable()

    def listener_events(self):
        return list(self.events)

    def fail_in_end_test(self):
        self.ROBOT_LIBRARY_LISTENER.fail_in_end_test = True

    def let_end_test_take(self, seconds):
        self.ROBOT_LIBRARY_LISTENER.end_test_takes = float(seconds)
'''

V2_LIBRARY = """
class ScopesV2TestLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"
    ROBOT_LISTENER_API_VERSION = 2

    def __init__(self):
        self.ROBOT_LIBRARY_LISTENER = self
        self.events = []

    def _end_test(self, name, attributes):
        self.events.append(
            {key: attributes[key] for key in ("status", "message", "longname", "tags", "originalname")} | {"name": name}
        )

    def _start_keyword(self, name, attributes):
        # Not the calls of its own keywords.
        if not attributes["libname"].startswith("ScopesV2TestLib"):
            self.events.append({key: attributes[key] for key in ("kwname", "libname", "args", "assign", "type")})

    def listener_events(self):
        return self.events
"""

# A hard limit for every wait, so that a server that never answers fails the test instead of hanging it.
TIMEOUT = 30


@pytest.fixture(scope="module")
def port(tmp_path_factory: pytest.TempPathFactory) -> Iterator[int]:
    directory: Path = tmp_path_factory.mktemp("scopes")
    (directory / "ScopesTestLib.py").write_text(LIBRARY)
    (directory / "ScopesV2TestLib.py").write_text(V2_LIBRARY)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        free_port: int = probe.getsockname()[1]
    stderr = directory / "server.stderr"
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
            ],
            cwd=directory,
            stdin=subprocess.DEVNULL,
            stderr=file,
        )
    try:
        wait_until(lambda: "up and running" in stderr.read_text(), timeout=TIMEOUT)
        yield free_port
    finally:
        process.terminate()
        process.wait(TIMEOUT)


class _Session:
    """A session of the server; records the forwarded log messages, and which requests were answered meanwhile."""

    def __init__(self, peer: JsonRpcPeer) -> None:
        self.peer = peer
        self.token = ""
        self.initialized: InitializeResult | None = None
        # ("log", level, message) and ("answered", method), in the order in which they arrived.
        self.arrivals: list[tuple[str, ...]] = []

    async def on_log(self, params: LogParams) -> None:
        self.arrivals.append(("log", params.level.value if params.level else "INFO", params.message))

    async def _request(self, result_type: type[Any], method: str, params: Any) -> Any:
        answer = await asyncio.wait_for(self.peer.send_request_typed(result_type, method, params), TIMEOUT)
        self.arrivals.append(("answered", method))
        return answer

    async def start(self, library: str = "ScopesTestLib", args: list[Any] | None = None) -> None:
        self.initialized = await self._request(InitializeResult, INITIALIZE_REQUEST, InitializeParams())
        await self.peer.send_notification(INITIALIZED_NOTIFICATION, InitializedParams())
        await self.import_library(library, args)

    async def import_library(self, library: str, args: list[Any] | None = None) -> None:
        imported = await self._request(
            ImportLibraryResult, IMPORT_LIBRARY_REQUEST, ImportLibraryParams(name=library, args=args)
        )
        self.token = imported.token

    async def run(self, name: str, *args: Any) -> Any:
        call = RunKeywordParams(library_token=self.token, name=name, args=list(args))
        result = await self._request(RunKeywordResult, RUN_KEYWORD_REQUEST, call)
        assert result.error is None, result.error
        return result.result

    async def start_scope(self, kind: ScopeKind, id: str, name: str, **fields: Any) -> StartScopeResult:
        params = StartScopeParams(kind=kind, id=id, name=name, **fields)
        result: StartScopeResult = await self._request(StartScopeResult, START_SCOPE_REQUEST, params)
        return result

    async def end_scope(
        self, kind: ScopeKind, id: str, status: ScopeStatus = ScopeStatus.PASS, **fields: Any
    ) -> EndScopeResult:
        params = EndScopeParams(kind=kind, id=id, status=status, **fields)
        result: EndScopeResult = await self._request(EndScopeResult, END_SCOPE_REQUEST, params)
        return result

    async def suite(self, id: str, name: str, **fields: Any) -> None:
        await self.start_scope(ScopeKind.SUITE, id, name, **fields)

    async def test(self, id: str, name: str, **fields: Any) -> None:
        await self.start_scope(ScopeKind.TEST, id, name, **fields)

    async def keyword(self, id: str, name: str, **fields: Any) -> None:
        await self.start_scope(ScopeKind.KEYWORD, id, name, **fields)


@asynccontextmanager
async def _session(port: int, library: str = "ScopesTestLib", args: list[Any] | None = None) -> AsyncIterator[_Session]:
    peer = JsonRpcPeer(*await asyncio.open_connection("127.0.0.1", port))
    session = _Session(peer)
    peer.register_notification_handler(LOG_NOTIFICATION, session.on_log)
    peer.start()
    try:
        await session.start(library, args)
        yield session
    finally:
        await peer.stop()


# --- variable scopes ---------------------------------------------------------


async def test_a_test_variable_ends_with_the_clients_test(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        await session.run("Set Variable In Scope", "value", "set in First", "TEST")
        in_first = await session.run("Read Variable", "value")
        await session.end_scope(ScopeKind.TEST, "s1-t1")
        await session.test("s1-t2", "Second")
        in_second = await session.run("Read Variable", "value")

    assert (in_first, in_second) == ("set in First", None)


async def test_a_local_variable_ends_with_the_clients_user_keyword(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        await session.keyword("s1-t1-k1", "Prepare")
        await session.run("Set Variable In Scope", "value", "local", "LOCAL")
        in_keyword = await session.run("Read Variable", "value")
        await session.end_scope(ScopeKind.KEYWORD, "s1-t1-k1")
        after_keyword = await session.run("Read Variable", "value")

    assert (in_keyword, after_keyword) == ("local", None)


async def test_a_suite_variable_ends_with_the_clients_suite(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Root")
        await session.suite("s1-s1", "A")
        await session.test("s1-s1-t1", "First")
        await session.run("Set Variable In Scope", "value", "set in A", "SUITE")
        await session.end_scope(ScopeKind.TEST, "s1-s1-t1")
        await session.test("s1-s1-t2", "Second")
        in_a = await session.run("Read Variable", "value")
        await session.end_scope(ScopeKind.TEST, "s1-s1-t2")
        await session.end_scope(ScopeKind.SUITE, "s1-s1")
        await session.suite("s1-s2", "B")
        await session.test("s1-s2-t1", "Third")
        in_b = await session.run("Read Variable", "value")

    assert (in_a, in_b) == ("set in A", None)


async def test_a_suites_variable_reaches_the_suites_below(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Root")
        await session.run("Set Variable In Scope", "value", "for the suites below", "SUITES")
        await session.suite("s1-s1", "Child")
        await session.test("s1-s1-t1", "First")
        in_child = await session.run("Read Variable", "value")

    assert in_child == "for the suites below"


async def test_the_server_knows_the_names_of_the_test_and_the_suite(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Root", full_name="Root")
        await session.suite("s1-s1", "Shop", full_name="Root.Shop")
        await session.test("s1-s1-t1", "Valid Login", full_name="Root.Shop.Valid Login")
        names = await session.run("Names")

    assert names == ["Root.Shop", "Valid Login"]


async def test_ending_an_outer_scope_ends_the_scopes_inside_it(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        await session.keyword("s1-t1-k1", "Outer")
        await session.keyword("s1-t1-k1-k1", "Inner")
        await session.run("Set Variable In Scope", "value", "in Inner", "TEST")
        await session.end_scope(ScopeKind.TEST, "s1-t1", ScopeStatus.FAIL, message="boom")
        after = await session.run("Read Variable", "value")
        events = await session.run("Listener Events")

    assert after is None
    assert events[-3:] == [
        "end_user_keyword Inner FAIL 'boom'",
        "end_user_keyword Outer FAIL 'boom'",
        "end_test Shop.First FAIL 'boom' TEST NAME=First",
    ]


async def test_the_end_of_an_unknown_scope_changes_nothing(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        await session.run("Set Variable In Scope", "value", "kept", "TEST")
        events_before = await session.run("Listener Events")
        await session.end_scope(ScopeKind.TEST, "s1-t9")
        value = await session.run("Read Variable", "value")
        events_after = await session.run("Listener Events")

    assert value == "kept"
    assert events_after == events_before


async def test_an_ended_scope_is_emptied_before_the_answer_in_the_runner_thread(port: int) -> None:
    async with _session(port) as session:
        await session.run("Turn Off Garbage Collector")
        runner_thread = await session.run("Runner Thread")
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        await session.run("Keep Object In Test Variable", "the object of First")
        await session.end_scope(ScopeKind.TEST, "s1-t1")
        events = await session.run("Listener Events")

    assert f"deleted the object of First in {runner_thread}, execution running: True" in events
    assert events.index("end_test Shop.First PASS '' TEST NAME=First") < events.index(
        f"deleted the object of First in {runner_thread}, execution running: True"
    )


async def test_all_scopes_end_with_the_session(port: int, tmp_path: Path) -> None:
    events_file = tmp_path / "events.txt"
    async with _session(port, args=[str(events_file)]) as session:
        await session.run("Turn Off Garbage Collector")
        runner_thread = await session.run("Runner Thread")
        await session.suite("s1", "Shop", full_name="Shop")
        await session.test("s1-t1", "First", full_name="Shop.First")
        await session.run("Keep Object In Test Variable", "the test's object")
        await session.run("Keep Object In Global Variable", "the global object")

    wait_until(lambda: events_file.exists() and "end_suite" in events_file.read_text(), timeout=TIMEOUT)
    wait_until(lambda: "the global object" in events_file.read_text(), timeout=TIMEOUT)
    events = events_file.read_text().splitlines()
    session_ended = "'The session of the client ended before this scope.'"
    assert events[2:] == [
        f"end_test Shop.First FAIL {session_ended} TEST NAME=First",
        f"deleted the test's object in {runner_thread}, execution running: True",
        f"end_suite Shop FAIL {session_ended}",
        f"deleted the global object in {runner_thread}, execution running: True",
    ]


async def test_following_the_scopes_works_on_every_supported_robot_framework_version(port: int) -> None:
    # Robot Framework's variable scopes, namespace and output are internals; the test matrix runs this on each version.
    async with _session(port) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First", tags=["smoke"])
        await session.keyword("s1-t1-k1", "Prepare", args=["${user}"], assign=["${ok}="], type=KeywordType.SETUP)
        await session.run("Set Variable In Scope", "local", "in Prepare", "LOCAL")
        await session.run("Set Variable In Scope", "test", "in First", "TEST")
        await session.run("Set Variable In Scope", "suite", "in Shop", "SUITE")
        await session.run("Set Variable In Scope", "global", "everywhere", "GLOBAL")
        await session.end_scope(ScopeKind.KEYWORD, "s1-t1-k1")
        after_keyword = [await session.run("Read Variable", name) for name in ("local", "test", "suite", "global")]
        await session.end_scope(ScopeKind.TEST, "s1-t1")
        after_test = [await session.run("Read Variable", name) for name in ("local", "test", "suite", "global")]
        await session.end_scope(ScopeKind.SUITE, "s1")
        after_suite = [await session.run("Read Variable", name) for name in ("local", "test", "suite", "global")]
        events = await session.run("Listener Events")

    assert after_keyword == [None, "in First", "in Shop", "everywhere"]
    assert after_test == [None, None, "in Shop", "everywhere"]
    assert after_suite == [None, None, None, "everywhere"]
    assert [event.split(" ")[0] for event in events] == [
        "start_suite",
        "start_test",
        "start_user_keyword",
        "end_user_keyword",
        "end_test",
        "end_suite",
    ]


# --- library listeners -------------------------------------------------------


async def test_a_listener_hears_the_end_of_a_failed_test_with_its_status_and_message(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "Valid Login")
        await session.end_scope(ScopeKind.TEST, "s1-t1", ScopeStatus.FAIL, message="boom")
        events = await session.run("Listener Events")

    assert events[-1] == "end_test Shop.Valid Login FAIL 'boom' TEST NAME=Valid Login"


async def test_a_listener_hears_a_user_keyword_with_its_arguments(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Shop", source="/suites/shop.robot")
        await session.test("s1-t1", "Valid Login")
        await session.keyword(
            "s1-t1-k1",
            "Login",
            full_name="common.Login",
            owner="common",
            args=["admin"],
            assign=["${ok}="],
            source="/suites/common.resource",
            lineno=12,
        )
        await session.end_scope(ScopeKind.KEYWORD, "s1-t1-k1")
        events = await session.run("Listener Events")

    assert events[-2:] == [
        (
            "start_user_keyword common.Login args=['admin'] assign=['${ok}'] type=KEYWORD lineno=12 "
            f"source={Path('/suites/common.resource')}"
        ),
        "end_user_keyword common.Login PASS ''",
    ]


async def test_a_listener_has_returned_before_the_end_is_answered(port: int) -> None:
    async with _session(port) as session:
        await session.run("Let End Test Take", "1")
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        started = time.monotonic()
        await session.end_scope(ScopeKind.TEST, "s1-t1")
        took = time.monotonic() - started

    assert took >= 1.0


async def test_a_listener_of_api_version_2_gets_the_attributes(port: int) -> None:
    async with _session(port, "ScopesV2TestLib") as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "Valid Login", tags=["smoke"])
        await session.keyword("s1-t1-k1", "Login", owner="common", args=["admin"], assign=["${ok}="])
        await session.end_scope(ScopeKind.KEYWORD, "s1-t1-k1")
        await session.end_scope(ScopeKind.TEST, "s1-t1", ScopeStatus.PASS)
        events = await session.run("Listener Events")

    assert events == [
        {"kwname": "Login", "libname": "common", "args": ["admin"], "assign": ["${ok}"], "type": "KEYWORD"},
        {
            "status": "PASS",
            "message": "",
            "longname": "Shop.Valid Login",
            "tags": ["smoke"],
            "originalname": "Valid Login",
            "name": "Valid Login",
        },
    ]


async def test_a_listener_hears_the_end_of_a_test_when_the_session_ends(port: int, tmp_path: Path) -> None:
    # Before the library is finalized: its listener no longer hears anything afterwards.
    events_file = tmp_path / "events.txt"
    async with _session(port, args=[str(events_file)]) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")

    wait_until(lambda: events_file.exists() and "end_suite" in events_file.read_text(), timeout=TIMEOUT)
    events = events_file.read_text().splitlines()
    assert events[2:] == [
        "end_test Shop.First FAIL 'The session of the client ended before this scope.' TEST NAME=First",
        "end_suite Shop FAIL 'The session of the client ended before this scope.'",
    ]


async def test_the_names_of_the_model_objects_match_the_client(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Root", source="/suites")
        await session.suite("s1-s1", "Shop", source="/suites/shop.robot")
        await session.test("s1-s1-t1", "Valid Login", tags=["smoke", "login"], lineno=7)
        await session.keyword("s1-s1-t1-k1", "Login", owner="common", full_name="common.Login")
        events = await session.run("Listener Events")

    assert events == [
        f"start_suite Root source={Path('/suites')}",
        f"start_suite Root.Shop source={Path('/suites/shop.robot')}",
        (
            "start_test Root.Shop.Valid Login tags=['login', 'smoke'] lineno=7 "
            f"source={Path('/suites/shop.robot')} TEST NAME=Valid Login"
        ),
        "start_user_keyword common.Login args=[] assign=[] type=KEYWORD lineno=None source=None",
    ]


async def test_a_listener_hears_nested_suites_in_order(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Root")
        await session.suite("s1-s1", "Child")
        await session.end_scope(ScopeKind.SUITE, "s1-s1")
        await session.end_scope(ScopeKind.SUITE, "s1", ScopeStatus.FAIL, message="1 test failed")
        events = await session.run("Listener Events")

    assert events == [
        "start_suite Root source=None",
        "start_suite Root.Child source=None",
        "end_suite Root.Child PASS ''",
        "end_suite Root FAIL '1 test failed'",
    ]


async def test_a_listener_hears_the_type_of_a_setup_and_a_teardown_keyword(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        await session.keyword("s1-t1-k1", "Prepare", type=KeywordType.SETUP)
        await session.end_scope(ScopeKind.KEYWORD, "s1-t1-k1")
        await session.keyword("s1-t1-k2", "Clean Up", type=KeywordType.TEARDOWN)
        await session.end_scope(ScopeKind.KEYWORD, "s1-t1-k2")
        events = await session.run("Listener Events")

    assert [event for event in events if event.startswith("start_user_keyword")] == [
        "start_user_keyword Prepare args=[] assign=[] type=SETUP lineno=None source=None",
        "start_user_keyword Clean Up args=[] assign=[] type=TEARDOWN lineno=None source=None",
    ]


async def test_a_listener_hears_the_statuses_skip_and_not_run(port: int) -> None:
    async with _session(port) as session:
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "Skipped")
        await session.end_scope(ScopeKind.TEST, "s1-t1", ScopeStatus.SKIP, message="not today")
        await session.test("s1-t2", "Second")
        await session.keyword("s1-t2-k1", "Not Run")
        await session.end_scope(ScopeKind.KEYWORD, "s1-t2-k1", ScopeStatus.NOT_RUN)
        events = await session.run("Listener Events")

    assert "end_test Shop.Skipped SKIP 'not today' TEST NAME=Skipped" in events
    assert events[-1] == "end_user_keyword Not Run NOT RUN ''"


async def test_a_listener_that_fails_does_not_fail_the_report(port: int) -> None:
    async with _session(port) as session:
        await session.run("Fail In End Test")
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        await session.end_scope(ScopeKind.TEST, "s1-t1")
        await session.test("s1-t2", "Second")
        names = await session.run("Names")

    assert names == ["Shop", "Second"]


async def test_the_failure_of_a_listener_is_sent_to_the_reporting_client(port: int) -> None:
    async with _session(port) as session:
        await session.run("Fail In End Test")
        await session.suite("s1", "Shop")
        await session.test("s1-t1", "First")
        before = len(session.arrivals)
        await session.end_scope(ScopeKind.TEST, "s1-t1")
        arrivals = session.arrivals[before:]

    assert len(arrivals) == 2
    (kind, level, message), answered = arrivals
    assert (kind, level) == ("log", "ERROR")
    assert message.startswith("Calling method 'end_test' of listener '")
    assert message.endswith("' failed: cleanup failed")
    assert answered == ("answered", END_SCOPE_REQUEST)
