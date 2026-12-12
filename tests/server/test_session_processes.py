"""Tests of the session processes: each client connection of a server in a process of its own."""

import asyncio
import contextlib
import os
import secrets
import signal
import socket
import subprocess
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass
from multiprocessing import Pipe, get_context
from multiprocessing.process import BaseProcess
from pathlib import Path
from typing import Any

import pytest
from server_over_pipes import TIMEOUT

from jsonrpcpeer import JsonRpcPeer, JsonRpcResponseError, open_pipe_connection
from robot_jsonrpcremote_protocol import (
    END_SCOPE_REQUEST,
    EXIT_NOTIFICATION,
    FINALIZE_LIBRARY_REQUEST,
    IMPORT_LIBRARY_REQUEST,
    INITIALIZE_REQUEST,
    INITIALIZED_NOTIFICATION,
    RUN_KEYWORD_REQUEST,
    SHUTDOWN_REQUEST,
    START_SCOPE_REQUEST,
    AnyType,
    EndScopeParams,
    EndScopeResult,
    ExitParams,
    FinalizeLibraryParams,
    FinalizeLibraryResult,
    ImportLibraryParams,
    ImportLibraryResult,
    InitializedParams,
    InitializeParams,
    InitializeResult,
    RunKeywordParams,
    RunKeywordResult,
    ScopeKind,
    ScopeStatus,
    ShutdownParams,
    ShutdownResult,
    StartScopeParams,
    StartScopeResult,
)
from robot_jsonrpcremote_server import _sessions
from robot_jsonrpcremote_server._sessions import Channel, _MainProcess, start_session, wait_for_exit
from robot_jsonrpcremote_server._settings import ServerSettings

SESSION_LIBRARY = '''
import os
import threading
import time

_module_state = {"value": "initial"}


class SessionLib:
    """Counts the calls of its instance, keeps a value in its module and sleeps."""

    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self):
        self.count = 0

    def count_calls(self):
        self.count += 1
        return self.count

    def set_module_value(self, value):
        _module_state["value"] = value

    def module_value(self):
        return _module_state["value"]

    def sleep_and_return(self, seconds):
        time.sleep(float(seconds))
        return "slept"

    def process_id(self):
        return os.getpid()

    def parent_process_id(self):
        return os.getppid()

    def start_a_thread_that_stays(self):
        threading.Thread(target=time.sleep, args=(600,), name="StayingThread").start()

    def set_test_value(self, value):
        from robot.libraries.BuiltIn import BuiltIn

        BuiltIn().set_test_variable("${value}", value)

    def test_value(self):
        from robot.libraries.BuiltIn import BuiltIn

        return BuiltIn().get_variable_value("${value}")

    def start_a_process(self):
        import multiprocessing

        process = multiprocessing.get_context("spawn").Process(target=os.getpid)
        process.start()
        process.join(30)
        return process.exitcode
'''

CLOSING_LIBRARY = """
import os

EVENTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "closing-events.txt")


class _Listener:
    ROBOT_LISTENER_API_VERSION = 3

    def close(self):
        with open(EVENTS, "a") as file:
            file.write("close\\n")


class ClosingSessionLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self):
        self.ROBOT_LIBRARY_LISTENER = _Listener()

    def ping(self):
        return "pong"
"""


async def _import(peer: JsonRpcPeer, library: str) -> str:
    """Do the handshake over ``peer`` and import ``library``; return the token of the import."""
    await asyncio.wait_for(peer.send_request_typed(InitializeResult, INITIALIZE_REQUEST, InitializeParams()), TIMEOUT)
    await peer.send_notification(INITIALIZED_NOTIFICATION, InitializedParams())
    imported = await asyncio.wait_for(
        peer.send_request_typed(ImportLibraryResult, IMPORT_LIBRARY_REQUEST, ImportLibraryParams(name=library)),
        TIMEOUT,
    )
    return imported.token


async def _call(peer: JsonRpcPeer, token: str, name: str, args: list[AnyType]) -> RunKeywordResult:
    call = RunKeywordParams(library_token=token, name=name, args=args)
    return await asyncio.wait_for(peer.send_request_typed(RunKeywordResult, RUN_KEYWORD_REQUEST, call), TIMEOUT)


async def _run_keywords(peer: JsonRpcPeer, library: str, *calls: tuple[str, list[AnyType]]) -> list[RunKeywordResult]:
    """Do the handshake over ``peer``, import ``library`` and call each keyword with its arguments."""
    token = await _import(peer, library)
    return [await _call(peer, token, name, args) for name, args in calls]


def _process_exists(pid: int) -> bool:
    """Whether the process ``pid`` still runs; ``os.kill(pid, 0)`` would end it on Windows."""
    if sys.platform == "win32":
        import ctypes

        # PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
        handle = ctypes.windll.kernel32.OpenProcess(0x1000 | 0x100000, False, pid)
        if not handle:
            return False
        try:
            # WAIT_TIMEOUT: the process has not ended.
            return bool(ctypes.windll.kernel32.WaitForSingleObject(handle, 0) == 0x102)
        finally:
            ctypes.windll.kernel32.CloseHandle(handle)
    else:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True


def _kill(pid: int) -> None:
    """End the process ``pid`` at once, if it still runs."""
    if not _process_exists(pid):
        return
    if sys.platform == "win32":
        # os.kill() ends a process with TerminateProcess() for any other signal than the console events.
        os.kill(pid, signal.SIGTERM)
    else:
        os.kill(pid, signal.SIGKILL)


def _wait_until_gone(*pids: int, timeout: float = 10) -> list[int]:
    """Wait up to ``timeout`` seconds for the processes ``pids`` to end; return those that still run."""
    deadline = time.monotonic() + timeout
    while (running := [pid for pid in pids if _process_exists(pid)]) and time.monotonic() < deadline:
        time.sleep(0.1)
    return running


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port: int = probe.getsockname()[1]
        return port


async def test_a_spawned_session_process_serves_one_client() -> None:
    session = await asyncio.wait_for(start_session(ServerSettings(libraries=("BuiltIn",))), TIMEOUT)
    peer = JsonRpcPeer(session.reader, session.writer)
    peer.start()
    try:
        joined, pid = await _run_keywords(
            peer, "BuiltIn", ("Catenate", ["a", "b"]), ("Evaluate", ["__import__('os').getpid()"])
        )
    finally:
        await peer.stop()
        exit_code = await wait_for_exit(session.process, TIMEOUT)

    assert joined.result == "a b"
    assert pid.result == session.process.pid != os.getpid()
    assert exit_code == 0


# --- a real server -----------------------------------------------------------


@dataclass
class _Server:
    mode: str
    address: str
    stderr: Path
    process: "subprocess.Popen[bytes]"

    def log(self) -> str:
        return self.stderr.read_text()

    def wait_for_log(self, text: str, timeout: float = TIMEOUT) -> None:
        deadline = time.monotonic() + timeout
        while text not in self.log():
            assert time.monotonic() < deadline, f"{text!r} is not in the log:\n{self.log()}"
            time.sleep(0.05)


@contextmanager
def _running_server(directory: Path, mode: str, *arguments: str, process_group: bool = False) -> Iterator[_Server]:
    """A server as a process of its own; ``mode`` is tcp or pipe-server; with ``process_group``, in a new one.

    The server and the test run in ``directory``: the name of the pipe is relative to it, since macOS allows only 104
    bytes for the path of a socket file, and the folders of pytest's temporary directories are long there.
    """
    (directory / "SessionLib.py").write_text(SESSION_LIBRARY)
    (directory / "ClosingSessionLib.py").write_text(CLOSING_LIBRARY)
    if mode == "tcp":
        address = str(_free_port())
        transport = ["--port", address]
    else:
        address = f"robot-session-test-{secrets.token_hex(8)}"
        transport = ["--pipe-server", address]
    stderr = directory / f"server-{secrets.token_hex(4)}.stderr"
    with stderr.open("w") as file:
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "robot_jsonrpcremote_server",
                *transport,
                "--pythonpath",
                str(directory),
                *arguments,
            ],
            cwd=directory,
            stdin=subprocess.DEVNULL,
            stderr=file,
            start_new_session=process_group,
        )
    server = _Server(mode, address, stderr, process)
    try:
        server.wait_for_log("up and running")
        with contextlib.chdir(directory):
            yield server
    finally:
        process.terminate()
        try:
            process.wait(TIMEOUT)
        except subprocess.TimeoutExpired:
            # A server that does not stop fails the test, and is not left behind.
            process.kill()
            process.wait(TIMEOUT)
            raise


@pytest.fixture(params=["tcp", "pipe-server"])
def server(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[_Server]:
    with _running_server(tmp_path, request.param) as running:
        yield running


@asynccontextmanager
async def _client(server: _Server, reset_expected: bool = False) -> AsyncIterator[JsonRpcPeer]:
    """A connection to ``server``; with ``reset_expected``, the server may reset it, as Windows does when it dies."""
    if server.mode == "tcp":
        reader, writer = await asyncio.open_connection("127.0.0.1", int(server.address))
    else:
        reader, writer = await open_pipe_connection(server.address)
    peer = JsonRpcPeer(reader, writer)
    peer.start()
    try:
        yield peer
    finally:
        if reset_expected:
            with contextlib.suppress(ConnectionError):
                await peer.stop()
        else:
            await peer.stop()


async def _session_results(server: _Server, *calls: tuple[str, list[AnyType]]) -> list[AnyType | None]:
    """Run ``calls`` in a session of its own, which ends before this returns."""
    async with _client(server) as peer:
        results = await _run_keywords(peer, "SessionLib", *calls)
    return [result.result for result in results]


async def test_two_clients_do_not_wait_for_each_other(server: _Server) -> None:
    async with _client(server) as sleeping, _client(server) as counting:
        sleeper = asyncio.ensure_future(_run_keywords(sleeping, "SessionLib", ("Sleep And Return", ["3"])))
        await asyncio.sleep(0.5)
        [count] = await _run_keywords(counting, "SessionLib", ("Count Calls", []))
        counted_while_sleeping = not sleeper.done()
        [slept] = await sleeper

    assert count.result == 1
    assert counted_while_sleeping
    assert slept.result == "slept"


async def test_each_session_has_its_own_global_library(server: _Server) -> None:
    first = await _session_results(server, ("Count Calls", []), ("Count Calls", []))
    second = await _session_results(server, ("Count Calls", []))

    assert (first, second) == ([1, 2], [1])


async def test_each_session_has_its_own_module_state(server: _Server) -> None:
    async with _client(server) as changing, _client(server) as reading:
        await _run_keywords(changing, "SessionLib", ("Set Module Value", ["changed"]))
        [value] = await _run_keywords(reading, "SessionLib", ("Module Value", []))

    assert value.result == "initial"


async def test_a_session_process_ends_when_its_client_ends_the_session(server: _Server) -> None:
    async with _client(server) as peer:
        [pid] = await _run_keywords(peer, "SessionLib", ("Process Id", []))
        await asyncio.wait_for(peer.send_request_typed(ShutdownResult, SHUTDOWN_REQUEST, ShutdownParams()), TIMEOUT)
        await peer.send_notification(EXIT_NOTIFICATION, ExitParams())
        await asyncio.wait_for(peer.completion, TIMEOUT)
    server.wait_for_log("Session 1 ended with exit code 0", timeout=10)

    assert await _session_results(server, ("Count Calls", [])) == [1]
    assert pid.result != (await _session_results(server, ("Process Id", [])))[0]


async def test_a_session_process_ends_when_its_client_disconnects(server: _Server) -> None:
    async with _client(server) as peer:
        await _run_keywords(peer, "SessionLib", ("Count Calls", []))
    server.wait_for_log("Session 1 ended with exit code 0", timeout=10)

    assert await _session_results(server, ("Count Calls", [])) == [1]


async def test_the_server_states_no_shared_execution_with_session_processes(server: _Server) -> None:
    async with _client(server) as peer:
        result = await asyncio.wait_for(
            peer.send_request_typed(InitializeResult, INITIALIZE_REQUEST, InitializeParams()), TIMEOUT
        )

    assert result.capabilities is not None
    assert result.capabilities.shared_execution is None


async def _offers_client_scopes(server: _Server) -> bool | None:
    async with _client(server) as peer:
        result = await asyncio.wait_for(
            peer.send_request_typed(InitializeResult, INITIALIZE_REQUEST, InitializeParams()), TIMEOUT
        )
    assert result.capabilities is not None
    return result.capabilities.client_scopes


async def test_a_session_process_offers_client_scopes(server: _Server) -> None:
    assert await _offers_client_scopes(server) is True


@pytest.fixture(params=["tcp", "pipe-server"])
def server_without_client_scopes(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[_Server]:
    with _running_server(tmp_path, request.param, "--no-client-scopes") as running:
        yield running


async def test_a_server_started_with_no_client_scopes_does_not_offer_them(
    server_without_client_scopes: _Server,
) -> None:
    assert await _offers_client_scopes(server_without_client_scopes) is None


async def test_the_log_names_each_session(server: _Server) -> None:
    async with _client(server) as peer:
        await _run_keywords(peer, "SessionLib", ("Count Calls", []))
        # An unknown library token: the session process logs the traceback at ERROR.
        call = RunKeywordParams(library_token="unknown", name="Count Calls")
        with pytest.raises(Exception, match="unknown"):
            await asyncio.wait_for(peer.send_request_typed(RunKeywordResult, RUN_KEYWORD_REQUEST, call), TIMEOUT)
    server.wait_for_log("Session 1 ended with exit code 0", timeout=10)

    log = server.log()
    assert "[INFO] Session 1 started for " in log
    assert "[session 1] [ERROR] " in log
    # What a session process logs about its start and stop, the main process says once per session.
    assert log.count("up and running") == 1


async def test_the_listener_of_a_global_library_is_closed_with_its_session(server: _Server, tmp_path: Path) -> None:
    async with _client(server) as peer:
        await asyncio.wait_for(
            peer.send_request_typed(InitializeResult, INITIALIZE_REQUEST, InitializeParams()), TIMEOUT
        )
        await peer.send_notification(INITIALIZED_NOTIFICATION, InitializedParams())
        imported = await asyncio.wait_for(
            peer.send_request_typed(
                ImportLibraryResult, IMPORT_LIBRARY_REQUEST, ImportLibraryParams(name="ClosingSessionLib")
            ),
            TIMEOUT,
        )
        call = RunKeywordParams(library_token=imported.token, name="Ping")
        await asyncio.wait_for(peer.send_request_typed(RunKeywordResult, RUN_KEYWORD_REQUEST, call), TIMEOUT)
        # The session ends as the client ends it.
        finalize = FinalizeLibraryParams(token=imported.token)
        await asyncio.wait_for(
            peer.send_request_typed(FinalizeLibraryResult, FINALIZE_LIBRARY_REQUEST, finalize), TIMEOUT
        )
        await asyncio.wait_for(peer.send_request_typed(ShutdownResult, SHUTDOWN_REQUEST, ShutdownParams()), TIMEOUT)
        await peer.send_notification(EXIT_NOTIFICATION, ExitParams())
        await asyncio.wait_for(peer.completion, TIMEOUT)
    server.wait_for_log("Session 1 ended with exit code 0", timeout=10)
    events = (tmp_path / "closing-events.txt").read_text().splitlines()

    assert events == ["close"]
    assert await _session_results(server, ("Count Calls", [])) == [1]


async def test_a_keyword_can_start_a_process_of_its_own(server: _Server) -> None:
    # Session processes are not daemonic: a daemonic process may not start processes with multiprocessing.
    assert await _session_results(server, ("Start A Process", [])) == [0]


async def test_a_thread_that_a_library_leaves_running_does_not_keep_the_session_process(server: _Server) -> None:
    async with _client(server) as peer:
        [pid, _] = await _run_keywords(peer, "SessionLib", ("Process Id", []), ("Start A Thread That Stays", []))
    assert isinstance(pid.result, int)
    try:
        server.wait_for_log("Session 1 ended with exit code 0", timeout=15)
    finally:
        _kill(pid.result)

    assert "[session 1] [WARNING] Threads or processes of a library keep the session process alive" in server.log()
    assert "StayingThread" in server.log()


async def test_a_session_whose_client_leaves_during_a_keyword_ends_once_the_keyword_returns(server: _Server) -> None:
    async with _client(server) as peer:
        token = await _import(peer, "SessionLib")
        sleeper = asyncio.ensure_future(_call(peer, token, "Sleep And Return", ["7"]))
        await asyncio.sleep(0.5)
    sleeper.cancel()
    server.wait_for_log("Session 1 lost its connection; its process ", timeout=10)
    server.wait_for_log("Session 1 ended with exit code 0", timeout=15)

    assert "exit code None" not in server.log()


# --- stopping -----------------------------------------------------------------

posix = pytest.mark.skipif(sys.platform == "win32", reason="SIGTERM and SIGINT of another process are POSIX signals")


@posix
async def test_sigterm_closes_every_session_and_exits(server: _Server) -> None:
    async with _client(server) as first, _client(server) as second:
        await _run_keywords(first, "SessionLib", ("Count Calls", []))
        await _run_keywords(second, "SessionLib", ("Count Calls", []))
        server.process.send_signal(signal.SIGTERM)
        closed = await asyncio.wait_for(asyncio.gather(first.completion, second.completion), TIMEOUT)
    code = server.process.wait(10)
    log = server.log()

    assert list(closed) == [True, True], log
    assert code == 0, log
    assert "Session 1 ended with exit code 0" in log
    assert "Session 2 ended with exit code 0" in log


@posix
async def test_a_running_keyword_delivers_its_result_when_the_server_stops(server: _Server) -> None:
    async with _client(server) as running, _client(server) as idle:
        await _run_keywords(idle, "SessionLib", ("Count Calls", []))
        token = await _import(running, "SessionLib")
        sleeper = asyncio.ensure_future(_call(running, token, "Sleep And Return", ["2"]))
        await asyncio.sleep(0.5)
        server.process.send_signal(signal.SIGTERM)
        slept = await sleeper
        closed = await asyncio.wait_for(asyncio.gather(running.completion, idle.completion), TIMEOUT)
    code = server.process.wait(10)

    assert slept.result == "slept"
    assert list(closed) == [True, True]
    assert code == 0, server.log()


@posix
async def test_a_request_that_arrives_after_the_stop_began_is_rejected_in_a_session_process(server: _Server) -> None:
    async with _client(server) as peer:
        token = await _import(peer, "SessionLib")
        sleeper = asyncio.ensure_future(_call(peer, token, "Sleep And Return", ["2"]))
        await asyncio.sleep(0.5)
        server.process.send_signal(signal.SIGTERM)
        # Until the session process has the stop.
        await asyncio.sleep(0.5)
        with pytest.raises(JsonRpcResponseError) as rejected:
            await _call(peer, token, "Count Calls", [])
        slept = await sleeper
    server.process.wait(10)

    assert (rejected.value.code, rejected.value.message) == (-32002, "server is shutting down")
    assert slept.result == "slept"


@posix
@pytest.mark.parametrize("mode", ["tcp", "pipe-server"])
async def test_sigint_to_the_process_group_stops_the_server_and_its_sessions(tmp_path: Path, mode: str) -> None:
    # As Ctrl+C in a terminal: the server and its session processes all get SIGINT.
    with _running_server(tmp_path, mode, process_group=True) as server:
        async with _client(server) as first, _client(server) as second:
            await _run_keywords(first, "SessionLib", ("Count Calls", []))
            await _run_keywords(second, "SessionLib", ("Count Calls", []))
            if sys.platform != "win32":
                os.killpg(server.process.pid, signal.SIGINT)
            closed = await asyncio.wait_for(asyncio.gather(first.completion, second.completion), TIMEOUT)
        code = server.process.wait(10)
    log = server.log()

    assert list(closed) == [True, True], log
    assert code == 0, log
    assert "Session 1 ended with exit code 0" in log
    assert "Session 2 ended with exit code 0" in log
    assert "Traceback" not in log


async def test_killing_the_server_ends_its_session_processes(server: _Server) -> None:
    async with _client(server, reset_expected=True) as first, _client(server, reset_expected=True) as second:
        [one, main] = await _run_keywords(first, "SessionLib", ("Process Id", []), ("Parent Process Id", []))
        [two] = await _run_keywords(second, "SessionLib", ("Process Id", []))
        assert isinstance(main.result, int)
        assert isinstance(one.result, int)
        assert isinstance(two.result, int)
        # The server process itself: on Windows, the process of the test may be the launcher of a virtual environment.
        _kill(main.result)
        still_running = await asyncio.to_thread(_wait_until_gone, one.result, two.result)

    assert still_running == []


# --- one execution for all sessions -------------------------------------------


@pytest.fixture(params=["tcp", "pipe-server"])
def server_with_one_execution(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[_Server]:
    with _running_server(tmp_path, request.param, "--no-session-processes") as running:
        yield running


async def test_a_server_with_one_execution_states_shared_execution(server_with_one_execution: _Server) -> None:
    async with _client(server_with_one_execution) as peer:
        result = await asyncio.wait_for(
            peer.send_request_typed(InitializeResult, INITIALIZE_REQUEST, InitializeParams()), TIMEOUT
        )

    assert result.capabilities is not None
    assert result.capabilities.shared_execution is True


async def test_a_server_with_one_execution_for_all_sessions_does_not_offer_client_scopes(
    server_with_one_execution: _Server,
) -> None:
    assert await _offers_client_scopes(server_with_one_execution) is None


async def test_a_report_to_a_server_that_does_not_offer_it_is_answered_without_following_it(
    server_with_one_execution: _Server,
) -> None:
    def start(kind: ScopeKind, id: str, name: str) -> Any:
        params = StartScopeParams(kind=kind, id=id, name=name)
        return asyncio.wait_for(peer.send_request_typed(StartScopeResult, START_SCOPE_REQUEST, params), TIMEOUT)

    def end(kind: ScopeKind, id: str) -> Any:
        params = EndScopeParams(kind=kind, id=id, status=ScopeStatus.PASS)
        return asyncio.wait_for(peer.send_request_typed(EndScopeResult, END_SCOPE_REQUEST, params), TIMEOUT)

    async with _client(server_with_one_execution) as peer:
        token = await _import(peer, "SessionLib")
        answers = [await start(ScopeKind.SUITE, "s1", "Shop"), await start(ScopeKind.TEST, "s1-t1", "First")]
        await _call(peer, token, "Set Test Value", ["set in First"])
        answers += [await end(ScopeKind.TEST, "s1-t1"), await start(ScopeKind.TEST, "s1-t2", "Second")]
        in_second = await _call(peer, token, "Test Value", [])

    assert [type(answer) for answer in answers] == [StartScopeResult] * 2 + [EndScopeResult, StartScopeResult]
    # As without the reports: the variable lasts until the server stops.
    assert in_second.result == "set in First"


async def test_with_one_execution_sessions_share_a_global_library(server_with_one_execution: _Server) -> None:
    first = await _session_results(server_with_one_execution, ("Count Calls", []))
    second = await _session_results(server_with_one_execution, ("Count Calls", []))

    assert (first, second) == ([1], [2])


# --- the main process with a session process that never connects ----------------


class _RecordingSpawn:
    """The spawn context of multiprocessing, which records the processes that it makes."""

    def __init__(self) -> None:
        self._spawn = get_context("spawn")
        self.processes: list[BaseProcess] = []

    def Pipe(self, duplex: bool = True) -> tuple[Channel, Channel]:  # noqa: N802 - as multiprocessing names it
        return self._spawn.Pipe(duplex)

    def Process(self, **kwargs: Any) -> BaseProcess:  # noqa: N802 - as multiprocessing names it
        process = self._spawn.Process(**kwargs)
        self.processes.append(process)
        return process


async def test_a_session_process_that_spawns_when_its_start_is_cancelled_is_killed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = asyncio.to_thread

    async def slowly_in_a_thread(function: Any, /, *args: Any, **kwargs: Any) -> Any:
        def slowly() -> Any:
            time.sleep(0.5)
            return function(*args, **kwargs)

        return await original(slowly)

    spawn = _RecordingSpawn()
    monkeypatch.setattr(_sessions, "_SPAWN", spawn)
    monkeypatch.setattr(asyncio, "to_thread", slowly_in_a_thread)
    starting = asyncio.ensure_future(start_session(ServerSettings()))
    # While the process spawns.
    await asyncio.sleep(0.2)
    starting.cancel()
    with pytest.raises(asyncio.CancelledError):
        await starting
    [process] = spawn.processes

    # It was spawned, and then killed: not left to fail to connect on its own.
    assert process.pid is not None
    assert await wait_for_exit(process, TIMEOUT) not in (None, 0, 1)


class _NeverConnects:
    """A process of a spawn context that starts nothing and has ended with exit code 3."""

    pid = 4242
    exitcode = 3

    def __init__(self, **_: object) -> None:
        pass

    def start(self) -> None:
        pass

    def kill(self) -> None:
        pass


class _ContextOfProcessesThatNeverConnect:
    Process = _NeverConnects

    @staticmethod
    def Pipe(duplex: bool = True) -> tuple[Channel, Channel]:  # noqa: N802 - as multiprocessing names it
        return Pipe(duplex)


async def _connect_when_listening(port: int) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    deadline = time.monotonic() + TIMEOUT
    while True:
        try:
            return await asyncio.open_connection("127.0.0.1", port)
        except OSError:
            if time.monotonic() > deadline:
                raise
            await asyncio.sleep(0.05)


async def test_a_session_process_that_ends_before_it_connects_closes_the_connection(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(_sessions, "_SPAWN", _ContextOfProcessesThatNeverConnect())
    port = _free_port()
    main = _MainProcess(ServerSettings(port=port))
    running = asyncio.ensure_future(main.run())
    try:
        reader, writer = await _connect_when_listening(port)
        received = await asyncio.wait_for(reader.read(), TIMEOUT)
        writer.close()
    finally:
        main._stopping.set()
        await asyncio.wait_for(running, TIMEOUT)

    assert received == b""
    assert "Session 1 for " in caplog.text
    assert "failed to start: the session process exited with code 3 before it connected" in caplog.text
