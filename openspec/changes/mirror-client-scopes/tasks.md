# Tasks

This change builds on `add-session-processes`, which runs each session in a Robot Framework process of its own, and for the scope path of the object requests on `add-remote-object-access`; both are archived. Every new test is run against a copy of the package without the part of the change that it covers, and must fail there. The task names that copy.

The tests use a library `atests/libraries/ScopesLib.py` with the keywords `Set Variable In Scope` (name, value, scope: `LOCAL`, `TEST`, `SUITE`, `SUITES` or `GLOBAL`), `Read Variable` (name, giving `None` when there is none), `Names` (`${SUITE NAME}` and `${TEST NAME}` on the server), and `Keep Object In Test Variable` with `Live Objects`, whose objects count their deletions in `__del__` and record the thread they were deleted in.

## 1. The scope path in the protocol and on the client

- [ ] 1.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/__init__.py`, add the optional param `scope`, a list of `ScopeFrame` with `kind`, `id` and `name`, to `RunKeywordParams` and to the params of the object requests (design decision 3). In `tests/protocol/test_protocol.py`, add `test_scope_frames_read_and_write_as_json` and `test_a_request_without_a_scope_is_valid`. No Robot test: the server uses the path from group 2 on, whose Robot tests are those of 2.3. Verify the failures in copies without the param and with the param required.
- [ ] 1.2 In `src/JsonRpcRemote/__init__.py`, keep the stack of the results of running suites, tests and user keywords from the listener methods, build the path from the innermost result's `parent` chain, and send it as `scope` with each request that runs library code (design decision 3). In `tests/client/test_client_scopes.py`, with Robot Framework running small suites in-process against the fake server, add:
  - `test_the_path_holds_the_suites_the_test_and_the_user_keywords`, for nested user keywords;
  - `test_calls_in_a_loop_get_frames_with_their_own_ids`;
  - `test_a_library_imported_in_an_inner_suite_sends_the_outer_suites`;
  - `test_a_suite_setup_sends_suite_frames_only`;
  - `test_loops_branches_and_library_keywords_are_no_frames`;
  - `test_no_message_is_sent_when_a_scope_ends`.

  No Robot test here, for the reason of 1.1. Verify the failures in copies that track events without the parent chain, that use the name instead of the id, and that send a message at the end of a test.
- [ ] 1.3 Update `docs/src/content/docs/reference/protocol.mdx` with `scope` and its frames. Review the protocol package and the client against the page.

## 2. The server follows the path

- [ ] 2.1 In the session's process, make a `VariableScopes` of its own with the server's global variables and set it as `namespace.variables`. Before each request with `scope`, follow the path as design decision 4 gives it: end the frames below the common prefix innermost first and empty each, start the new ones, and set `${SUITE NAME}` and `${TEST NAME}`. At the end of the session, end and empty all frames in the runner thread, before the libraries are finalized (design decision 5). Follow the path only when the endpoint does not state `shared_execution`; a server with `--no-session-processes` ignores it (design decision 1). In `tests/server/test_runner.py`, add:
  - `test_a_test_variable_ends_with_the_clients_test`;
  - `test_a_local_variable_ends_with_the_clients_user_keyword`;
  - `test_a_suite_variable_ends_with_the_clients_suite`, with two sibling suites;
  - `test_a_suites_variable_reaches_the_suites_below`;
  - `test_the_server_knows_the_names_of_the_test_and_the_suite`;
  - `test_a_request_without_a_scope_runs_in_the_frames_as_they_are`;
  - `test_ended_scopes_are_emptied_in_the_runner_thread`, with the garbage collector turned off, where the objects of `ScopesLib` are deleted as soon as their scope ends, in the runner thread;
  - `test_all_frames_end_with_the_session`, also for a global variable;
  - `test_following_the_path_works_on_every_supported_robot_framework_version`, run by the test matrix;
  - `test_a_server_with_one_execution_for_all_sessions_ignores_the_scope_path`, in `tests/server/test_session_processes.py`, against a server with `--no-session-processes`.

  Verify the failures in copies that nest the client's frames in the internal test, that do not empty ended scopes, that end frames outermost first, that keep the frames past the session, and that follow the path also with `shared_execution`.
- [ ] 2.2 Update `docs/src/content/docs/guides/sessions.mdx` with how variable scopes behave on the server, that they end with the session, what that means with `rpc_scope=TEST`, and that a server with `--no-session-processes` does not follow them. List it in `docs/src/content/docs/roadmap.mdx`. Review the implementation against the pages.
- [ ] 2.3 Add `atests/library/scopes.robot`, which starts a server of its own with `ScopesLib` and imports it with `rpc_scope=GLOBAL`, with these tests:
  - `A Test Variable Of The Server Ends With The Test`, over two tests;
  - `A Local Variable Of The Server Ends With The User Keyword`;
  - `A Suite Variable Of The Server Ends With The Suite`, in a child suite and its sibling under `atests/library/scopes/`;
  - `The Server Knows The Names Of The Test And The Suite`;
  - `Objects In An Ended Test Variable Are Gone At The Next Request`, with `Live Objects`.

  Add `atests/library/scopes_test_session.robot` with `rpc_scope=TEST` and `A Global Variable Of The Server Ends With The Session`, and `atests/library/scopes_one_execution.robot`, whose server runs with `session_processes=${False}`, with `A Server With One Execution For All Sessions Ignores The Scopes`. Verify that each test fails against the code without this change, and in the copy of 2.1 that its behavior comes from.

## 3. Integration checks

- [ ] 3.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [ ] 3.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [ ] 3.3 Run `npm run build` in `docs/`, and verify that the site builds without broken links.

## Workflow follow-up

- Run PlatynUI's BareMetal library behind the server and check that a root set with `Set Root` and the default scope `LOCAL` in one test is no longer the root in the next, and that `scope=TEST` ends with the test.
- Archive the change once CI passes on Linux, macOS and Windows.
