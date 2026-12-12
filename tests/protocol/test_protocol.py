import asyncio
from typing import Any

import pytest
from connected_peers import connected_peers

from jsonrpcpeer import JsonRpcErrorCode, JsonRpcResponseError
from jsonrpcpeer.json_helpers import as_json, from_dict, from_json
from robot_jsonrpcremote_protocol import (
    CALL_METHOD_REQUEST,
    END_SCOPE_REQUEST,
    GET_ATTRIBUTE_REQUEST,
    OPERATION_REQUEST,
    OPERATIONS,
    RELEASE_REFERENCES_NOTIFICATION,
    SET_LOG_LEVEL_NOTIFICATION,
    START_SCOPE_REQUEST,
    AnyType,
    ArgumentKind,
    CallMethodParams,
    ClientEndpoint,
    ClientInfo,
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
    KeywordType,
    LibraryDefinition,
    LogParams,
    OperationParams,
    ReleasedReference,
    ReleaseReferencesParams,
    RobotJsonRpcErrorCode,
    RunKeywordParams,
    RunKeywordResult,
    ScopeKind,
    ScopeStatus,
    ServerCapabilities,
    ServerEndpoint,
    SetLogLevelParams,
    ShutdownParams,
    ShutdownResult,
    StartScopeParams,
    StartScopeResult,
)


def test_error_codes_of_the_protocol() -> None:
    assert {code.name: code.value for code in RobotJsonRpcErrorCode} == {
        "NOT_INITIALIZED": -32000,
        "KEYWORD_NOT_FOUND": -32001,
        "SHUTTING_DOWN": -32002,
    }


def test_argument_kind_value_lookup() -> None:
    assert ArgumentKind("VAR_NAMED") is ArgumentKind.VAR_NAMED


def test_argument_kind_from_value() -> None:
    assert ArgumentKind.from_value("POSITIONAL_ONLY") is ArgumentKind.POSITIONAL_ONLY


def test_argument_kind_from_value_invalid() -> None:
    with pytest.raises(ValueError, match="Unknown ArgumentKind"):
        ArgumentKind.from_value("nope")


def test_run_keyword_params_roundtrip_preserves_arg_order() -> None:
    data = {"library_token": "t", "name": "kw", "args": [3, 1, 1, 2], "kwargs": {"a": 1}}
    params = from_dict(data, RunKeywordParams)
    assert params.library_token == "t"
    assert params.name == "kw"
    assert params.args == [3, 1, 1, 2]
    assert params.kwargs == {"a": 1}


def test_library_definition_nested_from_dict() -> None:
    data = {
        "name": "Lib",
        "keywords": [
            {"name": "kw", "args": [{"name": "a", "type": "str", "kind": "VAR_NAMED"}]},
        ],
    }
    lib = from_dict(data, LibraryDefinition)
    assert lib.name == "Lib"
    assert lib.keywords[0].name == "kw"
    arg = lib.keywords[0].args[0]
    assert arg.name == "a"
    assert arg.type == "str"
    assert arg.kind is ArgumentKind.VAR_NAMED


NESTED_VALUES = [[{"id": 1}], {"a": [1, 2]}, [[1, 2]], [{}]]


@pytest.mark.parametrize("value", NESTED_VALUES)
def test_any_type_keeps_nested_values(value: Any) -> None:
    assert from_dict(value, AnyType) == value


@pytest.mark.parametrize("value", NESTED_VALUES)
def test_run_keyword_params_keep_nested_values(value: Any) -> None:
    data = {"library_token": "t", "name": "kw", "args": [value], "kwargs": {"a": value}}
    params = from_dict(data, RunKeywordParams)
    assert params.args == [value]
    assert params.kwargs == {"a": value}


@pytest.mark.parametrize("value", NESTED_VALUES)
def test_run_keyword_result_keeps_nested_values(value: Any) -> None:
    assert from_dict({"result": value}, RunKeywordResult).result == value


def test_any_type_keeps_a_boolean() -> None:
    assert from_dict(True, AnyType) is True


def test_initialize_params_json_roundtrip() -> None:
    params = InitializeParams(client_info=ClientInfo(name="c", version="1"))
    restored = from_json(as_json(params), InitializeParams)
    assert restored.client_info == ClientInfo(name="c", version="1")


def test_initialize_params_carry_the_log_level() -> None:
    assert from_json(as_json(InitializeParams(log_level="DEBUG")), InitializeParams).log_level == "DEBUG"
    assert from_json(as_json(InitializeParams()), InitializeParams).log_level is None


def test_server_capabilities_read_shared_execution() -> None:
    result = from_json('{"capabilities": {"support_exit": true, "shared_execution": true}}', InitializeResult)
    assert result.capabilities is not None
    assert result.capabilities.shared_execution is True
    assert as_json(ServerCapabilities(shared_execution=True)) == '{"shared_execution": true}'


def test_server_capabilities_without_shared_execution_read_none() -> None:
    # A server without the field counts as running each session apart.
    result = from_json('{"capabilities": {"support_exit": true}}', InitializeResult)
    assert result.capabilities is not None
    assert result.capabilities.shared_execution is None
    assert "shared_execution" not in as_json(ServerCapabilities(support_exit=True))


def test_server_capabilities_read_client_scopes() -> None:
    result = from_json('{"capabilities": {"support_exit": true, "client_scopes": true}}', InitializeResult)
    assert result.capabilities is not None
    assert result.capabilities.client_scopes is True
    assert as_json(ServerCapabilities(client_scopes=True)) == '{"client_scopes": true}'


def test_server_capabilities_without_client_scopes_read_none() -> None:
    # A server without the field counts as not wanting the reports of the client's scopes.
    result = from_json('{"capabilities": {"support_exit": true}}', InitializeResult)
    assert result.capabilities is not None
    assert result.capabilities.client_scopes is None
    assert "client_scopes" not in as_json(ServerCapabilities(support_exit=True))


def test_start_scope_params_read_and_write_as_json() -> None:
    test = StartScopeParams(
        kind=ScopeKind.TEST, id="s1-t1", name="Valid Login", full_name="Shop.Valid Login", tags=["smoke"]
    )
    keyword = StartScopeParams(
        kind=ScopeKind.KEYWORD,
        id="s1-t1-k1",
        name="Login",
        owner="common",
        args=["${user}"],
        assign=["${ok}="],
        type=KeywordType.SETUP,
    )

    assert from_json(as_json(test), dict) == {
        "kind": "test",
        "id": "s1-t1",
        "name": "Valid Login",
        "full_name": "Shop.Valid Login",
        "tags": ["smoke"],
    }
    assert from_json(as_json(keyword), dict) == {
        "kind": "keyword",
        "id": "s1-t1-k1",
        "name": "Login",
        "args": ["${user}"],
        "assign": ["${ok}="],
        "owner": "common",
        "type": "SETUP",
    }
    assert from_dict(from_json(as_json(keyword), dict), StartScopeParams) == keyword
    assert from_dict({"kind": "suite", "id": "s1", "name": "Shop"}, StartScopeParams).kind is ScopeKind.SUITE


def test_end_scope_params_read_and_write_as_json() -> None:
    params = EndScopeParams(kind=ScopeKind.TEST, id="s1-t1", status=ScopeStatus.FAIL, message="Login failed")

    assert from_json(as_json(params), dict) == {
        "kind": "test",
        "id": "s1-t1",
        "status": "FAIL",
        "message": "Login failed",
    }
    assert from_dict({"kind": "keyword", "id": "s1-k1", "status": "NOT RUN"}, EndScopeParams) == EndScopeParams(
        kind=ScopeKind.KEYWORD, id="s1-k1", status=ScopeStatus.NOT_RUN
    )
    assert [status.value for status in ScopeStatus] == ["PASS", "FAIL", "SKIP", "NOT RUN"]


@pytest.mark.parametrize(
    ("method", "params", "sent", "wire_name", "result_type"),
    [
        (
            "start_scope",
            StartScopeParams(kind=ScopeKind.TEST, id="s1-t1", name="Valid Login"),
            {"kind": "test", "id": "s1-t1", "name": "Valid Login"},
            "robot/start_scope",
            StartScopeResult,
        ),
        (
            "end_scope",
            EndScopeParams(kind=ScopeKind.TEST, id="s1-t1", status=ScopeStatus.PASS),
            {"kind": "test", "id": "s1-t1", "status": "PASS"},
            "robot/end_scope",
            EndScopeResult,
        ),
    ],
    ids=["start_scope", "end_scope"],
)
async def test_scope_reports_are_requests_of_the_server(
    method: str, params: Any, sent: Any, wire_name: str, result_type: type[Any]
) -> None:
    seen: list[Any] = []

    async def handler(raw: Any) -> Any:
        seen.append(raw)
        return {}

    async with connected_peers() as peers:
        peers.right.register_request_handler(wire_name, handler)
        result = await asyncio.wait_for(getattr(peers.left.remote(ServerEndpoint), method)(params), 2)

    assert (START_SCOPE_REQUEST, END_SCOPE_REQUEST) == ("robot/start_scope", "robot/end_scope")
    assert seen == [sent]
    # A request: the client gets an answer, so it knows that the server has acted on the report.
    assert isinstance(result, result_type)


def test_set_log_level_notification_roundtrip() -> None:
    assert SET_LOG_LEVEL_NOTIFICATION == "robot/set_log_level"
    assert from_json(as_json(SetLogLevelParams(log_level="TRACE")), SetLogLevelParams).log_level == "TRACE"


def test_finalize_library_params_roundtrip() -> None:
    params = from_json(as_json(FinalizeLibraryParams(token="lib_1")), FinalizeLibraryParams)
    assert params.token == "lib_1"


@pytest.mark.parametrize("cls", [FinalizeLibraryResult, ShutdownParams, ShutdownResult, ExitParams])
def test_empty_termination_payloads_roundtrip(cls: type) -> None:
    # The empty handshake payloads serialize to {} and decode back to an instance.
    assert as_json(cls()) == "{}"
    assert isinstance(from_dict({}, cls), cls)


# --- the definitions of both sides ----------------------------------------------


@pytest.mark.parametrize(
    ("method", "params", "sent", "wire_name", "answer", "result_type"),
    [
        (
            "initialize",
            InitializeParams(log_level="DEBUG"),
            {"log_level": "DEBUG"},
            "robot/initialize",
            {},
            InitializeResult,
        ),
        (
            "import_library",
            ImportLibraryParams(name="Lib"),
            {"name": "Lib"},
            "robot/import_library",
            {"token": "t", "definition": {"name": "Lib", "keywords": []}},
            ImportLibraryResult,
        ),
        (
            "run_keyword",
            RunKeywordParams(library_token="t", name="Keyword"),
            {"library_token": "t", "name": "Keyword"},
            "robot/run_keyword",
            {"result": 1},
            RunKeywordResult,
        ),
        (
            "finalize_library",
            FinalizeLibraryParams(token="t"),
            {"token": "t"},
            "robot/finalize_library",
            {},
            FinalizeLibraryResult,
        ),
        ("shutdown", ShutdownParams(), {}, "robot/shutdown", {}, ShutdownResult),
    ],
    ids=["initialize", "import_library", "run_keyword", "finalize_library", "shutdown"],
)
async def test_requests_of_the_server_definition(
    method: str, params: Any, sent: Any, wire_name: str, answer: Any, result_type: type[Any]
) -> None:
    seen: list[Any] = []

    async def handler(raw: Any) -> Any:
        seen.append(raw)
        return answer

    async with connected_peers() as peers:
        peers.right.register_request_handler(wire_name, handler)
        result = await asyncio.wait_for(getattr(peers.left.remote(ServerEndpoint), method)(params), 2)

    assert isinstance(result, result_type)
    assert seen == [sent]


@pytest.mark.parametrize(
    ("method", "params", "sent", "wire_name"),
    [
        ("initialized", InitializedParams(), {}, "robot/initialized"),
        ("set_log_level", SetLogLevelParams(log_level="DEBUG"), {"log_level": "DEBUG"}, "robot/set_log_level"),
        ("exit", ExitParams(), {}, "robot/exit"),
    ],
    ids=["initialized", "set_log_level", "exit"],
)
async def test_notifications_of_the_server_definition(method: str, params: Any, sent: Any, wire_name: str) -> None:
    seen: asyncio.Queue[Any] = asyncio.Queue()

    async def handler(raw: Any) -> None:
        await seen.put(raw)

    async with connected_peers() as peers:
        peers.right.register_notification_handler(wire_name, handler)
        await getattr(peers.left.remote(ServerEndpoint), method)(params)
        received = await asyncio.wait_for(seen.get(), 2)

    assert received == sent


async def test_release_references_is_a_notification_of_the_server() -> None:
    seen: asyncio.Queue[Any] = asyncio.Queue()

    async def handler(raw: Any) -> None:
        await seen.put(raw)

    params = ReleaseReferencesParams(references=[ReleasedReference(ref="X", count=2)])
    async with connected_peers() as peers:
        peers.right.register_notification_handler(RELEASE_REFERENCES_NOTIFICATION, handler)
        await asyncio.wait_for(peers.left.remote(ServerEndpoint).release_references(params), 2)
        received = await asyncio.wait_for(seen.get(), 2)

    assert RELEASE_REFERENCES_NOTIFICATION == "robot/release_references"
    assert received == {"references": [{"ref": "X", "count": 2}]}


def test_release_references_params_read_and_write_as_json() -> None:
    params = ReleaseReferencesParams(references=[ReleasedReference(ref="X", count=2)])

    assert from_json(as_json(params), dict) == {"references": [{"ref": "X", "count": 2}]}
    assert from_dict({"references": [{"ref": "X", "count": 1}]}, ReleaseReferencesParams) == ReleaseReferencesParams(
        references=[ReleasedReference(ref="X", count=1)]
    )


OBJECT_REQUESTS = pytest.mark.parametrize(
    ("method", "params", "sent", "wire_name"),
    [
        (
            "get_attribute",
            GetAttributeParams(ref="R", name="name"),
            {"ref": "R", "name": "name"},
            "robot/get_attribute",
        ),
        (
            "call_method",
            CallMethodParams(ref="R", name="add_item", args=["apple"], kwargs={"count": 2}),
            {"ref": "R", "name": "add_item", "args": ["apple"], "kwargs": {"count": 2}},
            "robot/call_method",
        ),
        (
            "operation",
            OperationParams(ref="R", operation="eq", args=["OK"]),
            {"ref": "R", "operation": "eq", "args": ["OK"]},
            "robot/operation",
        ),
    ],
    ids=["get_attribute", "call_method", "operation"],
)


@OBJECT_REQUESTS
async def test_object_requests_are_requests_of_the_server(method: str, params: Any, sent: Any, wire_name: str) -> None:
    seen: list[Any] = []

    async def handler(raw: Any) -> Any:
        seen.append(raw)
        return {"error": {"message": "no such attribute", "type": "AttributeError"}}

    async with connected_peers() as peers:
        peers.right.register_request_handler(wire_name, handler)
        result = await asyncio.wait_for(getattr(peers.left.remote(ServerEndpoint), method)(params), 2)

    assert (GET_ATTRIBUTE_REQUEST, CALL_METHOD_REQUEST, OPERATION_REQUEST) == (
        "robot/get_attribute",
        "robot/call_method",
        "robot/operation",
    )
    assert seen == [sent]
    # Answered with the result of a keyword call.
    assert isinstance(result, RunKeywordResult)
    assert result.error is not None
    assert (result.error.type, result.error.message) == ("AttributeError", "no such attribute")


def test_object_request_params_read_and_write_as_json() -> None:
    assert from_json(as_json(GetAttributeParams(ref="R", name="name")), dict) == {"ref": "R", "name": "name"}
    assert from_dict({"ref": "R", "name": "merge", "args": [{"__ref__": "S"}]}, CallMethodParams) == CallMethodParams(
        ref="R", name="merge", args=[{"__ref__": "S"}]
    )
    assert from_dict({"ref": "R", "operation": "next"}, OperationParams) == OperationParams(ref="R", operation="next")
    assert OPERATIONS == (
        "eq", "ne", "lt", "le", "gt", "ge", "bool", "len", "contains", "getitem", "iter", "next", "call"
    )  # fmt: skip


class _KeywordsOnly(ServerEndpoint):
    """A server that implements only what every server needs, as the example server does."""

    async def initialize(self, params: InitializeParams) -> InitializeResult:
        return InitializeResult()

    async def initialized(self, params: InitializedParams) -> None:
        pass

    async def set_log_level(self, params: SetLogLevelParams) -> None:
        pass

    async def import_library(self, params: ImportLibraryParams) -> ImportLibraryResult:
        raise NotImplementedError

    async def run_keyword(self, params: RunKeywordParams) -> RunKeywordResult:
        raise NotImplementedError

    async def finalize_library(self, params: FinalizeLibraryParams) -> FinalizeLibraryResult:
        return FinalizeLibraryResult()

    async def shutdown(self, params: ShutdownParams) -> ShutdownResult:
        return ShutdownResult()

    async def exit(self, params: ExitParams) -> None:
        pass


@OBJECT_REQUESTS
async def test_a_server_that_leaves_out_object_requests_refuses_them(
    method: str, params: Any, sent: Any, wire_name: str
) -> None:
    async with connected_peers() as peers:
        peers.right.attach_endpoint(_KeywordsOnly())
        with pytest.raises(JsonRpcResponseError) as raised:
            await asyncio.wait_for(getattr(peers.left.remote(ServerEndpoint), method)(params), 2)

    assert raised.value.code == JsonRpcErrorCode.METHOD_NOT_FOUND
    assert raised.value.message == f"This server offers no object access ({wire_name})."


async def test_log_of_the_client_definition() -> None:
    seen: asyncio.Queue[Any] = asyncio.Queue()

    async def handler(raw: Any) -> None:
        await seen.put(raw)

    async with connected_peers() as peers:
        peers.left.register_notification_handler("robot/log", handler)
        await peers.right.remote(ClientEndpoint).log(LogParams(message="from the server"))
        received = await asyncio.wait_for(seen.get(), 2)

    assert received == {"message": "from the server"}


def test_server_definition_names_a_missing_method() -> None:
    class LeavesOutRunKeyword(ServerEndpoint):
        pass

    with pytest.raises(TypeError, match="run_keyword"):
        LeavesOutRunKeyword()  # type: ignore[abstract]
