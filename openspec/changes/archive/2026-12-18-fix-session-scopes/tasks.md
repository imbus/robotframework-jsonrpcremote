# Tasks

The unit tests run small suites against the fake server with the helpers `_run` and `_suite` of `tests/client/test_client_scopes.py`, and go into that file, in a section of their own. Their nested suites are an `__init__.robot` and the suites `a.robot` and `b.robot` below it, which import `JsonRpcRemote` with the same arguments; the suite setup and teardown and the tests call `Echo` with a word that names the call. Every new test is run against copies of the client without the part of the change that it covers, and must fail there; the tasks name these copies. Run each copy from a folder of its own: `python -m` puts the current folder first on the module search path, so a run from the repository or from another copy would test the wrong client.

## 1. A session belongs to its suite or test

- [x] 1.1 Add `_SessionSlot` with `owner`, `session`, `used`, `loss` and `incompatible`, and the list `_slots` in place of `__session`, with the lookup, the passing on of an unused slot and the end of the slots whose owner no longer runs (design decisions 1, 2 and 3). Move `loss` and `_incompatible` into the slot and keep `_Outage` at the client (decision 4). `_stop_session()` ends all slots. In the existing tests, let the three helpers `_session()` of `test_client_session.py`, `test_client_connect_retry.py` and `test_client_values.py` return the session of the innermost slot, and give the three calls of `_end_test()` and `_end_suite()` with mocks a result object of a test or suite inside an outer `robot.result.TestSuite`. Let `tests/fake_server.py` record the number of the connection, from 1, of each entry in `requests`. Add:
  - `test_an_outer_suite_keeps_its_session_and_the_suites_below_get_their_own`, with the connections 1, 2, 3 and 1 for the setup, the two tests and the teardown;
  - `test_the_session_of_an_inner_suite_ends_before_the_next_suite_starts`, by the order of `robot/initialize` and `robot/finalize_library` with their connections;
  - `test_the_suite_setup_and_teardown_share_a_session_with_rpc_scope_test`;
  - `test_a_global_session_serves_the_outer_suite_and_those_below`;
  - `test_the_first_test_runs_in_the_session_of_the_import`, with `rpc_scope=TEST`, no setup and two connections for two tests;
  - `test_the_first_suite_runs_in_the_session_of_an_import_that_no_keyword_used`, with two connections for two suites;
  - `test_a_session_started_after_the_end_of_a_test_does_not_reach_the_next_test`, with a library imported after `JsonRpcRemote` whose listener runs `Echo` in `end_test` of the first test, and with the finalizing of that session before the first call of the second test.

  Verify the failures in the unchanged client and in copies that pass on every slot, used or not; that pass on none; that end all slots when one ends; that treat `GLOBAL` as `SUITE`; and that do not end stale slots before a call.
- [x] 1.2 Add the tests of a loss to the same section:
  - `test_a_loss_in_an_outer_suite_does_not_reach_the_suites_below`, where the connection is reset during the call of the setup, without connect retry, and the teardown expects the lost-connection error;
  - `test_a_loss_before_the_first_call_of_an_outer_suite_does_not_reach_the_suites_below`, where the connection is reset at the first `robot/start_scope`;
  - `test_the_warning_of_a_reconnect_appears_in_the_suite_that_lost_its_session`, with a window of 50 milliseconds in which the attempt of the setup is reset after 300 milliseconds (`Delayed`), so that it makes exactly one attempt; the only warning is under the suite teardown;
  - `test_a_changed_library_definition_in_an_outer_suite_does_not_reach_the_suites_below`, with a scripted answer to the second import.

  Verify the failures in the unchanged client (the first test) and in copies that set `used` only after the session was looked up (the second), that give a new slot the `loss` of the slot around it (the third), and that give it its `incompatible` (the fourth).
- [x] 1.3 Add the Robot tests to `atests/library/rpc_scope.robot`, with nested runs on its server, as the existing ones:
  - `A Suite Below Another One Does Not See The State Of The Outer Suite` and `A GLOBAL Session Lasts From The Outer Suite To The Suites Below`, with the new folder `atests/_nested/suite_sessions/`: its `__init__.robot` remembers a value in the suite setup and recalls it in the suite teardown, and its `inner.robot` expects `${EXPECTED}`;
  - `The State Of A Suite Setup Does Not Reach The Tests With rpc_scope=TEST`, with the new `atests/_nested/suite_setup.robot`.

  Verify that the first and the third fail with the unchanged client, and the second in the copy that treats `GLOBAL` as `SUITE`.
- [x] 1.4 Update the documentation: in `docs/src/content/docs/guides/sessions.mdx`, the table of when a session ends, the section "When a session starts" with suites inside a suite and with suite setups under `rpc_scope=TEST`, and that two sessions of an import can be open at once, so that a server which serves one connection at a time needs `rpc_scope=GLOBAL`; in `docs/src/content/docs/reference/library.mdx`, the row of `rpc_scope`; in `docs/src/content/docs/guides/lost-connections.mdx`, that a loss concerns the suite or test of its session. Give `docs/examples/rpc-scope/counter.robot` a suite setup that calls `Increment`, and say on the page why the first test still counts from one. `tests/docs/test_docs_examples.py::test_rpc_scope` runs the example; verify that it fails with the unchanged client. The roadmap already lists sessions per test, suite and run, and stays as it is. Run `npm run build` in `docs/` without broken links, and review the implementation against the pages.

## 2. Reports and remote objects

- [x] 2.1 Let `_report_scopes()` report to the slot of the scope of the event, and for an end to that of the scope that ends (design decision 5). Add `test_the_session_of_an_outer_suite_hears_nothing_of_the_suites_below`, where the first session gets the start and end of the outer suite only, and the second the starts of both suites and of its test, and the ends of its test and its suite. Verify the failure in a copy that reports to the innermost slot. The existing tests of the file and `atests/library/scopes.robot` must still pass. Update the paragraph on the reports in `docs/src/content/docs/reference/protocol.mdx`: a client may hold several sessions at once, and each gets the reports of the suite or test that runs in it. No new Robot test: which session gets a report shows only in the messages on the wire.
- [x] 2.2 Change the message of `_ForeignRemoteObjectError` (design decision 6). Update the text in `test_a_remote_object_of_another_import_fails_before_it_is_sent` of `tests/client/test_client_values.py` and in `A Remote Object Of Another Import Fails` of `atests/values/references.robot`. Add to that suite `A Remote Object Of The Suite Setup Fails In A Test With rpc_scope=TEST`, with a nested run of the new `atests/_nested/references/suite_setup_object.robot`, whose suite setup keeps a cart in a suite variable and whose tests expect the error when they pass it to a keyword, and read its attribute `name`. Verify that it fails with the unchanged client, where the first test can pass the cart. Update the passages on remote objects of other sessions in `docs/src/content/docs/reference/library.mdx` and `docs/src/content/docs/guides/values-and-types.mdx`.

## 3. Integration checks

- [x] 3.1 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run mypy --platform win32`, and verify that they pass.
- [x] 3.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [x] 3.3 Run `tests/client/test_client_scopes.py` with Robot Framework 7.2, 7.3 and 7.4 (`uv run --all-packages --with robotframework==7.2`, `~=7.3.0`, `~=7.4.0`), since the owners are its result objects, and verify that it passes.

## Workflow follow-up

- Run `tests/client/test_client_scopes.py` and `atests/library/rpc_scope.robot` on the Windows test VM before archiving. Done on 2026-12-18: all of `tests/client/` with 312 passed and 1 skipped, the Robot suites `library/rpc_scope`, `library/scopes`, `values/references`, `connection/`, `stdio/scope` and `pipe/scope` with 88 of 88, and the examples `rpc-scope` and `scopes` of the documentation.
- Archive the change once CI passes on Linux, macOS and Windows, before `share-sessions` is planned. CI passed on 2026-12-18, with all 60 runs of the test matrix.
