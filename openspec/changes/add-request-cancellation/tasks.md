# Tasks

Every new test is run against a copy of the code without the part of the change that it covers, and must fail there. The task names that copy. The peer tests go into a new file `tests/peer/test_cancellation.py`. It uses `_start_raw_peer` from `tests/peer/test_peer.py`, moved to a helper module if both files need it, and `connected_peers` from `tests/connected_peers.py`. A test that waits for a handler uses an `asyncio.Event` and no sleep, and each test sets up its own peers.

## 1. jsonrpcpeer receives cancellations

- [ ] 1.1 Add `JsonRpcErrorCode.REQUEST_CANCELLED = -32800`. Run each request handler in a task of its own, recorded by the `id` of its request while it runs. Register a built-in notification handler for `$/cancelRequest` in the constructor, which cancels the recorded task. In `process_request`, answer a handler that ends with the `CancelledError` of that cancellation with `-32800` and `Request cancelled`, unless the task of the message is itself being cancelled (design decision 2). In `tests/peer/test_cancellation.py`, add:
  - `test_a_cancellation_cancels_the_running_handler_and_answers_request_cancelled`, with the `id` `"7"`, which then sends a request that gets its response;
  - `test_a_cancellation_with_an_integer_id_answers_with_that_id`;
  - `test_stopping_the_peer_answers_no_running_request_with_request_cancelled`;
  - `test_a_handler_that_catches_the_cancellation_answers_with_its_result` and `test_a_handler_that_catches_the_cancellation_answers_with_its_error` (`-32001`);
  - `test_a_cancellation_of_an_answered_request_is_ignored` and `test_a_cancellation_with_an_unknown_id_is_ignored`, which check that nothing is sent and no problem is reported, and that the next request gets its response;
  - `test_a_cancellation_ends_only_its_own_request`, with two waiting handlers;
  - `test_a_cancellation_in_a_batch_ends_only_its_own_request`;
  - `test_registering_a_handler_for_cancel_request_fails`;
  - `test_a_cancellation_without_a_usable_id_is_reported`, parametrized with `{}`, `{"id": {"a": 1}}` and `{"id": true}`.

  Verify the failures in copies without the built-in handler, with the handler run in the task of the message (the batch test and the test of two handlers), without the check of `cancelling()` (the stop test), and without the answer `-32800`.
- [ ] 1.2 Document the receiving side in `packages/jsonrpcpeer/README.md`, in a new section "Cancellation" under "Advanced Topics": a `$/cancelRequest` cancels the task of a running handler, the answer `-32800` and `JsonRpcErrorCode.REQUEST_CANCELLED`, a handler that catches the `CancelledError` and answers anyway, a sync handler or one in a thread that is not interrupted, and the method that cannot be registered. Verify that the example in the section runs as written, as a short script against two connected peers.

## 2. jsonrpcpeer sends cancellations

- [ ] 2.1 In `send_request_typed`, on a `CancelledError` or the `TimeoutError` of the request timeout, write `$/cancelRequest` synchronously if the future of the request is still the pending one for its `id`, the connection is open and the writer is not closing; ignore an error of the write and raise the exception unchanged (design decision 3). In `tests/peer/test_cancellation.py`, add:
  - `test_a_cancelled_caller_sends_cancel_request`, which reads `{"jsonrpc": "2.0", "method": "$/cancelRequest", "params": {"id": "1"}}` from the raw side after the request, and checks that the caller gets the `CancelledError`;
  - `test_a_response_after_the_cancellation_is_ignored`;
  - `test_no_cancel_request_once_the_response_has_arrived`, where the response is fed and the caller cancelled in the same step of the loop;
  - `test_no_cancel_request_on_a_closed_connection`;
  - `test_wait_for_between_two_peers_cancels_the_handler_on_the_other_side`, with `connected_peers`, which checks `TimeoutError` for the caller, the cancelled handler, the answer `-32800` and no problem on either side.

  Extend `test_request_without_a_response_in_time_fails_with_a_timeout` in `tests/peer/test_peer.py` to read the `$/cancelRequest` with the `id` of the request (the modified requirement). Verify the failures in copies without the write, and with the write but without the check of the pending future (the test of the arrived response).
- [ ] 2.2 Record the sending task of each pending request. Add `JsonRpcPeer.cancel_requests_of(task)`, which writes `$/cancelRequest` for each request of that task without a response, and puts the task into a `weakref.WeakSet`. A request that a task in that set sends fails before it gets an `id`, with `JsonRpcResponseError(REQUEST_CANCELLED, "Request cancelled before it was sent")` (design decision 4). In `tests/peer/test_cancellation.py`, add:
  - `test_cancel_requests_of_keeps_the_wait_and_gives_the_result`, which checks that the task is not cancelled and gets `5`;
  - `test_cancel_requests_of_gives_the_request_cancelled_answer_as_an_error`;
  - `test_cancel_requests_of_a_task_that_has_not_sent_its_request_refuses_it`, which reads nothing on the raw side;
  - `test_cancel_requests_of_a_task_without_a_waiting_request_sends_nothing`.

  Verify the failures in copies whose `cancel_requests_of` also cancels the task, that write nothing, and that keep no mark.
- [ ] 2.3 Document the sending side in the section "Cancellation" of `packages/jsonrpcpeer/README.md`: a cancelled caller and the request timeout send `$/cancelRequest`, a late response is ignored, and `cancel_requests_of(task)` cancels on the other side and keeps the wait, with an example. Add to the `jsonrpcpeer` part of "Available today" in `docs/src/content/docs/roadmap.mdx`: cancelling requests in both directions with `$/cancelRequest`. Verify the README example as in 1.2.

## 3. The server skips only work that has not started

The server tests run over the protocol against a real server, in `tests/server/test_server_end_to_end.py`, with raw clients that send requests one after another without waiting for the answers. The fixture `library_directory` gets `CancelLib`, with the scope `GLOBAL`:
  - `Block` waits for a file that the test creates;
  - `Count Call` counts its calls in a class attribute, and `Calls` returns that count;
  - `Return Later` returns `done` after a short wait, and `Fail Later` fails after it;
  - `Make Object Later` returns, after a short wait, an object that pickle cannot copy;
  - `Make Counter` returns such an object, whose method `count` counts its calls.

The fixture also gets `SlowImportLib`, whose constructor waits for a file, and a listener library that records `start_test`, if `tests/server/test_server_scopes.py` has none to reuse.

- [ ] 3.1 In `_hook_loop`, call `future.set_running_or_notify_cancel()` after taking a command and skip the command if it returns `False` (design decision 5). In `tests/server/test_runner.py`, add `test_a_command_cancelled_in_the_queue_does_not_run_and_the_loop_goes_on`, with `_FakeRobot`: one command blocks, a second one is queued and its future cancelled, the first is released, and a third one runs, while the second never does. Verify the failure in a copy without the call. There it ends the loop with `InvalidStateError`, and the third command fails with `server is shutting down`.
- [ ] 3.2 Wait for the command of `run_keyword` and `object_request` with a helper that re-raises a `CancelledError` when `future.cancel()` succeeds, and otherwise calls `uncancel()` and returns the result (design decision 6). In `tests/server/test_server_end_to_end.py`, add:
  - `test_a_cancelled_keyword_call_that_waits_does_not_run`, behind `Block`, which checks the answer `-32800` and `Request cancelled`, that `Calls` is `0` after `Block` has ended, and that the result of `Block` is delivered;
  - `test_a_cancelled_keyword_call_in_one_shared_execution_does_not_run`, with two clients and the fixture `server_with_one_execution_without_libraries`;
  - `test_a_cancelled_object_request_that_waits_does_not_call_the_method`, with `Make Counter` and `robot/call_method`;
  - `test_a_cancelled_running_keyword_delivers_its_result`, `test_a_cancelled_running_keyword_delivers_its_failure` and `test_a_cancelled_running_keyword_delivers_its_reference`, where a later `robot/get_attribute` on the reference works until the client releases it;
  - `test_a_call_after_a_skipped_call_runs`, and `test_another_client_runs_after_a_skipped_call_in_one_shared_execution`.

  Verify the failures in copies whose helper always re-raises (the tests of running keywords), whose helper never cancels the future (the tests of waiting calls), and without 3.1. In that last copy the calls after a skipped call fail.
- [ ] 3.3 Add a decorator to `_endpoint.py` that runs a handler in a task of its own and waits for it through cancellations with `asyncio.shield` and `uncancel()`. Apply it to `initialize`, `import_library`, `start_scope`, `end_scope`, `finalize_library` and `shutdown` (design decision 7). In `tests/server/test_server_end_to_end.py`, add:
  - `test_a_cancelled_import_that_runs_is_answered_and_usable`, with `SlowImportLib`, which checks the token and definition, a keyword call with the token, and that the library is finalized when the connection ends, checked as the existing tests of finalizing on disconnect check it;
  - `test_a_cancelled_scope_report_that_waits_is_answered_and_followed`, on a server that follows the client's scopes, behind `Block`, where the listener hears the start of the test;
  - `test_a_cancelled_finalize_that_waits_finalizes_the_library`, behind `Block`.

  Verify the failures in a copy without the decorator.
- [ ] 3.4 Document the server side on `docs/src/content/docs/reference/protocol.mdx`. Add a subsection "Cancellation" after "A session": `$/cancelRequest` from the base protocol of LSP, the answer `-32800` for a keyword call or an object request that has not started, the result for one that runs, and the requests that answer as if no cancellation had come. Also add a row for `-32800` (`REQUEST_CANCELLED` of `jsonrpcpeer`) to the table under "Errors", and say that a server in another language may ignore the notification. Review `_endpoint.py` and `_runner.py` against the page.

  This group adds no Robot test: the client sends `$/cancelRequest` only when it gives up a call, which group 4 adds and tests from Robot Framework.

## 4. The client cancels a call that it gives up

The client tests use `tests/fake_server.py`. It gets a record of the requests whose handler a cancellation reached, by method and params, and a scripted answer that a handler gives after its cancellation.

- [ ] 4.1 In `_Session._result_of`, call `peer.cancel_requests_of(call)` on a `CancelledError` before adding `release_unread` (design decision 8). In a new file `tests/client/test_client_cancellation.py`, add:
  - `test_a_cancelled_remote_keyword_cancels_its_request`, which cancels the task of `JsonRpcRemote.run_keyword` while the fake server does not answer, and checks the cancelled `robot/run_keyword` and the `CancelledError`;
  - `test_the_request_cancelled_answer_to_a_given_up_call_is_not_reported`, which checks that no message is logged and that the next keyword call gets its result;
  - `test_a_late_result_of_a_given_up_call_releases_its_reference`, where the fake server answers after the cancellation with a result that holds a reference, and the next request is preceded by `robot/release_references` with the count `1`.

  Verify the failures in a copy without the call of `cancel_requests_of`.
- [ ] 4.2 In `_Session.run_keyword`, run `report_scopes` under `asyncio.shield`, and let `report_scopes` hold a lock of the session on its loop while it sends, also with no reports (design decision 9). In `tests/client/test_client_cancellation.py`, add:
  - `test_a_cancelled_keyword_call_still_sends_its_scope_reports`, where the fake server delays the answer to the first `robot/start_scope` (`Delayed`), and receives both reports and no `robot/run_keyword` for the call;
  - `test_the_next_keyword_call_waits_for_the_reports_of_a_cancelled_one`, where the `robot/run_keyword` of the next call arrives after the last report and the next call reports no scope again.

  Verify the failures in copies without the shield (the first test) and without the lock (the second test).
- [ ] 4.3 Add a Robot test for a request about a remote object that a timeout of Robot Framework gives up before it runs. `atests/libraries/ReferencesLib.py`: `Factory` gets a method `count`, which counts its calls in `counted`. A new nested suite `atests/_nested/references/given_up.robot`, from the same server as `timeout.robot`, has these tests:
  - one test, with `[Timeout]    0.3s`, starts `make_later(2)` on a factory in a suite variable;
  - the next test, with the same timeout, calls `count` on that factory, which waits behind it on the server;
  - a last test waits until both have ended and reads `counted` as `0`.

  In `atests/values/references.robot`, add `A Request That A Timeout Gives Up Before It Runs Does Not Run`, which runs the nested suite and checks the three results. This test also covers the client scenario of an interrupted request about a remote object, since the method is skipped only if the client sends `$/cancelRequest` for it. It skips on Windows, with the reason that a timeout of Robot Framework reaches the waiting request there only once its result is there. Confirm that reason on the Windows test VM by running the nested suite there without the skip, where `counted` is `1`. Run the suite also with `--randomize tests`. Verify the failure in the copy of 4.1 and in a copy of the server whose helper of 3.2 never cancels the future.
- [ ] 4.4 Update `docs/src/content/docs/reference/library.mdx`, section "Remote objects", in the paragraph about results whose wait a timeout of Robot Framework interrupted: the client asks the server to cancel the request, a request that has not started does not run, and one that runs delivers its result, which the client releases. On `docs/src/content/docs/reference/protocol.mdx`, add to the subsection of 3.4 that the client sends `$/cancelRequest` when it gives up a keyword call or an object request, and still releases the references of a result that arrives. In `docs/src/content/docs/roadmap.mdx`, add to "Available today" that a keyword call or an object request that the client gives up does not run on the server if it has not started. Reword the planned bullet to **Keyword timeouts**, including the test and keyword timeouts of Robot Framework, which end a keyword on the server as locally. Review the implementation against the pages, and run `npm run build` in `docs/` without broken links.

## 5. Integration checks

- [ ] 5.1 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run mypy --platform win32`, and verify that they pass.
- [ ] 5.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [ ] 5.3 Run the tests of groups 1 to 4 with `uv run --all-packages --with robotframework==7.2`, `~=7.3.0` and `~=7.4.0`, and verify that they pass.
- [ ] 5.4 Run `tests/peer/test_cancellation.py`, `tests/server/test_runner.py`, `tests/server/test_server_end_to_end.py`, `tests/client/test_client_cancellation.py` and `atests/values/references.robot` on the Windows test VM and on the Mac. Verify that they pass, and that the Robot test of 4.3 skips on Windows with its reason.

## Workflow follow-up

- Archive the change once CI passes on Linux, macOS and Windows.
- Then the change `add-keyword-timeouts` (CLIENT-10 and CLIENT-1), with the decisions of 2026-12-12.
