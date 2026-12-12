# Proposal

## Why

A caller that gives up a request cannot tell the other side today. `jsonrpcpeer` only drops a late response, so the server goes on with work that nobody waits for. This is the first step towards keyword timeouts (CLIENT-10, CLIENT-1): when the client gives up a keyword call early, the server should not start a call that has not run yet. The server's runner also has a trap that turns a cancelled command into the end of the runner. A cancelled future of a command makes `future.set_result` raise `InvalidStateError` in `_hook_loop`, and every later command is answered with `server is shutting down`. Nothing cancels a handler today, but cancellation would reach this trap (backlog PEER-1, checked in `playground/handler-spike/hook_probe.py`).

## What Changes

- **jsonrpcpeer receives cancellations:** the peer handles the notification `$/cancelRequest` with the `id` of a request, as in the base protocol of LSP. It cancels the handler of that request if it is running. A handler that ends because of that cancellation is answered with the error `-32800` (`RequestCancelled`). A handler that catches the cancellation answers as it chooses. A request whose handler is not running is not affected, and no problem is reported. Each request handler runs in a task of its own, so that a cancellation ends only its own request, also in a batch. `JsonRpcErrorCode` gets `REQUEST_CANCELLED`.
- **jsonrpcpeer sends cancellations:** when the caller of a request stops waiting before the response arrives, the peer sends `$/cancelRequest` for it. This happens when the caller's task is cancelled or when the peer's request timeout ends the wait. A new method `cancel_requests_of(task)` asks the other side to cancel the requests that a task waits for, and the task goes on waiting for their responses. This is for a caller that needs the response anyway. A request that the task sends after that is not sent.
- **The server lets a cancellation skip only work that has not started:** a keyword call or an object request whose command is still waiting for the runner is not run, and the request is answered with `-32800`. One that is already running runs to its end, and its result is the answer, as with a local keyword. A cancellation has no effect on the requests that change the state of a session: `robot/initialize`, `robot/import_library`, `robot/start_scope`, `robot/end_scope`, `robot/finalize_library` and `robot/shutdown`. They answer as if no cancellation had come.
- **The runner survives cancelled commands:** the hook loop skips a command whose future was cancelled while it waited, with `set_running_or_notify_cancel()`, and a cancellation can no longer end the loop.
- **The client sends the cancellation when it gives up a call:** when Robot Framework cancels a remote keyword, or interrupts the request of a remote object, the client asks the server to cancel the request. It still releases the references in a result that arrives later. Giving up a call does not cut the reports of the client's scopes that go ahead of the keyword request. The reports complete, and the keyword request is not sent.
- **Protocol and documentation:** the protocol page describes `$/cancelRequest`, the answer `-32800` and which requests react to it. It says that a server in another language may ignore the notification. The README of `jsonrpcpeer` describes cancellation in both directions, and the roadmap lists request cancellation as available. Keyword timeouts stay planned for the next change.

Interrupting a keyword that is running is not part of this change. The next change, keyword timeouts, runs a keyword under Robot Framework's own timeout on the server. It uses the remaining time that the client sends, as decided on 2026-12-12.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `jsonrpc-peer`: receiving and sending `$/cancelRequest`, the answer `-32800`, `cancel_requests_of`, and a request timeout that also cancels the request on the other side.
- `server`: which requests a cancellation reaches, how much of their work it skips, and that the runner skips a cancelled command and keeps running.
- `client`: the client sends the cancellation when it gives up a keyword call or an object request. It releases a late result as before, and the reports of its scopes are not cut.
- `protocol`: the protocol includes `$/cancelRequest` from the base protocol of LSP, which a server may ignore.

## Impact

- `packages/jsonrpcpeer/src/jsonrpcpeer/peer.py`: `REQUEST_CANCELLED`, the built-in handler of `$/cancelRequest`, a task for each request handler, a record of the requests that are running, the sender task of each pending request, and `cancel_requests_of`.
- `packages/server/src/robot_jsonrpcremote_server/_runner.py`: `set_running_or_notify_cancel()` in `_hook_loop`, and a wait for a command that skips it while it is queued and waits for its result once it runs.
- `packages/server/src/robot_jsonrpcremote_server/_endpoint.py`: the handlers that change the state of a session are not cancelled.
- `src/JsonRpcRemote/__init__.py`: `_Session._result_of` sends the cancellation, and the reports of the client's scopes before a keyword call are shielded.
- Tests: `tests/peer/`, `tests/server/test_runner.py`, `tests/server/test_server_end_to_end.py`, `tests/client/`.
- Documentation: `docs/src/content/docs/reference/protocol.mdx`, `docs/src/content/docs/roadmap.mdx`, `packages/jsonrpcpeer/README.md`.
- No new dependency. A server in another language keeps working: it may ignore `$/cancelRequest`, and the client handles any answer as before.
