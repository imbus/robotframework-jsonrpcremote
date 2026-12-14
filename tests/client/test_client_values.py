"""The client's side of the value format: the agreement on pickles, and how arguments and return values travel."""

import asyncio
import collections.abc
import concurrent.futures
import copy
import dataclasses
import gc
import io
import os
import pickle
import subprocess
import sys
import threading
import typing
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fake_server import NEVER_ANSWER, Delayed, FakeServer, LogFirst, wait_until
from robot.errors import RemoteError
from robot.utils import DotDict
from value_types import Color, Point, Widget

from jsonrpcpeer import JsonRpcErrorCode, JsonRpcResponseError
from JsonRpcRemote import JsonRpcRemote, RemoteObject, _RemoteObjects
from robot_jsonrpcremote_protocol import (
    CALL_METHOD_REQUEST,
    FINALIZE_LIBRARY_REQUEST,
    GET_ATTRIBUTE_REQUEST,
    IMPORT_LIBRARY_REQUEST,
    INITIALIZE_REQUEST,
    OPERATION_REQUEST,
    PICKLED_KEY,
    REF_KEY,
    RELEASE_REFERENCES_NOTIFICATION,
    RUN_KEYWORD_REQUEST,
    TYPE_KEY,
    ArgumentDefinition,
    ArgumentKind,
    ImportLibraryResult,
    KeywordDefinition,
    LibraryDefinition,
    RunKeywordError,
    RunKeywordResult,
)

# Unpickling it would import a module that does not exist.
_PICKLE_OF_A_MISSING_MODULE = {PICKLED_KEY: b"cmodule_that_does_not_exist\nThing\n.".hex()}


@pytest.fixture
def server() -> Iterator[FakeServer]:
    with FakeServer() as fake:
        yield fake


@pytest.fixture
def connect(server: FakeServer) -> Iterator[Any]:
    clients: list[JsonRpcRemote] = []

    def connect(**options: Any) -> JsonRpcRemote:
        client = JsonRpcRemote(server.uri, "FakeLib", **{"rpc_timeout": 5, **options})
        clients.append(client)
        return client

    yield connect
    for client in clients:
        client._stop_session()


def _call(remote: JsonRpcRemote, *args: Any) -> Any:
    """Run the fake library's ``Echo`` keyword the way Robot Framework calls it."""
    return asyncio.run(remote.run_keyword("Echo", list(args), {}))


def _define(server: FakeServer, *args: tuple[Any, ...], return_type: str | None = None) -> None:
    """Let the fake server define the keyword ``Echo`` with these arguments: names, type texts and kinds."""
    arguments = [
        ArgumentDefinition(name=arg[0], type=arg[1], kind=arg[2] if len(arg) > 2 else ArgumentKind.POSITIONAL_OR_NAMED)
        for arg in args
    ]
    keyword = KeywordDefinition(name="Echo", args=arguments, return_type=return_type)
    definition = LibraryDefinition(name="FakeLib", keywords=[keyword])
    server.script(IMPORT_LIBRARY_REQUEST, ImportLibraryResult(token="t", definition=definition))


def _params_of(server: FakeServer, method: str) -> list[Any]:
    return [params for request, params in zip(server.requests, server.params) if request == method]


# --- the agreement --------------------------------------------------------------------------------------------------


def test_the_client_states_the_highest_pickle_protocol(server: FakeServer, connect: Any) -> None:
    connect()

    [initialize] = _params_of(server, INITIALIZE_REQUEST)
    assert initialize["capabilities"]["pickle_protocol"] == pickle.HIGHEST_PROTOCOL


def test_rpc_pickles_false_states_no_pickle_protocol(server: FakeServer, connect: Any) -> None:
    connect(rpc_pickles=False)

    [initialize] = _params_of(server, INITIALIZE_REQUEST)
    assert initialize["capabilities"].get("pickle_protocol") is None


def test_rpc_pickles_is_not_forwarded(server: FakeServer, connect: Any) -> None:
    connect(rpc_pickles=False, greeting="hi")

    [import_library] = _params_of(server, IMPORT_LIBRARY_REQUEST)
    assert import_library["kw_args"] == {"greeting": "hi"}


# --- arguments and return values ------------------------------------------------------------------------------------


def test_lists_and_dicts_reach_the_server_as_plain_json(server: FakeServer, connect: Any) -> None:
    remote = connect()

    _call(remote, [1, 2])
    _call(remote, DotDict(a=1))

    assert [params["args"] for params in _params_of(server, RUN_KEYWORD_REQUEST)] == [[[1, 2]], [{"a": 1}]]


def test_a_tuple_is_pickled_when_pickles_are_agreed(server: FakeServer, connect: Any) -> None:
    remote = connect()

    _call(remote, (1, 2))

    [run] = _params_of(server, RUN_KEYWORD_REQUEST)
    assert set(run["args"][0]) == {PICKLED_KEY}


def test_an_argument_that_needs_a_pickle_fails_before_it_is_sent(server: FakeServer, connect: Any) -> None:
    server.pickle_protocol = None
    remote = connect()

    with pytest.raises(TypeError) as error:
        _call(remote, Widget("w"))

    assert str(error.value) == (
        "Argument 'message' of type 'value_types.Widget' cannot be sent: it is not JSON, "
        "and the server reads no pickles."
    )
    assert _params_of(server, RUN_KEYWORD_REQUEST) == []


def test_with_rpc_pickles_false_the_failure_names_the_option(connect: Any) -> None:
    remote = connect(rpc_pickles=False)

    with pytest.raises(TypeError, match=r"and rpc_pickles is off\.$"):
        _call(remote, Widget("w"))


def test_a_pickle_from_the_server_without_the_agreement_fails(server: FakeServer, connect: Any) -> None:
    remote = connect(rpc_pickles=False)
    server.script(RUN_KEYWORD_REQUEST, RunKeywordResult(result=_PICKLE_OF_A_MISSING_MODULE))

    # A TypeError, not the ModuleNotFoundError of unpickling it.
    with pytest.raises(TypeError, match=r"^The server sent the return value as a pickle, but rpc_pickles is off\.$"):
        _call(remote, "x")


def test_a_typed_value_without_a_declared_type_comes_back_as_its_class(server: FakeServer, connect: Any) -> None:
    remote = connect()
    server.script(RUN_KEYWORD_REQUEST, RunKeywordResult(result={TYPE_KEY: "value_types.Point", "x": 1, "y": 2}))

    assert _call(remote, "x") == Point(1, 2)


# --- declared types ------------------------------------------------------------------------------------------------


def test_get_keyword_types_gives_the_installed_classes(server: FakeServer, connect: Any) -> None:
    _define(server, ("color", "value_types.Color"), ("at", "list[value_types.Point] | None"))

    types = connect().get_keyword_types("Echo")

    assert types == {"color": Color, "at": list[Point] | None}


def test_a_type_that_does_not_resolve_stays_a_text(server: FakeServer, connect: Any) -> None:
    _define(server, ("at", "notinstalled.Point"), ("points", "list[notinstalled.Point]"))

    types = connect().get_keyword_types("Echo")

    assert types == {"at": "notinstalled.Point", "points": "list[notinstalled.Point]"}


def test_get_keyword_types_gives_callables_with_their_parameter_lists(server: FakeServer, connect: Any) -> None:
    _define(
        server,
        ("check", "collections.abc.Callable[[int, str], bool]"),
        ("make", "collections.abc.Callable[[], value_types.Point] | None"),
        ("pick", "collections.abc.Callable[[list[dict[str, int]]], list[dict[str, int]]] | None"),
        ("any_args", "collections.abc.Callable[..., int]"),
    )

    types = connect().get_keyword_types("Echo")

    assert types == {
        "check": collections.abc.Callable[[int, str], bool],
        "make": collections.abc.Callable[[], Point] | None,
        "pick": collections.abc.Callable[[list[dict[str, int]]], list[dict[str, int]]] | None,
        "any_args": collections.abc.Callable[..., int],
    }


def test_a_callable_with_a_parameter_that_does_not_resolve_stays_a_text(server: FakeServer, connect: Any) -> None:
    _define(server, ("check", "collections.abc.Callable[[notinstalled.Point], bool]"))

    types = connect().get_keyword_types("Echo")

    assert types == {"check": "collections.abc.Callable[[notinstalled.Point], bool]"}


def test_an_enum_converted_by_robot_framework_reaches_the_server_as_its_name(
    server: FakeServer, tmp_path: Path
) -> None:
    # Robot Framework converts `red` on the client, since the client gives it the class of the declared type.
    _define(server, ("message", "value_types.Color"))
    suite = tmp_path / "enum.robot"
    suite.write_text(
        "*** Settings ***\n"
        f"Library    JsonRpcRemote    {server.uri}    FakeLib\n\n"
        "*** Test Cases ***\nColor By Its Value\n    Echo    red\n",
        encoding="utf-8",
    )

    run = subprocess.run(
        [sys.executable, "-m", "robot", "--output", "NONE", "--report", "NONE", "--log", "NONE", str(suite)],
        env={
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(Path(__file__).parent.parent), os.environ.get("PYTHONPATH", "")]),
        },
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert run.returncode == 0, run.stdout + run.stderr
    assert [params["args"] for params in _params_of(server, RUN_KEYWORD_REQUEST)] == [["RED"]]


def test_a_declared_return_value_becomes_its_class(server: FakeServer, connect: Any) -> None:
    server.pickle_protocol = None
    _define(server, ("message", ""), return_type="value_types.Point")
    remote = connect()
    server.script(RUN_KEYWORD_REQUEST, RunKeywordResult(result={"x": 1, "y": 2}))

    assert _call(remote, "x") == Point(1, 2)


def test_a_declared_enum_argument_goes_as_its_name_with_pickles(server: FakeServer, connect: Any) -> None:
    _define(server, ("message", "value_types.Color"))
    remote = connect()

    _call(remote, Color.RED)

    [run] = _params_of(server, RUN_KEYWORD_REQUEST)
    assert run["args"] == ["RED"]


def test_a_return_value_of_a_class_that_is_not_installed_fails(server: FakeServer, connect: Any) -> None:
    remote = connect()
    server.script(RUN_KEYWORD_REQUEST, RunKeywordResult(result={TYPE_KEY: "notinstalled.Point", "x": 1}))

    with pytest.raises(ValueError, match=r"^Return value '") as error:
        _call(remote, "x")

    assert str(error.value).endswith(
        "' (dictionary) cannot be converted to notinstalled.Point: "
        "it cannot be imported: No module named 'notinstalled'"
    )


def test_a_return_value_that_does_not_fit_its_type_fails(server: FakeServer, connect: Any) -> None:
    _define(server, ("message", ""), return_type="value_types.Point")
    remote = connect()
    server.script(RUN_KEYWORD_REQUEST, RunKeywordResult(result={"x": 1}))

    with pytest.raises(ValueError, match=r"^Return value ") as error:
        _call(remote, "x")

    assert str(error.value) == (
        "Return value '{'x': 1}' (dictionary) cannot be converted to value_types.Point: missing field 'y'"
    )


def test_a_declared_return_value_of_a_class_that_is_not_installed_fails(server: FakeServer, connect: Any) -> None:
    _define(server, ("message", ""), return_type="notinstalled.Point")
    remote = connect()
    server.script(RUN_KEYWORD_REQUEST, RunKeywordResult(result={"x": 1, "y": 2}))

    with pytest.raises(ValueError, match=r"^Return value ") as error:
        _call(remote, "x")

    assert str(error.value) == (
        "Return value '{'x': 1, 'y': 2}' (dictionary) cannot be converted to notinstalled.Point: "
        "it cannot be imported: No module named 'notinstalled'"
    )


@pytest.mark.parametrize(
    ("return_type", "result"), [("list[notinstalled.Point]", []), ("notinstalled.Point | None", None)]
)
def test_a_return_value_that_needs_nothing_of_a_missing_class_comes_back(
    server: FakeServer, connect: Any, return_type: str, result: Any
) -> None:
    _define(server, ("message", ""), return_type=return_type)
    remote = connect()
    server.script(RUN_KEYWORD_REQUEST, RunKeywordResult(result=result))

    assert _call(remote, "x") == result


def test_named_arguments_travel_by_their_declared_types(server: FakeServer, connect: Any) -> None:
    # With pickles agreed: without its declared type, the Point would go as a pickle.
    _define(server, ("at", "value_types.Point"), ("color", "value_types.Color", ArgumentKind.NAMED_ONLY))
    remote = connect()

    asyncio.run(remote.run_keyword("Echo", [], {"at": Point(1, 2), "color": Color.RED}))

    [run] = _params_of(server, RUN_KEYWORD_REQUEST)
    assert run["kwargs"] == {"at": {"x": 1, "y": 2}, "color": "RED"}


def test_star_args_and_star_star_kwargs_travel_by_their_declared_types(server: FakeServer, connect: Any) -> None:
    _define(
        server,
        ("label", "str"),
        ("points", "value_types.Point", ArgumentKind.VAR_POSITIONAL),
        ("colors", "value_types.Color", ArgumentKind.VAR_NAMED),
    )
    remote = connect()

    asyncio.run(remote.run_keyword("Echo", ["total", Point(1, 2), Point(3, 4)], {"first": Color.RED}))

    [run] = _params_of(server, RUN_KEYWORD_REQUEST)
    assert run["args"] == ["total", {"x": 1, "y": 2}, {"x": 3, "y": 4}]
    assert run["kwargs"] == {"first": "RED"}


# --- remote objects -------------------------------------------------------------------------------------------------


def _reference(
    text: str,
    shown: str = "<Cart with 2 items>",
    type_name: str = "value_types.Cart",
    hashed: int | None = None,
    operations: list[str] | None = None,
    methods: list[str] | None = None,
) -> dict[str, Any]:
    """A reference as the server sends it; without ``hash``, ``operations`` and ``methods`` if none are given."""
    reference: dict[str, Any] = {REF_KEY: text, "type": type_name, "repr": shown}
    if hashed is not None:
        reference["hash"] = hashed
    if operations is not None:
        reference["operations"] = operations
    if methods is not None:
        reference["methods"] = methods
    return reference


def _returns(server: FakeServer, *results: Any) -> None:
    """Let the next keyword calls return these results, as the raw JSON of ``result``."""
    server.script(RUN_KEYWORD_REQUEST, *(RunKeywordResult(result=result) for result in results))


@dataclasses.dataclass(frozen=True)
class _Kept:
    """Stands for an object that the server keeps, in a pickle that ``_pickled`` writes."""

    text: str


def _pickled(value: Any) -> dict[str, str]:
    """A pickle of ``value`` as the server sends it, with each ``_Kept`` in it as a persistent ID of its reference."""

    class Pickler(pickle.Pickler):
        def persistent_id(self, obj: Any) -> Any:
            return _reference(obj.text) if isinstance(obj, _Kept) else None

    file = io.BytesIO()
    Pickler(file, protocol=pickle.HIGHEST_PROTOCOL).dump(value)
    return {PICKLED_KEY: file.getvalue().hex()}


def _persistent_ids(data: dict[str, str]) -> list[Any]:
    found: list[Any] = []

    class Recorder(pickle.Unpickler):
        def persistent_load(self, pid: Any) -> Any:
            found.append(pid)

    Recorder(io.BytesIO(bytes.fromhex(data[PICKLED_KEY]))).load()
    return found


def _session_of(remote: JsonRpcRemote) -> Any:
    return getattr(remote, "_JsonRpcRemote__session")


def _releases(server: FakeServer) -> list[Any]:
    return _params_of(server, RELEASE_REFERENCES_NOTIFICATION)


def _released_counts(server: FakeServer) -> dict[str, int]:
    """The counts that all releases so far gave, by reference."""
    counts: dict[str, int] = {}
    for release in _releases(server):
        for released in release["references"]:
            counts[released["ref"]] = counts.get(released["ref"], 0) + released["count"]
    return counts


def test_a_reference_becomes_a_remote_object(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))

    assert type(_call(remote, "x")) is RemoteObject


def test_a_reference_for_a_declared_class_that_is_not_installed_is_no_failure(server: FakeServer, connect: Any) -> None:
    _define(server, ("message", ""), return_type="notinstalled.Cart")
    remote = connect()
    _returns(server, _reference("X", type_name="notinstalled.Cart"))

    assert type(_call(remote, "x")) is RemoteObject


def test_references_in_a_list_and_in_a_pickle_become_remote_objects(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, [_reference("X"), _reference("Y")], _pickled((_Kept("X"), 1)))

    listed = _call(remote, "x")
    pickled = _call(remote, "x")

    assert [type(item) for item in listed] == [RemoteObject, RemoteObject]
    assert pickled[0] is listed[0]
    assert pickled[1] == 1


def test_a_remote_object_shows_the_repr_from_the_server(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X", "<Cart with 2 items>"))

    cart = _call(remote, "x")

    assert str(cart) == repr(cart) == "<Cart with 2 items>"


def test_the_same_reference_gives_the_same_remote_object(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"), _reference("X"))

    first = _call(remote, "x")
    second = _call(remote, "x")

    assert first is second
    assert first == second


def test_a_copy_of_a_remote_object_is_the_object_itself(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    holder = {"cart": _call(remote, "x")}

    assert copy.copy(holder)["cart"] is holder["cart"]
    assert copy.deepcopy(holder)["cart"] is holder["cart"]


def test_pickling_a_remote_object_outside_its_session_fails(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))

    with pytest.raises(TypeError, match=r"^A remote object of 'value_types\.Cart' travels only to the keywords"):
        pickle.dumps(_call(remote, "x"))


@pytest.mark.parametrize("pickles", [True, False], ids=["pickles", "no pickles"])
def test_a_remote_object_travels_back_as_its_reference(server: FakeServer, connect: Any, pickles: bool) -> None:
    remote = connect(rpc_pickles=pickles)
    _returns(server, _reference("X"))
    cart = _call(remote, "x")

    _call(remote, cart)
    _call(remote, [cart, 1])

    sent = [run["args"] for run in _params_of(server, RUN_KEYWORD_REQUEST)[1:]]
    assert sent == [[{REF_KEY: "X"}], [[{REF_KEY: "X"}, 1]]]


def test_a_remote_object_inside_a_pickled_argument_is_a_persistent_id(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    cart = _call(remote, "x")

    _call(remote, (cart, 1))

    [_, run] = _params_of(server, RUN_KEYWORD_REQUEST)
    assert set(run["args"][0]) == {PICKLED_KEY}
    assert _persistent_ids(run["args"][0]) == [{REF_KEY: "X"}]


def test_a_remote_object_of_an_ended_session_fails_before_it_is_sent(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    cart = _call(remote, "x")
    remote._stop_session()

    with pytest.raises(TypeError) as error:
        _call(remote, [cart])

    assert str(error.value) == (
        "Argument 'message' holds a remote object of 'value_types.Cart' that belongs to a session that has ended."
    )
    assert len(_params_of(server, RUN_KEYWORD_REQUEST)) == 1


def test_a_remote_object_of_another_import_fails_before_it_is_sent(server: FakeServer, connect: Any) -> None:
    first, second = connect(), connect()
    _returns(server, _reference("X"))
    cart = _call(first, "x")

    with pytest.raises(TypeError) as error:
        _call(second, cart)

    assert str(error.value) == (
        "Argument 'message' holds a remote object of 'value_types.Cart' that belongs to another import of "
        "JsonRpcRemote."
    )
    assert len(_params_of(server, RUN_KEYWORD_REQUEST)) == 1


# --- releasing remote objects ---------------------------------------------------------------------------------------


def test_a_collected_remote_object_is_released_without_another_call(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    held = [_call(remote, "x")]

    held.clear()
    gc.collect()

    wait_until(lambda: _releases(server) == [{"references": [{"ref": "X", "count": 1}]}])


@pytest.mark.parametrize("flush_runs", [True, False], ids=["flush runs", "flush has not run"])
def test_a_pending_release_goes_out_before_the_next_request(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch, flush_runs: bool
) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    held = [_call(remote, "x")]
    gc.collect()
    if not flush_runs:
        monkeypatch.setattr(_RemoteObjects, "_start_flush", lambda self: None)

    held.clear()
    gc.collect()
    _call(remote, "next")

    order = [method for method in server.requests if method in (RELEASE_REFERENCES_NOTIFICATION, RUN_KEYWORD_REQUEST)]
    assert order == [RUN_KEYWORD_REQUEST, RELEASE_REFERENCES_NOTIFICATION, RUN_KEYWORD_REQUEST]


def test_a_remote_object_collected_in_another_thread_is_released(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    callback_threads: list[threading.Thread] = []
    released = _RemoteObjects._released

    def released_and_seen(self: _RemoteObjects, text: str, count: list[int]) -> None:
        callback_threads.append(threading.current_thread())
        released(self, text, count)

    monkeypatch.setattr(_RemoteObjects, "_released", released_and_seen)
    remote = connect()
    _returns(server, _reference("X"))

    def hold_and_drop() -> None:
        # One thread makes the remote object and drops it, and so runs its callback on every build. On a
        # free-threaded one, a thread that drops the last reference to an object that another thread made leaves
        # the freeing, and the callback, to that thread.
        held = [_call(remote, "x")]
        gc.collect()
        held.clear()

    thread = threading.Thread(target=hold_and_drop)
    thread.start()
    thread.join(5)

    assert callback_threads == [thread]

    wait_until(lambda: _releases(server) == [{"references": [{"ref": "X", "count": 1}]}])


def test_the_release_counts_each_result_once(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"), _reference("X"), [_reference("Y"), _reference("Y")])
    held = [_call(remote, "x"), _call(remote, "x"), _call(remote, "x")]

    held.clear()
    gc.collect()

    wait_until(lambda: _released_counts(server) == {"X": 2, "Y": 1})


def test_releases_that_are_pending_together_go_in_one_notification(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"), _reference("Y"), _reference("Z"))
    held = [_call(remote, "x"), _call(remote, "x"), _call(remote, "x")]
    gc.collect()
    busy, done = threading.Event(), threading.Event()

    def keep_the_loop_busy() -> None:
        busy.set()
        done.wait(5)

    _session_of(remote).loop.call_soon_threadsafe(keep_the_loop_busy)
    assert busy.wait(5)
    held.clear()
    gc.collect()
    done.set()
    # A call after the releases: every notification that was sent before it has arrived.
    _call(remote, "next")

    [release] = _releases(server)
    assert sorted(item["ref"] for item in release["references"]) == ["X", "Y", "Z"]


def test_a_remote_object_that_is_still_held_is_not_released(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    cart = _call(remote, "x")

    gc.collect()
    _call(remote, "next")

    assert _releases(server) == []
    assert str(cart) == "<Cart with 2 items>"


def test_a_reference_that_arrives_again_after_its_release_starts_a_new_count(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"), _reference("X"))
    held = [_call(remote, "x")]
    held.clear()
    gc.collect()
    wait_until(lambda: len(_releases(server)) == 1)

    held.append(_call(remote, "x"))
    held.clear()
    gc.collect()

    wait_until(lambda: len(_releases(server)) == 2)
    assert _releases(server) == [{"references": [{"ref": "X", "count": 1}]}] * 2


def test_no_release_is_sent_for_an_ended_session(server: FakeServer, connect: Any) -> None:
    # The session ends while the connection is still open: the server does not answer finalize_library.
    remote = connect(rpc_timeout=1)
    _returns(server, _reference("X"))
    held = [_call(remote, "x")]
    gc.collect()
    server.script(FINALIZE_LIBRARY_REQUEST, NEVER_ANSWER)
    stopping = threading.Thread(target=remote._stop_session)
    stopping.start()
    wait_until(lambda: FINALIZE_LIBRARY_REQUEST in server.requests)

    held.clear()
    gc.collect()
    stopping.join(10)

    assert not stopping.is_alive()
    assert _releases(server) == []


def test_a_new_remote_object_while_the_old_one_is_collected_keeps_its_own_count(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    dying, go_on = threading.Event(), threading.Event()
    released = _RemoteObjects._released

    def released_later(self: _RemoteObjects, text: str, count: list[int]) -> None:
        dying.set()
        go_on.wait(5)
        released(self, text, count)

    monkeypatch.setattr(_RemoteObjects, "_released", released_later)
    remote = connect()
    _returns(server, _reference("X"), _reference("X"))

    def hold_and_drop() -> None:
        # One thread makes the old remote object and drops it, and so runs its callback on every build. On a
        # free-threaded one, a thread that drops the last reference to an object that another thread made leaves
        # the freeing, and the callback, to that thread.
        held = [_call(remote, "x")]
        gc.collect()
        held.clear()

    # The callback of the old remote object runs in another thread, while a result with the same text is decoded.
    collecting = threading.Thread(target=hold_and_drop)
    collecting.start()
    assert dying.wait(5)
    new = _call(remote, "x")
    go_on.set()
    collecting.join(5)

    wait_until(lambda: len(_releases(server)) == 1)
    assert _releases(server) == [{"references": [{"ref": "X", "count": 1}]}]
    _call(remote, new)
    assert _params_of(server, RUN_KEYWORD_REQUEST)[-1]["args"] == [{REF_KEY: "X"}]


def test_a_callback_in_the_thread_that_holds_the_lock_does_not_deadlock(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    remote = connect()
    _returns(server, _reference("A"), _reference("B"))
    held = [_call(remote, "x")]
    gc.collect()
    made = RemoteObject.__init__

    def make(self: RemoteObject, *args: Any) -> None:
        # The remote object for A dies here, while the client decodes B.
        held.clear()
        made(self, *args)

    monkeypatch.setattr(RemoteObject, "__init__", make)
    results: list[Any] = []
    decoding = threading.Thread(target=lambda: results.append(_call(remote, "x")), daemon=True)
    decoding.start()
    decoding.join(5)

    assert not decoding.is_alive(), "the client deadlocked"
    wait_until(lambda: _releases(server) == [{"references": [{"ref": "A", "count": 1}]}])


def test_during_a_run_a_type_that_accepts_text_also_accepts_a_remote_object(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    _define(
        server,
        ("name", "str"),
        ("cart", "str | value_types.Point"),
        ("names", "list[str]"),
        ("count", "int"),
        ("missing", "str | notinstalled.Cart"),
    )
    remote = connect()
    # As if Robot Framework were running.
    monkeypatch.setattr("JsonRpcRemote._robot_log_level", lambda: "INFO")

    types = remote.get_keyword_types("Echo")

    assert types is not None
    assert types["name"] == str | RemoteObject
    assert types["cart"] == str | Point | RemoteObject
    assert types["names"] == list[str | RemoteObject]
    assert types["count"] is int
    assert RemoteObject in typing.get_args(types["missing"])


def test_outside_a_run_the_types_are_those_of_the_server(server: FakeServer, connect: Any) -> None:
    _define(server, ("name", "str"), ("cart", "str | value_types.Point"), ("missing", "str | notinstalled.Cart"))

    types = connect().get_keyword_types("Echo")

    assert types == {"name": str, "cart": str | Point, "missing": "str | notinstalled.Cart"}


# --- attributes and methods of remote objects -----------------------------------------------------------------------


def _answers(server: FakeServer, method: str, *values: Any) -> None:
    """Let the next requests ``method`` answer with these values; an exception becomes the error of the result."""
    results = [
        RunKeywordResult(error=RunKeywordError(message=str(value), type=type(value).__name__))
        if isinstance(value, BaseException)
        else RunKeywordResult(result=value)
        for value in values
    ]
    server.script(method, *results)


def _object_requests(server: FakeServer) -> list[tuple[str, Any]]:
    """The object requests, with their params, in the order in which they arrived."""
    return [
        (method, params)
        for method, params in zip(server.requests, server.params)
        if method in (GET_ATTRIBUTE_REQUEST, CALL_METHOD_REQUEST, OPERATION_REQUEST)
    ]


def _remote(server: FakeServer, connect: Any, **reference: Any) -> Any:
    """A remote object of a new session for the reference ``X`` with the fields ``reference``."""
    remote = connect()
    _returns(server, _reference("X", **reference))
    return _call(remote, "x")


def test_reading_an_attribute_asks_the_server_each_time(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect)
    _answers(server, GET_ATTRIBUTE_REQUEST, "apple", "pear")

    first = cart.name
    second = cart.name

    assert (first, second) == ("apple", "pear")
    assert _object_requests(server) == [(GET_ATTRIBUTE_REQUEST, {"ref": "X", "name": "name"})] * 2


def test_an_attribute_that_holds_an_object_gives_a_remote_object(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect)
    _answers(server, GET_ATTRIBUTE_REQUEST, _reference("Y", "<Owner>", "shop.Owner"))

    owner = cart.owner

    assert isinstance(owner, RemoteObject)
    assert repr(owner) == "<Owner>"


def test_getting_a_method_sends_no_request_and_calling_it_sends_one(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, methods=["add_item"])
    _answers(server, CALL_METHOD_REQUEST, 3)

    add_item = cart.add_item
    requests_before_the_call = _object_requests(server)
    count = add_item("apple", quantity=2)

    assert requests_before_the_call == []
    assert count == 3
    assert _object_requests(server) == [
        (CALL_METHOD_REQUEST, {"ref": "X", "name": "add_item", "args": ["apple"], "kwargs": {"quantity": 2}})
    ]


def test_a_remote_object_as_the_argument_of_a_method_travels_as_its_reference(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X", methods=["merge"]), _reference("Y"))
    cart, other = _call(remote, "x"), _call(remote, "y")

    cart.merge(other)

    [(_, params)] = _object_requests(server)
    assert params["args"] == [{REF_KEY: "Y"}]


def test_a_private_name_fails_without_a_request(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, type_name="shop.Cart", methods=["_check"])

    with pytest.raises(AttributeError) as error:
        _ = cart._check

    assert str(error.value) == (
        "A remote object of 'shop.Cart' has no attribute '_check' here: names that start with '_' stay on the server."
    )
    assert not hasattr(cart, "__len__")
    assert _object_requests(server) == []


def test_hasattr_of_a_missing_name_is_false(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect)
    _answers(server, GET_ATTRIBUTE_REQUEST, AttributeError("'Cart' object has no attribute 'missing'"))

    assert not hasattr(cart, "missing")


@pytest.mark.parametrize(
    "error",
    [AttributeError("gone"), IndexError("out of range"), KeyError("key"), TypeError("wrong type")],
    ids=["AttributeError", "IndexError", "KeyError", "TypeError"],
)
def test_kept_errors_keep_their_types(server: FakeServer, connect: Any, error: Exception) -> None:
    cart = _remote(server, connect)
    _answers(server, GET_ATTRIBUTE_REQUEST, error)

    with pytest.raises(type(error)) as raised:
        _ = cart.name

    assert type(raised.value) is type(error)
    assert raised.value.args == (str(error),)


def test_the_traceback_of_the_server_is_a_note_of_a_kept_error(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect)
    error = RunKeywordError(message="gone", type="AttributeError", traceback="Traceback (most recent call last): ...")
    server.script(GET_ATTRIBUTE_REQUEST, RunKeywordResult(error=error))

    with pytest.raises(AttributeError) as raised:
        _ = cart.name

    assert raised.value.__notes__ == ["[remote] Traceback (most recent call last): ..."]


def test_iteration_by_index_ends_at_index_error(server: FakeServer, connect: Any) -> None:
    shelf = _remote(server, connect, operations=["getitem", "len"])
    _answers(server, OPERATION_REQUEST, "apple", "pear", IndexError("list index out of range"))

    items = [item for item in shelf]

    assert items == ["apple", "pear"]
    assert _operations(server) == [("X", "getitem", [0]), ("X", "getitem", [1]), ("X", "getitem", [2])]


def test_another_exception_names_its_type_and_message(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, methods=["add_item"])
    _answers(server, CALL_METHOD_REQUEST, ValueError("bad item"))

    with pytest.raises(RemoteError) as raised:
        cart.add_item("bad item")

    assert str(raised.value) == "ValueError: bad item"


def test_a_request_of_an_ended_session_raises_type_error_without_a_request(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X", type_name="shop.Cart", methods=["add_item"]))
    cart = _call(remote, "x")
    remote._stop_session()

    with pytest.raises(TypeError) as raised:
        _ = cart.name
    with pytest.raises(TypeError, match="belongs to a session that has ended"):
        _ = cart.add_item

    assert str(raised.value) == "A remote object of 'shop.Cart' belongs to a session that has ended."
    assert _object_requests(server) == []


def test_a_method_of_a_remote_object_does_not_travel(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X", type_name="shop.Cart", methods=["add_item"]))
    cart = _call(remote, "x")

    with pytest.raises(TypeError) as raised:
        _call(remote, cart.add_item)

    assert str(raised.value) == (
        "The method 'add_item' of a remote object of 'shop.Cart' does not travel: call it, or pass the remote object."
    )
    assert len(_params_of(server, RUN_KEYWORD_REQUEST)) == 1


def test_calling_a_remote_object_takes_named_arguments(server: FakeServer, connect: Any) -> None:
    greeter = _remote(server, connect, operations=["call"])
    _answers(server, OPERATION_REQUEST, "Hi, Ada")

    greeting = greeter("Ada", greeting="Hi")

    assert greeting == "Hi, Ada"
    [(_, params)] = _object_requests(server)
    assert params == {"ref": "X", "operation": "call", "args": ["Ada"], "kwargs": {"greeting": "Hi"}}


def test_a_slice_travels_without_pickles(server: FakeServer, connect: Any) -> None:
    remote = connect(rpc_pickles=False)
    _returns(server, _reference("X", operations=["getitem"]))
    cart = _call(remote, "x")
    _answers(server, OPERATION_REQUEST, ["pear"])

    items = cart[1:]

    assert items == ["pear"]
    assert _operations(server) == [("X", "getitem", [{TYPE_KEY: "slice", "value": [1, None, None]}])]


def test_a_request_on_the_loop_thread_raises_runtime_error(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X", type_name="shop.Cart"))
    cart = _call(remote, "x")

    async def read() -> Any:
        return cart.name

    with pytest.raises(RuntimeError) as raised:
        _session_of(remote).submit(read()).result(5)

    assert str(raised.value) == "A remote object of 'shop.Cart' cannot ask the server on the event loop of its session."
    assert _object_requests(server) == []


def test_pending_releases_go_ahead_of_an_object_request(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    remote = connect()
    _returns(server, _reference("X"), _reference("Y"))
    held = [_call(remote, "x")]
    cart = _call(remote, "y")
    gc.collect()
    monkeypatch.setattr(_RemoteObjects, "_start_flush", lambda self: None)

    held.clear()
    gc.collect()
    _ = cart.name

    order = [method for method in server.requests if method in (RELEASE_REFERENCES_NOTIFICATION, GET_ATTRIBUTE_REQUEST)]
    assert order == [RELEASE_REFERENCES_NOTIFICATION, GET_ATTRIBUTE_REQUEST]


def test_a_method_call_is_logged_without_its_arguments(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    cart = _remote(server, connect, type_name="shop.Cart", methods=["log_in"])
    logged: list[str] = []
    monkeypatch.setattr("JsonRpcRemote.logger.debug", logged.append)

    cart.log_in("secret password")

    assert logged == ["Calling the method 'log_in' of a remote object of 'shop.Cart'."]


# --- operations of remote objects -----------------------------------------------------------------------------------


def _operations(server: FakeServer) -> list[tuple[str, str, list[Any]]]:
    """The operations that the client asked for: the reference, the operation and the other operands."""
    return [
        (params["ref"], params["operation"], params.get("args", []))
        for method, params in _object_requests(server)
        if method == OPERATION_REQUEST
    ]


def test_equality_asks_the_server_except_for_the_same_reference(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"), _reference("Y"))
    first, second = _call(remote, "x"), _call(remote, "y")
    _answers(server, OPERATION_REQUEST, True, False, True)

    same = first == first
    not_same = first != first
    equal = first == second
    equal_to_text = first == "OK"
    unequal = first != second

    assert (same, not_same) == (True, False)
    assert (equal, equal_to_text, unequal) == (True, False, True)
    assert _operations(server) == [("X", "eq", [{REF_KEY: "Y"}]), ("X", "eq", ["OK"]), ("X", "ne", [{REF_KEY: "Y"}])]


def test_a_remote_object_of_another_session_is_not_equal_without_a_request(server: FakeServer, connect: Any) -> None:
    first, second = connect(), connect()
    _returns(server, _reference("X"), _reference("X"))
    mine, theirs = _call(first, "x"), _call(second, "x")

    assert not mine == theirs
    assert mine != theirs
    assert _operations(server) == []


@pytest.mark.parametrize("pickles", [True, False], ids=["pickles", "no pickles"])
def test_comparing_with_a_value_that_cannot_travel_is_by_identity(
    server: FakeServer, connect: Any, pickles: bool
) -> None:
    remote = connect(rpc_pickles=pickles)
    _returns(server, _reference("X"))
    cart = _call(remote, "x")
    # Neither JSON nor typed JSON, and pickle cannot copy a lambda.
    other = lambda: None  # noqa: E731

    assert not cart == other
    assert cart != other
    assert cart in [other, cart]
    assert _operations(server) == []


def test_two_references_that_the_server_finds_equal_have_the_same_hash(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X", hashed=7), _reference("Y", hashed=7))
    first, second = _call(remote, "x"), _call(remote, "y")
    # Once for `==`, once for the set, which compares objects with equal hashes.
    _answers(server, OPERATION_REQUEST, True, True)

    assert hash(first) == hash(second) == 7
    assert first == second
    assert len({first, second}) == 1


def test_a_remote_object_without_a_hash_is_unhashable(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, type_name="shop.Cart")

    with pytest.raises(TypeError, match=r"^A remote object of 'shop\.Cart' is unhashable"):
        hash(cart)


def test_bool_asks_the_server(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect)
    _answers(server, OPERATION_REQUEST, False, True)

    assert not cart
    assert cart
    assert _operations(server) == [("X", "bool", []), ("X", "bool", [])]


def test_a_remote_object_without_operations_is_not_iterable_or_sized(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, operations=[])

    # Type checkers see these failures, too, once they know that it is a RemoteObject.
    with pytest.raises(TypeError):
        len(cart)
    with pytest.raises(TypeError):
        iter(cart)
    assert not isinstance(cart, (collections.abc.Iterable, collections.abc.Sized))
    assert not callable(cart)
    assert type(cart) is RemoteObject
    assert _operations(server) == []


def test_len_in_getitem_and_calling_ask_the_server(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, operations=["call", "contains", "getitem", "len"])
    _answers(server, OPERATION_REQUEST, 2, True, "apple", "called")

    assert len(cart) == 2
    assert "apple" in cart
    assert cart[0] == "apple"
    assert cart("now") == "called"
    assert _operations(server) == [
        ("X", "len", []),
        ("X", "contains", ["apple"]),
        ("X", "getitem", [0]),
        ("X", "call", ["now"]),
    ]


def test_iterating_a_remote_iterable_gives_remote_objects_one_request_each(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, operations=["iter", "len"])
    iterator = _reference("I", "<iterator>", "builtins.generator", operations=["iter", "next"])
    _answers(server, OPERATION_REQUEST, iterator, _reference("A", "<A>"), _reference("B", "<B>"), StopIteration())

    items = [item for item in cart]

    assert [repr(item) for item in items] == ["<A>", "<B>"]
    assert all(isinstance(item, RemoteObject) for item in items)
    assert _operations(server) == [("X", "iter", []), ("I", "next", []), ("I", "next", []), ("I", "next", [])]


def test_taking_one_item_asks_for_one(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, operations=["iter"])
    iterator = _reference("I", "<iterator>", "builtins.generator", operations=["iter", "next"])
    _answers(server, OPERATION_REQUEST, iterator, "apple", "pear", StopIteration())

    first = next(iter(cart))

    assert first == "apple"
    assert _operations(server) == [("X", "iter", []), ("I", "next", [])]


def test_iter_of_a_remote_iterator_is_the_iterator_itself(server: FakeServer, connect: Any) -> None:
    numbers = _remote(server, connect, operations=["iter", "next"])

    assert iter(numbers) is numbers
    assert isinstance(numbers, collections.abc.Iterator)
    assert _operations(server) == []


def test_the_end_of_a_remote_iterator_raises_stop_iteration(server: FakeServer, connect: Any) -> None:
    numbers = _remote(server, connect, operations=["iter", "next"])
    _answers(server, OPERATION_REQUEST, 1, StopIteration(), StopIteration())

    assert next(numbers) == 1
    with pytest.raises(StopIteration):
        next(numbers)
    assert next(numbers, "end") == "end"


# --- references of results that the client does not decode ----------------------------------------------------------


def test_the_references_of_a_return_value_that_fails_to_decode_are_released(server: FakeServer, connect: Any) -> None:
    remote = connect(rpc_pickles=False)
    # The class of the first item is not installed on the client, so decoding never reaches the reference.
    _returns(server, [{TYPE_KEY: "notinstalled.Point", "x": 1}, _reference("Y")])

    with pytest.raises(ValueError, match=r"cannot be converted to notinstalled\.Point"):
        _call(remote, "x")

    wait_until(lambda: _released_counts(server) == {"Y": 1})


def test_the_references_of_a_cancelled_keyword_call_are_released(server: FakeServer, connect: Any) -> None:
    remote = connect()
    server.script(RUN_KEYWORD_REQUEST, Delayed(0.5, RunKeywordResult(result=_reference("Y"))))

    async def call_with_a_timeout() -> None:
        await asyncio.wait_for(remote.run_keyword("Echo", ["x"], {}), 0.1)

    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(call_with_a_timeout())

    # When the result arrives, the client releases the reference in it, which the server counted.
    wait_until(lambda: _released_counts(server) == {"Y": 1})


@pytest.mark.parametrize("arrived", [False, True], ids=["while waiting", "after the result arrived"])
def test_the_references_of_an_interrupted_object_request_are_released(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch, arrived: bool
) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    cart = _call(remote, "x")
    server.script(GET_ATTRIBUTE_REQUEST, Delayed(0.5, RunKeywordResult(result=_reference("Y"))))
    session = _session_of(remote)
    submit = session.submit

    class Interrupted(concurrent.futures.Future[Any]):
        """A call whose wait is interrupted at once, as by a timeout of Robot Framework."""

        def __init__(self, call: concurrent.futures.Future[Any]) -> None:
            super().__init__()
            self.call = call
            self.interrupted = False

        def result(self, timeout: float | None = None) -> Any:
            if self.interrupted:
                return self.call.result(timeout)
            self.interrupted = True
            # Interrupted while it waits: the request is on its way, so the server counts the result.
            wait_until(lambda: GET_ATTRIBUTE_REQUEST in server.requests)
            if arrived:
                # As a timeout on Windows, which comes only when the wait ends.
                self.call.result(5)
            raise KeyboardInterrupt

        def cancel(self) -> bool:
            return self.call.cancel()

        def cancelled(self) -> bool:
            return self.call.cancelled()

        def exception(self, timeout: float | None = None) -> BaseException | None:
            return self.call.exception(timeout)

    monkeypatch.setattr(session, "submit", lambda coro: Interrupted(submit(coro)))

    with pytest.raises(KeyboardInterrupt):
        _ = cart.name

    wait_until(lambda: _released_counts(server) == {"Y": 1})


def test_server_messages_wait_when_a_remote_object_is_used_in_another_thread(
    server: FakeServer, connect: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    cart = _remote(server, connect)
    server.script(GET_ATTRIBUTE_REQUEST, LogFirst(("from the server",), RunKeywordResult(result="apple")))
    written: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "JsonRpcRemote._write_log", lambda message, *rest: written.append((message, threading.current_thread().name))
    )

    worker = threading.Thread(target=lambda: cart.name, name="worker")
    worker.start()
    worker.join(5)
    written_in_the_worker = list(written)
    _ = cart.name

    assert written_in_the_worker == []
    assert written == [("from the server", threading.current_thread().name)]


# --- refused requests about remote objects --------------------------------------------------------------------------

_TURNED_OFF = "Object access is turned off: the server was started with --no-object-access (robot/operation)."

# Each refused request: what it sends, the operations of the reference, what the suite does, and what it tried.
_REFUSALS: list[tuple[str, list[str], Callable[[Any], object], str]] = [
    (GET_ATTRIBUTE_REQUEST, [], lambda cart: cart.name, "read the attribute 'name' of <Cart>"),
    (CALL_METHOD_REQUEST, [], lambda cart: cart.add_item("x"), "call the method 'add_item' of <Cart>"),
    (OPERATION_REQUEST, [], lambda cart: cart == "OK", "compare <Cart> with =="),
    (OPERATION_REQUEST, [], lambda cart: cart != "OK", "compare <Cart> with !="),
    (OPERATION_REQUEST, [], lambda cart: cart < "OK", "compare <Cart> with <"),
    (OPERATION_REQUEST, [], lambda cart: cart <= "OK", "compare <Cart> with <="),
    (OPERATION_REQUEST, [], lambda cart: cart > "OK", "compare <Cart> with >"),
    (OPERATION_REQUEST, [], lambda cart: cart >= "OK", "compare <Cart> with >="),
    (OPERATION_REQUEST, [], bool, "get the truth value of <Cart>"),
    (OPERATION_REQUEST, ["len"], len, "get the length of <Cart>"),
    (OPERATION_REQUEST, ["contains"], lambda cart: "x" in cart, "look for an item in <Cart>"),
    (OPERATION_REQUEST, ["getitem"], lambda cart: cart[0], "get an item of <Cart>"),
    (OPERATION_REQUEST, ["iter"], iter, "iterate over <Cart>"),
    (OPERATION_REQUEST, ["iter", "next"], next, "get the next item of <Cart>"),
    (OPERATION_REQUEST, ["call"], lambda cart: cart(), "call <Cart>"),
]


@pytest.mark.parametrize(
    ("request_method", "operations", "use", "action"),
    _REFUSALS,
    ids=["attribute", "method", "==", "!=", "<", "<=", ">", ">=", "bool", "len", "in", "[]", "iter", "next", "call"],
)
def test_a_refused_request_says_what_was_tried_and_on_which_object(
    server: FakeServer,
    connect: Any,
    request_method: str,
    operations: list[str],
    use: Callable[[Any], object],
    action: str,
) -> None:
    cart = _remote(server, connect, shown="<Cart>", operations=operations, methods=["add_item"])
    server.script(request_method, JsonRpcResponseError(JsonRpcErrorCode.METHOD_NOT_FOUND, _TURNED_OFF))

    with pytest.raises(RemoteError) as raised:
        use(cart)

    assert str(raised.value) == f"Cannot {action}: {_TURNED_OFF}"


def test_a_refused_reference_says_what_was_tried(server: FakeServer, connect: Any) -> None:
    cart = _remote(server, connect, shown="<Cart>", methods=["add_item"])
    unknown = "Reference 'X' refers to no object that this session holds."
    server.script(CALL_METHOD_REQUEST, JsonRpcResponseError(JsonRpcErrorCode.INVALID_PARAMS, unknown))

    with pytest.raises(RemoteError) as raised:
        cart.add_item("apple")

    assert str(raised.value) == f"Cannot call the method 'add_item' of <Cart>: {unknown}"
