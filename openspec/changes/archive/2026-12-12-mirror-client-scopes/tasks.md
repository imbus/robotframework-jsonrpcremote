# Tasks

This change builds on `add-session-processes`, which runs each session in a Robot Framework process of its own, and on `add-remote-object-access`; both are archived. Every new test is run against a copy of the package without the part of the change that it covers, and must fail there. The task names that copy.

The Robot tests use a library `atests/libraries/ScopesLib.py` with the keywords `Set Variable In Scope` (name, value, scope: `LOCAL`, `TEST`, `SUITE`, `SUITES` or `GLOBAL`), `Read Variable` (name, giving `None` when there is none), `Names` (`${SUITE NAME}` and `${TEST NAME}` on the server), `Turn Off Garbage Collector`, `Keep Object In Test Variable` with `Live Objects`, whose objects count themselves in `__init__` and `__del__`, `Open For The Test` and `Open For The Suite`, which create a file that the listener removes at the end of the test or suite, and `Fail In The Listener At The End Of The Test`, and a listener of API version 3 that appends its events, with names, arguments, status and message, to a file with a fixed name in the temp directory; and `atests/libraries/ScopesV2Lib.py` with a listener of API version 2 that does the same for `end_test`.

## 1. The protocol

- [x] 1.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/__init__.py`, add the requests `robot/start_scope` and `robot/end_scope` to the server definition, with `StartScopeParams` and `EndScopeParams`, including `owner` and `assign` of a keyword (design decision 3), and the optional field `client_scopes` to `ServerCapabilities`. In `tests/protocol/test_protocol.py`, add `test_start_scope_params_read_and_write_as_json`, `test_end_scope_params_read_and_write_as_json`, `test_scope_reports_are_requests_of_the_server`, `test_server_capabilities_read_client_scopes` and `test_server_capabilities_without_client_scopes_read_none`, for the three protocol requirements. Update `docs/src/content/docs/reference/protocol.mdx` with the requests and the field, and review the protocol package against it. No Robot test: the requests show in Robot Framework only through the client and server of groups 2 to 4. Verify the failures in copies without the requests, with notifications instead, and without the field.

## 2. The client reports its scopes

- [x] 2.1 In `src/JsonRpcRemote/__init__.py`, add the import argument `rpc_client_scopes`, on by default (design decision 8), and send `robot/start_scope` from `start_suite`, `start_test` and `start_user_keyword` and `robot/end_scope` from their `end_*` to the session, waiting for each answer, when the server states `client_scopes` and the argument is on (design decision 2). Let `tests/fake_server.py` state `client_scopes` on request and record the reports. In `tests/client/test_client_scopes.py`, with Robot Framework running small suites in-process against the fake server, add:
  - `test_nested_user_keywords_are_reported_in_order`;
  - `test_calls_in_a_loop_are_reported_with_their_own_ids`;
  - `test_library_keywords_and_control_structures_are_not_reported`;
  - `test_the_end_of_a_failed_test_carries_its_status_and_message`;
  - `test_a_start_carries_the_tags_the_arguments_the_assignment_the_owner_and_the_type`;
  - `test_messages_that_arrive_with_a_report_are_written_after_it`, which a fake server sends while it answers a report, and which show as execution errors;
  - `test_the_client_waits_for_the_answer_to_a_report`, with a fake server that answers the end of a test after one second;
  - `test_nothing_is_reported_to_a_server_that_does_not_offer_it`;
  - `test_nothing_is_reported_with_rpc_client_scopes_off`;
  - `test_the_end_is_reported_before_rpc_scope_test_ends_the_session` and `test_the_end_of_a_suite_is_reported_before_rpc_scope_suite_ends_the_session`.

  Robot Framework runs the suites against the fake server in processes of their own: before 7.4, it cannot run async keywords in a second run in the same process. No Robot test here: the reports show in Robot Framework through the server of groups 3 and 4, whose Robot tests cover them. Verify the failures in copies that send notifications, that report library keywords, that report to a server without `client_scopes`, that ignore `rpc_client_scopes`, and that end the session before they report the end.
- [x] 2.2 Before the first report or request of a session that started after the run did, report the starts of the running suites and test from the `parent` chain of the latest result, outermost first, and of the running user keywords seen since the import (design decision 4). Before each report and keyword call, also report the ends of the scopes that the session knows and that no longer run, and at the listener's `close` the ends of those still open, so that the suites that do not import the library end, too (design decision 4, as revised while implementing). In `tests/client/test_client_scopes.py`, add `test_a_library_imported_in_an_inner_suite_reports_the_outer_suites_first`, `test_a_new_session_after_a_reconnect_learns_the_running_scopes` and `test_the_suites_around_the_library_end_and_start_as_the_run_goes_on`. The Robot test `A Suite Variable Of The Server Ends With The Suite` of 3.2, whose library is imported in a child suite, covers it in Robot Framework. Verify the failures in copies that report only from the events, that do not report to a new session, and that do not report the ends of the scopes that the listener does not hear.
- [x] 2.3 Update `docs/src/content/docs/reference/library.mdx` with `rpc_client_scopes`, and review the client against it.

## 3. The server follows the client's scopes with its variable scopes

- [x] 3.1 In the session's execution, make a `VariableScopes` of its own with the server's global variables and set it as `namespace.variables`. Handle `robot/start_scope` and `robot/end_scope` in the runner thread as design decision 5 gives it: start the scope and set `${SUITE NAME}` or `${TEST NAME}`; end the scope of the id and those above it, innermost first, and empty each; change nothing for an unknown id. At the end of the session, end and empty all scopes in the runner thread, before the libraries are finalized (design decision 7). In `tests/server/test_server_scopes.py`, against a real server over the protocol, add:
  - `test_a_test_variable_ends_with_the_clients_test`;
  - `test_a_local_variable_ends_with_the_clients_user_keyword`;
  - `test_a_suite_variable_ends_with_the_clients_suite`, with two sibling suites;
  - `test_a_suites_variable_reaches_the_suites_below`;
  - `test_the_server_knows_the_names_of_the_test_and_the_suite`;
  - `test_ending_an_outer_scope_ends_the_scopes_inside_it`;
  - `test_the_end_of_an_unknown_scope_changes_nothing`;
  - `test_an_ended_scope_is_emptied_before_the_answer_in_the_runner_thread`, with the garbage collector turned off, where the objects of `ScopesLib` are deleted before the server answers the end, in the runner thread;
  - `test_all_scopes_end_with_the_session`, also for a global variable;
  - `test_following_the_scopes_works_on_every_supported_robot_framework_version`, run by the test matrix.

  Verify the failures in copies that nest the client's scopes in the internal test, that do not empty ended scopes, that end only the scope of the id, and that keep the scopes past the session.
- [x] 3.2 Add `atests/library/scopes.robot`, which starts a server of its own with `ScopesLib` and `ScopesV2Lib` and, in its suite setup, runs the suites of `atests/_nested/client_scopes/` once as a client of its own, whose libraries use `rpc_scope=GLOBAL` unless a test names another; its tests check their results and what the listeners wrote, and the tests that run in it import `ScopesLib` with `rpc_scope=TEST`. These tests:
  - `A Test Variable Of The Server Ends With The Test`, over two nested tests;
  - `A Local Variable Of The Server Ends With The User Keyword`;
  - `A Suite Variable Of The Server Ends With The Suite`, in a nested child suite and its sibling, each of which imports the library;
  - `The Server Knows The Names Of The Test And The Suite`;
  - `Objects In An Ended Test Variable Are Gone When The Test Ends`, with `Live Objects`;
  - `A Global Variable Of The Server Ends With The Session`, in nested tests with `rpc_scope=TEST`.

  Verify that each test fails against the code without this change, and in the copy of 3.1 that its behavior comes from.
- [x] 3.3 Update `docs/src/content/docs/guides/sessions.mdx` with how variable scopes behave on the server, that they end with the session and what that means with `rpc_scope=TEST`. Review the implementation against the page.

## 4. The listeners of the session's libraries hear the client's scopes

- [x] 4.1 For each report, after the variable scopes, build Robot Framework's model objects, nested as reported, and pass them to `start_suite`, `start_test` or `start_user_keyword`, or their `end_*`, of the current context's `Output`; answer after the listeners have returned (design decision 6). At the end of the session, call the listeners for the ends of the scopes still open, with the status `FAIL` and a message that the session ended, before the libraries are finalized (design decision 7). In `tests/server/test_server_scopes.py`, add:
  - `test_a_listener_hears_the_end_of_a_failed_test_with_its_status_and_message`;
  - `test_a_listener_hears_a_user_keyword_with_its_arguments`;
  - `test_a_listener_has_returned_before_the_end_is_answered`;
  - `test_a_listener_of_api_version_2_gets_the_attributes`;
  - `test_a_listener_hears_the_end_of_a_test_when_the_session_ends`, before the library is finalized;
  - `test_the_names_of_the_model_objects_match_the_client`;
  - `test_a_listener_hears_nested_suites_in_order`, `start_suite` from the outside in and `end_suite` from the inside out;
  - `test_a_listener_hears_the_type_of_a_setup_and_a_teardown_keyword`;
  - `test_a_listener_hears_the_statuses_skip_and_not_run`;
  - `test_a_listener_that_fails_does_not_fail_the_report`, which is answered, and the next report works;
  - `test_the_failure_of_a_listener_is_sent_to_the_reporting_client`, as `robot/log` at level `ERROR` before the answer, through a `message` method of the hook listener.

  Verify the failures in copies that do not call the listeners, that answer before the listeners return, that leave the status out, that end the scopes at the end of the session without calling the listeners, that reverse the order of nested suites, that leave the type out, that let a failing listener fail the report, and that keep the failure in the server's log only.
- [x] 4.2 Add to `atests/library/scopes.robot` and the suites of `atests/_nested/client_scopes/`, with `ScopesLib` and `ScopesV2Lib`:
  - `The Listener Of A Remote Library Hears The End Of A Failed Test`, over a test that fails on purpose and is expected to;
  - `The Listener Of A Remote Library Hears A User Keyword With Its Arguments`;
  - `The Listener Cleans Up Before The Next Test Starts`, with a listener that removes a file in `end_test` and a next test that checks it is gone in its first keyword;
  - `A Listener Of API Version 2 Hears The End Of A Test`;
  - `The Listener Hears The Start And End Of Nested Suites`, with the nested child suites of 3.2;
  - `The Listener Cleans Up Before The Next Suite Starts`, with a listener that removes a file in `end_suite` and a sibling suite that checks it is gone;
  - `The End Of A Test Comes After Its Teardown`, and `A Test That Fails In Its Teardown Ends With FAIL`;
  - `The Listener Hears A Skipped Test As SKIP`;
  - `A Failing Listener Of A Remote Library Shows As An Execution Error`, with a nested run whose execution errors name the listener and its message.

  Also, in the same suite and against the same server, `The Listener Hears The Real End Of A Test With rpc_scope=TEST` and `The Listener Hears The Real End Of A Suite With rpc_scope=SUITE`, where the status is the test's and not the end of the session, and `Two Remote Libraries With Listeners Both Hear The End Of A Test`, where two remote libraries with listeners, each in a session of its own, both hear the end of a test. Verify that each test fails against the code without this change, and in the copy of 4.1 or 2.1 that its behavior comes from.
- [x] 4.3 Update `docs/src/content/docs/guides/sessions.mdx` with how library listeners behave on the server, of both versions, which events they get and which not, that a failing listener shows as an execution error, and that a change of a result does not reach the client. Review the implementation against the page.

## 5. The offer and the switches

- [x] 5.1 Let `_endpoint.py` state `client_scopes` when the session has an execution of its own and the settings do not turn it off, and answer the reports without following them otherwise. Add `--client-scopes` / `--no-client-scopes` with `ROBOT_JSONRPC_CLIENT_SCOPES` to `build_arg_parser()` and `ServerSettings`, built like `--pickles` (design decision 8). In `tests/server/test_server_cli.py`, add `test_client_scopes_are_offered_by_default`, `test_no_client_scopes_turns_the_offer_off`, `test_client_scopes_turned_off_from_the_environment` and `test_client_scopes_value_that_is_no_truth_value_is_a_usage_error`; and `test_command_line_takes_precedence_for_client_scopes`; in `tests/server/test_session_processes.py`, add `test_a_session_process_offers_client_scopes`, `test_a_server_started_with_no_client_scopes_does_not_offer_them`, `test_a_server_with_one_execution_for_all_sessions_does_not_offer_client_scopes` and `test_a_report_to_a_server_that_does_not_offer_it_is_answered_without_following_it`, for `tcp` and `pipe-server` mode. Verify the failures in copies that always offer it, that never offer it, that ignore `--no-client-scopes`, and that follow reports without offering them.
- [x] 5.2 Add `atests/library/scopes_switches.robot` with these tests:
  - `A Library Imported With rpc_client_scopes=False Keeps Its Test Variable`, against a server with `ScopesLib`;
  - `A Server Started With --no-client-scopes Keeps The Test Variable`;
  - `A Server With One Execution For All Sessions Keeps The Test Variable`, with `session_processes=${False}`.

  Each test starts its own server and runs `atests/_nested/kept_test_variable.robot` against it. Verify that each fails in the copy of 5.1 or 2.1 that its behavior comes from; a server that follows reports without offering them gets none from the client, which only the unit test of 5.1 shows.
- [x] 5.3 Update `docs/src/content/docs/reference/server.mdx` with `--no-client-scopes` and its variable, `docs/src/content/docs/guides/sessions.mdx` with when the server does not follow the client's scopes and what the reports cost, and `docs/src/content/docs/roadmap.mdx`. Review the implementation against the pages.

## 6. Integration checks

- [x] 6.1 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run mypy --platform win32`, and verify that they pass.
- [x] 6.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass; also with `--randomize tests` for the new suites.
- [x] 6.3 Run `npm run build` in `docs/`, and verify that the site builds without broken links.
- [x] 6.4 Measure the cost of the reports on Linux and on the Windows test VM, with a suite that calls a user keyword 1000 times, with and without `rpc_client_scopes`, and record it in design.md under Risks.

## Workflow follow-up

- Run PlatynUI's BareMetal library behind the server and check that a root set with `Set Root` and the default scope `LOCAL` in one test is no longer the root in the next, and that `scope=TEST` ends with the test. Done on 2026-12-12 against its mock tree: behind the server, a `LOCAL` root of a test or a user keyword and a `TEST` root end as in a local run; with `rpc_client_scopes=False`, all three stay.
- Run a library with a library listener that cleans up at the end of a test, such as Browser with its automatic closing, behind the server, and check that it closes what a test opened before the next test. Done on 2026-12-12 with Browser: behind the server, a page that a test opened is closed before the next test, and a context of the suite setup when the suite ends, as in a local run; with `rpc_client_scopes=False`, both stay open.
- Archive the change once CI passes on Linux, macOS and Windows.
