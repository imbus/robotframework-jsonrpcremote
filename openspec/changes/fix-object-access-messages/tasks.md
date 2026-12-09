# Tasks

Every new or changed test is run against a copy of the code without the part of the change that it covers, and must fail there. The task names that copy.

## 1. The refusals of the server and the protocol package

- [x] 1.1 In `packages/server/src/robot_jsonrpcremote_server/_endpoint.py`, word the refusal of `--no-object-access` as `Object access is turned off: the server was started with --no-object-access (<request>).` (design decision 3). In `tests/server/test_server_end_to_end.py`, let `test_object_requests_are_refused_with_no_object_access` expect that message for each of the three requests, which covers the scenario "Turned off on the command line" of the server spec; the other scenarios of that requirement keep their tests in `tests/server/test_server_cli.py` and `test_references_stay_usable_with_no_object_access`. No Robot test here: what a suite sees comes with the client in 2.2. Verify the failure in a copy with the old wording.
- [x] 1.2 In `packages/protocol/src/robot_jsonrpcremote_protocol/__init__.py`, word the default answer of `ServerEndpoint` to the three requests as `This server offers no object access (<request>).` (design decision 3). In `tests/protocol/test_protocol.py`, let `test_a_server_that_leaves_out_object_requests_refuses_them` expect it. No Robot test: no server of the Robot suites leaves the requests out. Verify the failure in a copy with the old wording.

## 2. What the client says

- [x] 2.1 In `src/JsonRpcRemote/__init__.py`, let each request of `_RemoteObjects` hand `_send` the words of its action, as the client spec lists them, with the description of the remote object, and let `_send` fail a JSON-RPC error with `Cannot <action>: <message of the server>` as a `RemoteError` (design decisions 1 and 2). In `tests/client/test_client_values.py`, against the fake server, add `test_a_refused_request_says_what_was_tried_and_on_which_object`, for reading an attribute, calling a method and each operation of `OPERATIONS`, which covers the client spec's scenarios on the truth value, a comparison, an attribute and an item, and `test_a_refused_reference_says_what_was_tried`, with the code `-32602`, for a reference that the session does not hold. Verify the failures in copies that raise the message of the server alone and that name the request instead of the action.
- [x] 2.2 In `atests/values/references.robot`, extend `Object Access Is Refused With --no-object-access` with the truth value through a user keyword with `IF`, `Should Be Equal` with two remote objects, and `${cart.name}`, each with `Run Keyword And Expect Error` and the message that the client spec gives. Verify that it fails against the code before this change and in the copy of 2.1 that raises the message of the server alone.

## 3. Docs

- [x] 3.1 In `docs/src/content/docs/reference/library.mdx`, show the message of a refused attribute read and of a refused truth value of a server started with `--no-object-access`; in `docs/src/content/docs/reference/server.mdx`, give the message of the server. Review the client and the server against the pages.

## 4. Integration checks

- [x] 4.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [x] 4.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [x] 4.3 Run `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`, and verify that the site builds without broken links and that the examples run.

## Workflow follow-up

- Archive the change after review.
