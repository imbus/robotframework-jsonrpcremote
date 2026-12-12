"""Unit tests for how the JsonRpcRemote client reports the start and end of its scopes to the server.

Robot Framework runs small suites against the fake server, each in a process of its own: before 7.4, it cannot run
async keywords in a second run in the same process.
"""

import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fake_server import RESET_CONNECTION, Delayed, FakeServer, LogFirst
from robot.api import ExecutionResult
from robot.result import Result

from robot_jsonrpcremote_protocol import (
    END_SCOPE_REQUEST,
    FINALIZE_LIBRARY_REQUEST,
    INITIALIZE_REQUEST,
    RUN_KEYWORD_REQUEST,
    START_SCOPE_REQUEST,
    LogLevel,
)

_SCOPE_REQUESTS = (START_SCOPE_REQUEST, END_SCOPE_REQUEST)


@pytest.fixture
def server() -> Iterator[FakeServer]:
    with FakeServer() as fake:
        fake.client_scopes = True
        yield fake


def _run(directory: Path, server: FakeServer, files: dict[str, str], top: str = "suite.robot") -> Result:
    """Write ``files`` to ``directory`` and run the suite ``top`` there; ``${URI}`` is the fake server's."""
    for name, content in files.items():
        path = directory / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
    output = directory / "output.xml"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "robot",
            "--output",
            str(output),
            "--report",
            "NONE",
            "--log",
            "NONE",
            "--console",
            "none",
            "--variable",
            f"URI:{server.uri}",
            str(directory / top),
        ],
        stdin=subprocess.DEVNULL,
        timeout=120,
        check=False,
    )
    return ExecutionResult(str(output))


def _reports(server: FakeServer, since: int = 0) -> list[tuple[str, str, str]]:
    """The reports from request number ``since`` on, as ``(start or end, kind, name)``; ends carry the status, too."""
    names = {params["id"]: params["name"] for params in _starts(server)}
    reports: list[tuple[str, str, str]] = []
    for method, params in zip(server.requests[since:], server.params[since:]):
        if method == START_SCOPE_REQUEST:
            reports.append(("start", params["kind"], params["name"]))
        elif method == END_SCOPE_REQUEST:
            reports.append(("end", params["kind"], f"{names.get(params['id'], params['id'])} {params['status']}"))
    return reports


def _starts(server: FakeServer) -> list[dict[str, Any]]:
    return [params for method, params in zip(server.requests, server.params) if method == START_SCOPE_REQUEST]


def _ends(server: FakeServer) -> list[dict[str, Any]]:
    return [params for method, params in zip(server.requests, server.params) if method == END_SCOPE_REQUEST]


def _suite(body: str, library_args: str = "", keywords: str = "", settings: str = "") -> str:
    return (
        f"*** Settings ***\nLibrary    JsonRpcRemote    ${{URI}}    FakeLib{library_args}\n{settings}\n"
        f"*** Test Cases ***\n{body}\n*** Keywords ***\n{keywords}\n"
    )


def test_nested_user_keywords_are_reported_in_order(tmp_path: Path, server: FakeServer) -> None:
    keywords = "Outer\n    Inner\nInner\n    Echo    hello\n"
    outcome = _run(tmp_path, server, {"suite.robot": _suite("Nested\n    Outer\n", keywords=keywords)})

    assert outcome.suite.statistics.passed == 1
    assert _reports(server) == [
        ("start", "suite", "Suite"),
        ("start", "test", "Nested"),
        ("start", "keyword", "Outer"),
        ("start", "keyword", "Inner"),
        ("end", "keyword", "Inner PASS"),
        ("end", "keyword", "Outer PASS"),
        ("end", "test", "Nested PASS"),
        ("end", "suite", "Suite PASS"),
    ]
    # The keyword runs in the scopes it is called in.
    calls = [method for method in server.requests if method in (*_SCOPE_REQUESTS, RUN_KEYWORD_REQUEST)]
    assert calls == [START_SCOPE_REQUEST] * 4 + [RUN_KEYWORD_REQUEST] + [END_SCOPE_REQUEST] * 4


def test_calls_in_a_loop_are_reported_with_their_own_ids(tmp_path: Path, server: FakeServer) -> None:
    body = "Loop\n    FOR    ${i}    IN RANGE    2\n        Step    ${i}\n    END\n"
    _run(tmp_path, server, {"suite.robot": _suite(body, keywords="Step\n    [Arguments]    ${i}\n    No Operation\n")})

    steps = [params for params in _starts(server) if params["name"] == "Step"]
    assert len(steps) == 2
    assert steps[0]["id"] != steps[1]["id"]
    assert [params["id"] for params in _ends(server)][:2] == [steps[0]["id"], steps[1]["id"]]


def test_library_keywords_and_control_structures_are_not_reported(tmp_path: Path, server: FakeServer) -> None:
    body = "Library Keywords\n    FOR    ${i}    IN RANGE    2\n        Log    ${i}\n    END\n    Echo    hello\n"
    _run(tmp_path, server, {"suite.robot": _suite(body)})

    assert _reports(server) == [
        ("start", "suite", "Suite"),
        ("start", "test", "Library Keywords"),
        ("end", "test", "Library Keywords PASS"),
        ("end", "suite", "Suite PASS"),
    ]


def test_the_end_of_a_failed_test_carries_its_status_and_message(tmp_path: Path, server: FakeServer) -> None:
    _run(tmp_path, server, {"suite.robot": _suite("Failing\n    Fail    boom\n")})

    end = next(params for params in _ends(server) if params["kind"] == "test")
    assert (end["status"], end["message"]) == ("FAIL", "boom")
    assert end["start_time"] <= end["end_time"]


def test_a_start_carries_the_tags_the_arguments_the_assignment_the_owner_and_the_type(
    tmp_path: Path, server: FakeServer
) -> None:
    body = (
        "Valid Login\n    [Documentation]    Logs in.\n    [Tags]    smoke\n    [Setup]    Login    ${user}\n"
        "    ${ok}=    Login    ${user}\n"
    )
    resource = "*** Keywords ***\nLogin\n    [Arguments]    ${name}\n    RETURN    ${True}\n"
    files = {
        "shop.robot": _suite(body, settings="Resource    common.resource\n*** Variables ***\n${user}    admin\n"),
        "common.resource": resource,
    }
    _run(tmp_path, server, files, "shop.robot")

    suite, test, setup, call = _starts(server)
    assert suite == {
        "kind": "suite",
        "id": "s1",
        "name": "Shop",
        "full_name": "Shop",
        "source": str(tmp_path / "shop.robot"),
    }
    assert test == {
        "kind": "test",
        "id": "s1-t1",
        "name": "Valid Login",
        "full_name": "Shop.Valid Login",
        "doc": "Logs in.",
        "tags": ["smoke"],
        "source": str(tmp_path / "shop.robot"),
        "lineno": 8,
    }
    assert setup == {
        "kind": "keyword",
        "id": "s1-t1-k1",
        "name": "Login",
        "full_name": "common.Login",
        "source": str(tmp_path / "shop.robot"),
        "lineno": 11,
        "args": ["${user}"],
        "assign": [],
        "owner": "common",
        "type": "SETUP",
    }
    assert (call["args"], call["assign"], call["type"], call["lineno"]) == (["${user}"], ["${ok}="], "KEYWORD", 12)


def test_messages_that_arrive_with_a_report_are_written_after_it(tmp_path: Path, server: FakeServer) -> None:
    # The first end is that of the test.
    server.script(END_SCOPE_REQUEST, LogFirst(("cleanup failed",), level=LogLevel.ERROR))

    outcome = _run(tmp_path, server, {"suite.robot": _suite("Cleaned Up\n    No Operation\n")})

    assert [(message.level, message.message) for message in outcome.errors.messages] == [("ERROR", "cleanup failed")]
    assert outcome.suite.statistics.passed == 1


def test_the_client_waits_for_the_answer_to_a_report(tmp_path: Path, server: FakeServer) -> None:
    # The first end is that of the test First.
    server.script(END_SCOPE_REQUEST, Delayed(1.0))

    _run(tmp_path, server, {"suite.robot": _suite("First\n    No Operation\nSecond\n    No Operation\n")})

    end_of_first = server.requests.index(END_SCOPE_REQUEST)
    start_of_second = next(
        index
        for index, (method, params) in enumerate(zip(server.requests, server.params))
        if method == START_SCOPE_REQUEST and params["name"] == "Second"
    )
    assert server.arrivals[start_of_second] - server.arrivals[end_of_first] >= 1.0


def test_nothing_is_reported_to_a_server_that_does_not_offer_it(tmp_path: Path, server: FakeServer) -> None:
    server.client_scopes = None

    outcome = _run(tmp_path, server, {"suite.robot": _suite("Plain\n    Outer\n", keywords="Outer\n    Echo    x\n")})

    assert outcome.suite.statistics.passed == 1
    assert RUN_KEYWORD_REQUEST in server.requests
    assert not set(server.requests) & set(_SCOPE_REQUESTS)


def test_nothing_is_reported_with_rpc_client_scopes_off(tmp_path: Path, server: FakeServer) -> None:
    files = {"suite.robot": _suite("Plain\n    Outer\n", "    rpc_client_scopes=False", "Outer\n    Echo    x\n")}

    outcome = _run(tmp_path, server, files)

    assert outcome.suite.statistics.passed == 1
    assert RUN_KEYWORD_REQUEST in server.requests
    assert not set(server.requests) & set(_SCOPE_REQUESTS)


def test_the_end_is_reported_before_rpc_scope_test_ends_the_session(tmp_path: Path, server: FakeServer) -> None:
    _run(tmp_path, server, {"suite.robot": _suite("Only\n    Echo    x\n", "    rpc_scope=TEST")})

    end_of_test = next(
        index
        for index, (method, params) in enumerate(zip(server.requests, server.params))
        if method == END_SCOPE_REQUEST and params["kind"] == "test"
    )
    assert server.params[end_of_test]["status"] == "PASS"
    assert end_of_test < server.requests.index(FINALIZE_LIBRARY_REQUEST)


def test_the_end_of_a_suite_is_reported_before_rpc_scope_suite_ends_the_session(
    tmp_path: Path, server: FakeServer
) -> None:
    _run(tmp_path, server, {"suite.robot": _suite("Only\n    Echo    x\n", "    rpc_scope=SUITE")})

    end_of_suite = next(
        index
        for index, (method, params) in enumerate(zip(server.requests, server.params))
        if method == END_SCOPE_REQUEST and params["kind"] == "suite"
    )
    assert end_of_suite < server.requests.index(FINALIZE_LIBRARY_REQUEST)


def test_a_library_imported_in_an_inner_suite_reports_the_outer_suites_first(
    tmp_path: Path, server: FakeServer
) -> None:
    _run(tmp_path / "root", server, {"middle/inner.robot": _suite("Inside\n    Echo    x\n")}, ".")

    assert _reports(server)[:4] == [
        ("start", "suite", "Root"),
        ("start", "suite", "Middle"),
        ("start", "suite", "Inner"),
        ("start", "test", "Inside"),
    ]


def test_the_suites_around_the_library_end_and_start_as_the_run_goes_on(tmp_path: Path, server: FakeServer) -> None:
    # The listener of the library gets no events of the suites that do not import it.
    files = {
        "a/child.robot": _suite("First\n    Echo    x\n", "    rpc_scope=GLOBAL"),
        "b/sibling.robot": _suite("Second\n    Echo    y\n", "    rpc_scope=GLOBAL"),
    }
    _run(tmp_path / "root", server, files, ".")

    assert _reports(server) == [
        ("start", "suite", "Root"),
        ("start", "suite", "A"),
        ("start", "suite", "Child"),
        ("start", "test", "First"),
        ("end", "test", "First PASS"),
        ("end", "suite", "Child PASS"),
        ("end", "suite", "A PASS"),
        ("start", "suite", "B"),
        ("start", "suite", "Sibling"),
        ("start", "test", "Second"),
        ("end", "test", "Second PASS"),
        ("end", "suite", "Sibling PASS"),
        ("end", "suite", "B PASS"),
        ("end", "suite", "Root PASS"),
    ]


def test_a_new_session_after_a_reconnect_learns_the_running_scopes(tmp_path: Path, server: FakeServer) -> None:
    server.script(RUN_KEYWORD_REQUEST, RESET_CONNECTION)
    body = "First\n    Prepare\n"
    keywords = "Prepare\n    Run Keyword And Expect Error    *    Echo    lost\n    Echo    again\n"
    files = {"suite.robot": _suite(body, "    rpc_connect_retry_timeout=5s", keywords)}

    outcome = _run(tmp_path, server, files)

    assert outcome.suite.statistics.passed == 1
    second_session = len(server.requests) - server.requests[::-1].index(INITIALIZE_REQUEST) - 1
    assert _reports(server, second_session)[:3] == [
        ("start", "suite", "Suite"),
        ("start", "test", "First"),
        ("start", "keyword", "Prepare"),
    ]
    starts_then_call = [
        method for method in server.requests[second_session:] if method in (START_SCOPE_REQUEST, RUN_KEYWORD_REQUEST)
    ]
    assert starts_then_call[:4] == [START_SCOPE_REQUEST] * 3 + [RUN_KEYWORD_REQUEST]
