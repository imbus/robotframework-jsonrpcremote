# Design

## Context

See proposal.md for the motivation and the specs for the requirements.

Where things stand in `jsonrpcpeer` (`peer.py`): `_read_message` starts a task for each message, `handle_message`, in `_inflight`. A batch is handled in one task, element after element. `process_request` awaits the handler and maps its exceptions to error responses. A `CancelledError` passes through, which today happens only when `stop()` cancels the tasks in `_inflight`. `send_request_typed` keeps the future of each request in `_pending_requests` by its `id`, and `_handle_response` pops it from there when the response arrives. A request timeout uses `asyncio.wait_for` on that future. A valid response that nobody waits for is dropped without a problem. The peer writes a message synchronously with `_write_frame` and only then awaits the drain, so a request is on the wire before its sender first yields.

On the server (`_runner.py`), every command goes through `_submit` into the queue of the thread that runs the keywords. The endpoint waits for it with `asyncio.wrap_future`. Cancelling the wrapper cancels the `concurrent.futures.Future` of the command. That works while the command is queued, and has no effect once it runs. `_hook_loop` takes a command, runs it, and calls `future.set_result`. On a cancelled future this raises `InvalidStateError` and ends the loop. A queued command that was cancelled is run anyway (checked in `playground/handler-spike/hook_probe.py`). The server encodes a result in the runner thread and counts the references in it there.

On the client (`src/JsonRpcRemote/__init__.py`), `_Session.run_keyword` and `_Session.object_request` run on the session's event loop. They flush pending releases, report a changed log level (both notifications), and report the client's scopes, each report after the answer to the one before. Then `_result_of` sends the request in a task of its own and waits for it through `asyncio.shield`. If the caller stops waiting, the request goes on, and `release_unread` releases the references of a result that arrives later. `_scope_reports` marks the scopes as known before the reports are sent. A sync request about a remote object (`_send`) cancels its concurrent future when its wait is interrupted, which cancels the task on the session's loop. Such an interruption is, for example, a timeout of Robot Framework.

Robot Framework does not cancel an async keyword on a timeout today: the timeout wraps only the call that creates the coroutine. A keyword call is given up only when its task is cancelled, for example while the event loop of the test thread shuts down. The next change, keyword timeouts, will have the client give it up at the end of the remaining time. A request about a remote object is given up today by a timeout of Robot Framework on POSIX. On Windows, the timeout reaches the waiting thread only once the result is there.

## Goals / Non-Goals

**Goals:**

- `jsonrpcpeer` handles and sends `$/cancelRequest` as the base protocol of LSP describes it, in a way that asyncio code expects. A cancelled task tells the other side, and a cancelled handler gets a `CancelledError`.
- The client can ask for a cancellation and still get the answer, so that no reference that the server counted is left behind.
- On the server, a cancellation skips the keyword calls and object requests that have not started, and nothing else. No cancellation leaves the state of a session half changed or ends the runner.

**Non-Goals:**

- Interrupting a keyword or an object request that runs. The keyword timeout change runs keywords under Robot Framework's own timeout on the server.
- Making a timeout of Robot Framework reach a waiting request about a remote object on Windows before its result is there. That belongs to the keyword timeout change.
- The message form of DAP, whose request `cancel` has a `requestId`. It belongs to the swappable message form (backlog PEER-18).
- A cancellation token for handlers. A sync handler and a handler that runs in a thread are not interrupted.

## Decisions

### 1. The wire form is LSP's `$/cancelRequest` with the answer `-32800`

The notification is `$/cancelRequest` with the params `{"id": <id>}`, and a request that ends because of it is answered with the code `-32800` and the message `Request cancelled`. `JsonRpcErrorCode` gets `REQUEST_CANCELLED = -32800`, next to the codes of JSON-RPC, because the peer itself answers with it. The protocol package gets no constant of its own.

Why: LSP is the reference for the peer, and the spec says that a cancelled request still answers. A server built on `vscode-jsonrpc`, such as the Node.js example, receives the notification without extra code. LSP lets a receiver ignore `$/` notifications, so a server that does not handle it keeps working. Alternatives: a method of the protocol, such as `robot/cancel`, which no JSON-RPC library knows; DAP's `cancel` request, see the non-goals.

### 2. A cancellation reaches a handler as the `CancelledError` of its task

The peer runs each request handler in a task of its own, records it by the `id` of its request while it runs, and removes it when it ends. The built-in handler of `$/cancelRequest` cancels the recorded task, if there is one. `process_request` tells this cancellation from a stop of the peer by the task that handles the message. When `stop()` cancels that task, `asyncio.current_task().cancelling()` is above zero, and the `CancelledError` passes on as today. Otherwise the handler task was cancelled by `$/cancelRequest`, and the request is answered with `-32800`. A handler that catches the `CancelledError` and returns or raises is answered as usual.

The peer registers the handler of `$/cancelRequest` in its constructor with `register_notification_handler`. A handler that an application registers for the method then fails with the existing `JsonRpcMethodAlreadyRegisteredError`, and params that cannot be converted are reported as for every notification. The params type takes `id: int | str`. The conversion already refuses a missing `id`, an object and a boolean (probed), so the handler needs no check of its own.

Why a task for each handler: a cancellation must end only its own request. Cancelling the task of the message would end every request of a batch, and the task of the message also writes the answer. Why no token: the spike of 2026-11-05 showed that the `CancelledError` of the task is enough for async handlers, and the definitions of endpoints stay as they are. Why `cancelling()`: Python 3.12 is the minimum, and without it a stop could be answered with `-32800` on a connection that is closing.

Ordering: the task of a request registers its handler task before it first yields, and messages are started in the order that they are read. So a `$/cancelRequest` that follows its request finds the handler. A request later in the same batch is not registered until the batch reaches it. A cancellation for it is ignored, and the request runs.

### 3. A request whose caller stops waiting is cancelled on the other side

When `send_request_typed` gets a `CancelledError`, or the `TimeoutError` of the request timeout, while it waits, it checks whether its future is still the one in `_pending_requests` for its `id`. If it is, the response has not arrived, and it writes `$/cancelRequest` with `_write_frame`, without awaiting the drain. It does not write when the connection is closed or the writer is closing, and it ignores an error of the write. Then it raises the exception unchanged.

Why without awaiting: an await in the handling of a cancellation could be cut again, and it would hold up the `CancelledError`. The frame is small, and the transport buffers it. Why check `_pending_requests`: `asyncio.wait_for` cancels the future on a timeout, so "done" does not mean "answered", but `_handle_response` pops the `id` exactly when the answer arrives.

### 4. `cancel_requests_of(task)` cancels on the other side and keeps the wait

`send_request_typed` records the task that sends each pending request, next to its future. `cancel_requests_of(task)` writes `$/cancelRequest`, as in decision 3, for each request of that task that has no response yet, and does not touch the task. It also puts the task into a `weakref.WeakSet`. A request that such a task sends afterwards fails at once, before it gets an `id`, with `JsonRpcResponseError(REQUEST_CANCELLED, "Request cancelled before it was sent")`.

Why the client needs the wait: the server counts the references in a result when it encodes the result. A result that was on its way when the cancellation left would otherwise be dropped by the peer, and its objects would stay on the server until the session ends. With the wait, the existing `release_unread` releases them.

Why a method that takes the task: a typed endpoint's method takes exactly the params of its definition and gives its result, and type checkers hold the call to the definition. So the call has no place for a token or a handle. A token in a context variable, like the `CancellationToken` of `vscode-jsonrpc`, would reach a request only through the copy of the context when its task is created, which is easy to get wrong. The task is what asyncio already uses as the unit of cancellation.

Why requests sent afterwards are refused: the task may not have sent its request yet when the caller gives up, because a new task runs only at the loop's next step. Without the mark, the request would go out after the cancellation and run in full. Why `JsonRpcResponseError` with `-32800`: it is what the caller gets when the other side answers that it cancelled. A `CancelledError` would mark a task as cancelled that nobody cancelled. The `WeakSet` keeps no task alive.

### 5. The runner skips a command that was cancelled while it waited

`_hook_loop` calls `future.set_running_or_notify_cancel()` after it takes a command. If that returns `False`, the command was cancelled in the queue, and the loop takes the next one without running it. From then on the future cannot be cancelled, so `set_result` and `set_exception` cannot raise `InvalidStateError`. `_close` keeps suppressing `InvalidStateError` for queued futures that were cancelled.

### 6. A keyword call or an object request is skipped only while it waits

`RobotRemoteContext.run_keyword` and `object_request` wait for their command with a helper. On a `CancelledError`, it calls `future.cancel()`. If that succeeds, the command was still queued and will not run, and the error passes on, so the peer answers `-32800`. If it fails, the command runs or has run. The helper calls `uncancel()` on its task and waits for the result again, which becomes the answer.

This holds for every cancellation, also the one of `asyncio.run` when the server's loop ends. That is the server's existing promise at a stop: the result of a running keyword is delivered, and queued commands are failed by `_close` with `server is shutting down`.

Why not answer `-32800` for a running keyword and drop its result: the server would have to release the references that it counted in the result, in the runner thread. That would race with an answer already written. Answering with the result is what LSP allows, and the client releases what it does not read. Interrupting the keyword is the subject of the next change.

### 7. Requests that change the state of a session are not cancelled

A decorator on the endpoint, applied with `_counted`, runs the handler of `robot/initialize`, `robot/import_library`, `robot/start_scope`, `robot/end_scope`, `robot/finalize_library` and `robot/shutdown` in a task of its own. It waits for that task through `asyncio.shield`. On a `CancelledError`, it calls `uncancel()` and waits again, so the request answers as if no cancellation had come. Notifications are never cancelled.

Why: a cut import would leave a library that no token records, so it would never be finalized. A cut report would leave the server's scopes out of step with the client's. A cut `_open_client_scopes` would cancel the shared task that other requests of the session wait for. These requests are short, or must finish anyway. The client cancels none of them on purpose. Its peer sends a cancellation for one of them only when a timeout ends a wait of the client: the start of a session, or the end of a session with its time limit.

### 8. The client sends the cancellation from `_result_of`

On a `CancelledError`, `_Session._result_of` calls `peer.cancel_requests_of(call)` for the task of the request, then adds `release_unread` as today. This covers a remote keyword whose task is cancelled, and a request about a remote object whose wait `_send` interrupts, since both arrive there as a cancellation of the task on the session's loop. The answer that follows ends the request task: a result is released, and an error, also `-32800`, is read by `release_unread` and dropped.

### 9. The reports of the client's scopes run to their end

`_Session.run_keyword` runs `report_scopes` under `asyncio.shield`. A cancellation then ends the keyword call before its `robot/run_keyword` is sent, while the reports go on. A lock of the session on its loop, which `report_scopes` holds while it sends, keeps the order. The reports of the next keyword call, or of the listener, wait until the reports of the given-up call have their answers. `report_scopes` takes the lock also with no reports, so that a keyword call never overtakes reports that are still on their way.

Why: `_scope_reports` marks the scopes as known before it sends them, and the server does not cancel a report (decision 7). A report that was cut on the client but handled on the server, or not sent at all, would leave the two sides out of step for the rest of the session. Marking a scope only after its answer would not help: a report that is on the wire when the call is given up is handled by the server anyway.

## Risks / Trade-offs

- [A request handler costs one more task] → It is one small object for each request, against a keyword call that already crosses threads twice. The peer's unit tests and the existing end-to-end tests keep watching the paths.
- [`uncancel()` and waiting again swallow a cancellation] → Only for a command that runs and for the requests of decision 7, which finish in bounded time, or as long as the keyword that the server would wait for at a stop anyway. Queued commands are failed by `_close` at a stop, so no wait hangs on them.
- [A cancellation for a request later in the same batch is ignored] → The client sends no batches. The spec says that a cancellation affects only a running handler.
- [A remote-object request given up by a timeout on Windows still runs] → The timeout reaches the waiting thread only once the result is there, so the cancellation comes too late to skip it. The Robot test for the skipped request runs on POSIX only, with that reason, until the keyword timeout change.
- [A server in another language answers a cancelled keyword call with its result, or with an error of its own] → The client handles any answer to a call that it gave up the same way: it releases references and reports nothing.
