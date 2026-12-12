# robotframework-jsonrpcremote-protocol

This package defines the **JSON-RPC 2.0** protocol between the client library `JsonRpcRemote` ([robotframework-jsonrpcremote](https://pypi.org/project/robotframework-jsonrpcremote/)) and the server ([robotframework-jsonrpcremote-server](https://pypi.org/project/robotframework-jsonrpcremote-server/)): the method names and, as Python dataclasses, the parameters and results of every message. Both use it as the source of truth, and so can a server of your own.

> **Status: pre-alpha.** The project is under active development: interfaces can still change, and more features are coming. See [Status and roadmap](https://imbus.github.io/robotframework-jsonrpcremote/roadmap/).

**Specification:** the [protocol page](https://imbus.github.io/robotframework-jsonrpcremote/reference/protocol/) of the documentation describes every message and field, with a hand-written example server.

## Summary

*   **Framing:** each message is a `Content-Length` header, an empty line and the JSON content, as in the Language Server Protocol.
*   **Methods:**

    | Method                     | Type         | Sent by |
    | :------------------------- | :----------- | :------ |
    | `robot/initialize`         | request      | client  |
    | `robot/initialized`        | notification | client  |
    | `robot/import_library`     | request      | client  |
    | `robot/run_keyword`        | request      | client  |
    | `robot/set_log_level`      | notification | client  |
    | `robot/release_references` | notification | client  |
    | `robot/get_attribute`      | request      | client  |
    | `robot/call_method`        | request      | client  |
    | `robot/operation`          | request      | client  |
    | `robot/start_scope`        | request      | client  |
    | `robot/end_scope`          | request      | client  |
    | `robot/log`                | notification | server  |
    | `robot/finalize_library`   | request      | client  |
    | `robot/shutdown`           | request      | client  |
    | `robot/exit`               | notification | client  |

    `robot/trace` is defined but not used yet.
*   **Flow:** the client initializes the connection, imports one library and gets a token and the library definition, runs keywords with the token while the server sends log messages, and finally finalizes the library, shuts down and exits. An object that cannot travel as a value stays on the server as a reference, which the client uses with the object requests and releases when the suite no longer reaches it. To a server that offers it, the client reports the start and the end of its suites, tests and user keywords.
*   **Values:** keyword arguments, return values and argument defaults are JSON values; the protocol is language-agnostic by design. A value of a class travels in a JSON form of its own where the keyword declares its type, and otherwise names its type in the key `__type__`. Between Python peers that agree on it in `robot/initialize`, a value that JSON cannot hold travels as a pickle.

## Usage

End users do not use this package directly; it is a dependency of the client and the server.

A server in Python can use it to implement the protocol. `ServerEndpoint` states what a client calls, and `ClientEndpoint` what a server calls, each with the name and the types of every message. The package depends on [`jsonrpcpeer`](https://pypi.org/project/jsonrpcpeer/) for that.

```python
from jsonrpcpeer import JsonRpcPeer
from robot_jsonrpcremote_protocol import ClientEndpoint, LogParams, RunKeywordParams, RunKeywordResult, ServerEndpoint


class MyServer(ServerEndpoint):
    async def run_keyword(self, params: RunKeywordParams) -> RunKeywordResult:
        await self.remote(ClientEndpoint).log(LogParams(message=f"Running {params.name}"))
        return RunKeywordResult(result="done")

    # And the other abstract methods of ServerEndpoint: creating an object fails if one is missing. The object
    # requests and the reports of the client's scopes have defaults, for a server that offers neither.


peer = JsonRpcPeer(reader, writer)
peer.attach_endpoint(MyServer())
await peer.run()
```

The [example server](https://github.com/imbus/robotframework-jsonrpcremote/tree/main/examples/simple-robot-jsonrpcserver) is a complete one.
