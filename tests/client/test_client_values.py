"""The client's side of the value format: the agreement on pickles, and how arguments and return values travel."""

import asyncio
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
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fake_server import NEVER_ANSWER, FakeServer, wait_until
from robot.utils import DotDict
from value_types import Color, Point, Widget

from JsonRpcRemote import JsonRpcRemote, RemoteObject, _RemoteObjects
from robot_jsonrpcremote_protocol import (
    FINALIZE_LIBRARY_REQUEST,
    IMPORT_LIBRARY_REQUEST,
    INITIALIZE_REQUEST,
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


def _reference(text: str, shown: str = "<Cart with 2 items>", type_name: str = "value_types.Cart") -> dict[str, Any]:
    """A reference as the server sends it."""
    return {REF_KEY: text, "type": type_name, "repr": shown}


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
    assert hash(first) == hash(second)


def test_different_references_are_not_equal(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"), _reference("Y"))

    assert _call(remote, "x") != _call(remote, "x")


def test_a_copy_of_a_remote_object_is_the_object_itself(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    holder = {"cart": _call(remote, "x")}

    assert copy.copy(holder)["cart"] is holder["cart"]
    assert copy.deepcopy(holder)["cart"] is holder["cart"]


def test_reading_an_attribute_of_a_remote_object_names_the_class_and_the_server(
    server: FakeServer, connect: Any
) -> None:
    remote = connect()
    _returns(server, _reference("X", type_name="shop.Cart"))
    cart = _call(remote, "x")

    with pytest.raises(AttributeError) as error:
        _ = cart.items

    assert str(error.value) == (
        "A remote object of 'shop.Cart' has no attribute 'items' here: the object stays on the server, "
        "where only the keywords of its library use it."
    )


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


def test_a_remote_object_collected_in_another_thread_is_released(server: FakeServer, connect: Any) -> None:
    remote = connect()
    _returns(server, _reference("X"))
    held = [_call(remote, "x")]
    gc.collect()

    thread = threading.Thread(target=held.clear)
    thread.start()
    thread.join(5)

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
    held = [_call(remote, "x")]
    gc.collect()

    # The callback of the old remote object runs in another thread, while a result with the same text is decoded.
    collecting = threading.Thread(target=held.clear)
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
