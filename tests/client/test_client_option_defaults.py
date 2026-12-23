"""Unit tests for the defaults of the client options from the environment, against the fake server."""

from collections.abc import Iterator
from typing import Any

import pytest
from fake_server import FakeServer

from JsonRpcRemote import JsonRpcRemote, SessionScope
from robot_jsonrpcremote_protocol import INITIALIZE_REQUEST

# The variable of each option, with a valid value that is no built-in default.
_VARIABLES = {
    "ROBOT_JSONRPC_TIMEOUT": "15s",
    "ROBOT_JSONRPC_SCOPE": "test",
    "ROBOT_JSONRPC_CONNECT_RETRY_TIMEOUT": "1 minute",
    "ROBOT_JSONRPC_CONNECT_RETRY_INTERVAL": "2",
    "ROBOT_JSONRPC_PICKLES": "no",
    "ROBOT_JSONRPC_CLIENT_SCOPES": "off",
}


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> pytest.MonkeyPatch:
    """The environment of the test, without the variables of the client options."""
    for variable in _VARIABLES:
        monkeypatch.delenv(variable, raising=False)
    return monkeypatch


@pytest.fixture
def server() -> Iterator[FakeServer]:
    with FakeServer() as fake:
        yield fake


def _options(server: FakeServer, **options: Any) -> tuple[Any, ...]:
    """The options of an import of the fake library with ``options``, as the client resolved them."""
    remote = JsonRpcRemote(server.uri, "FakeLib", **options)
    try:
        return (
            remote._timeout,
            remote._scope,
            remote._retry_timeout,
            remote._retry_interval,
            remote._pickles,
            remote._client_scopes,
        )
    finally:
        remote._stop_session()


def test_without_variables_the_built_in_defaults_apply(server: FakeServer) -> None:
    assert _options(server) == (10.0, SessionScope.SUITE, 0.0, 1.0, True, True)


def test_each_option_takes_its_default_from_the_environment(
    server: FakeServer, environment: pytest.MonkeyPatch
) -> None:
    for variable, value in _VARIABLES.items():
        environment.setenv(variable, value)

    assert _options(server) == (15.0, SessionScope.TEST, 60.0, 2.0, False, False)


def test_an_option_of_the_import_takes_precedence_over_the_environment(
    server: FakeServer, environment: pytest.MonkeyPatch
) -> None:
    for variable, value in _VARIABLES.items():
        environment.setenv(variable, value)

    options = _options(
        server,
        rpc_timeout=5,
        rpc_scope="GLOBAL",
        rpc_connect_retry_timeout=0,
        rpc_connect_retry_interval="3s",
        rpc_pickles=True,
        rpc_client_scopes=True,
    )

    assert options == (5.0, SessionScope.GLOBAL, 0.0, 3.0, True, True)


def test_an_option_of_the_import_takes_precedence_over_an_invalid_environment(
    server: FakeServer, environment: pytest.MonkeyPatch
) -> None:
    environment.setenv("ROBOT_JSONRPC_TIMEOUT", "soon")

    assert _options(server, rpc_timeout=5)[0] == 5.0


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("true", True),
        ("YES", True),
        ("on", True),
        ("1", True),
        ("false", False),
        ("No", False),
        ("off", False),
        ("0", False),
        ("none", False),
        ("", False),
    ],
)
def test_truth_values_in_the_environment(
    server: FakeServer, environment: pytest.MonkeyPatch, text: str, value: bool
) -> None:
    environment.setenv("ROBOT_JSONRPC_PICKLES", text)

    assert _options(server)[4] is value


@pytest.mark.parametrize(("variable", "value"), [(None, True), ("no", False)])
def test_none_in_the_import_counts_as_not_given(
    server: FakeServer, environment: pytest.MonkeyPatch, variable: str | None, value: bool
) -> None:
    if variable is not None:
        environment.setenv("ROBOT_JSONRPC_PICKLES", variable)

    assert _options(server, rpc_pickles=None)[4] is value


@pytest.mark.parametrize(("number", "value"), [(0, False), (1, True), (0.0, False)])
def test_a_number_in_the_import_is_a_truth_value(server: FakeServer, number: float, value: bool) -> None:
    assert _options(server, rpc_pickles=number, rpc_client_scopes=number)[4:] == (value, value)


def test_pickles_turned_off_in_the_environment_are_not_stated_in_the_handshake(
    server: FakeServer, environment: pytest.MonkeyPatch
) -> None:
    environment.setenv("ROBOT_JSONRPC_PICKLES", "no")

    JsonRpcRemote(server.uri, "FakeLib")._stop_session()

    capabilities = server.params[server.requests.index(INITIALIZE_REQUEST)]["capabilities"]
    assert capabilities.get("pickle_protocol") is None


@pytest.mark.parametrize("variable", list(_VARIABLES))
def test_an_invalid_value_in_the_environment_fails_the_import_before_connecting(
    server: FakeServer, environment: pytest.MonkeyPatch, variable: str
) -> None:
    environment.setenv(variable, "maybe")

    with pytest.raises(ValueError, match=rf"\b{variable}\b.*'maybe'"):
        JsonRpcRemote(server.uri, "FakeLib")
    assert server.connections == []
