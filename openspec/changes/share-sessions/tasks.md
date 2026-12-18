# Tasks

This change comes after `add-option-defaults`. The unit tests go into a new file, `tests/client/test_client_shared_sessions.py`, and run small suites against the fake server, which offers `client_scopes`; their suites import `LibA` and `LibB` with the same URI as `A` and `B`. Every new test is run against copies of the client without the part of the change that it covers, and must fail there; the tasks name these copies. Run each copy from a folder of its own, since `python -m` puts the current folder first on the module search path.

## 1. A session for several imports

- [ ] 1.1 Add `_Library`, and let `_Session` take one at its start, import further ones with `import_library()`, and keep the token and the definition of each. Let the client endpoint finalize all tokens in reverse order (design decision 3). Update the calls of `_Session(...)` in `tests/client/test_client_session.py` and `tests/client/test_client_connection.py`, and verify that all tests of `tests/client/` pass.
- [ ] 1.2 Add `_SessionOptions` and `_Sessions`, move the slots, connect retry, the outage, the log sink, the user keywords and the reports there, share it between the imports of a run, and add the option `rpc_session` (design decisions 1, 2, 4 and 7). Move the helpers of `tests/client/test_client_scopes.py` that run a suite and read its reports into a module of `tests/`, for both files. Update the tests of `tests/client/` that read the options, the slots or `_connect` of the client. Add:
  - `test_two_imports_share_a_session`, which checks one connection, two imports, the token of each call, both libraries finalized in reverse order and one `robot/shutdown`;
  - `test_imports_share_whatever_the_spelling_of_an_option`;
  - `test_an_import_with_another_option_has_its_own_session`, parametrized with the six options of the spec and `rpc_session`;
  - `test_a_test_imports_only_the_libraries_that_it_calls`, with `rpc_scope=TEST`;
  - `test_the_imports_of_an_inner_suite_share_its_session_and_not_the_outer_one`;
  - `test_a_second_run_in_the_process_has_its_own_sessions`, with `robot.run` twice in one process, without the garbage collector;
  - `test_two_clients_outside_a_run_have_their_own_sessions`, with two `JsonRpcRemote` objects in the test;
  - `test_rpc_session_does_not_reach_the_remote_library`;
  - `test_a_session_of_two_imports_gets_each_scope_once`, with a user keyword that calls both;
  - `test_an_import_in_a_user_keyword_does_not_end_its_report`.

  Verify the failures in the unchanged client and in copies that share nothing, that compare only the URI, that ignore the run, that share outside a run, that keep a user keyword once per client, and that finalize only the last library.
- [ ] 1.3 Add `atests/library/shared_sessions.robot`, with a server of its own on port 8300 for `ReferencesLib`, `ScopesLib` and a new `atests/libraries/CheckoutLib.py`, whose keywords count the items of a cart, read a variable of the server and return the id of their process. The suite setup imports the three libraries with the same URI. The tests:
  - `A Remote Object Goes To Another Library Of The Session`;
  - `A Test Variable Of One Library Is Seen By Another`, set with `ScopesLib`;
  - `An Import With Its Own rpc_session Runs In Another Process`, which also gets the error for a cart of the shared session;
  - `A Refused Import Leaves The Other Libraries Usable`.

  Give the second import of `atests/pipe/lost_connection.robot` an `rpc_session` (design decision 6). In `atests/values/references.robot`, let `A Remote Object Of Another Import Fails` use `rpc_session` instead of another `rpc_scope`. Run each new test on its own, too. Verify that the first two fail with a client that shares nothing, and the third with one that ignores `rpc_session`.
- [ ] 1.4 Add `test_two_libraries_of_a_session_run_their_own_keywords` and `test_finalizing_one_library_leaves_the_other_of_the_session` to `tests/server/test_server_end_to_end.py`, with `server_with_two_libraries`, for the requirement of the protocol. The server does not change, so they pass at once; verify that the second fails in a copy of the server whose `finalize_library` finalizes every library of the connection.
- [ ] 1.5 Update the documentation:
  - `docs/src/content/docs/guides/several-libraries.mdx`: which imports share a session, that their libraries work together, and `rpc_session` to keep one apart, with a new runnable example in `docs/examples/shared-session/`: a library whose keyword returns a basket that stays on the server, a second one that takes it, and a suite that uses both; add `test_shared_session` to `tests/docs/test_docs_examples.py`;
  - `guides/sessions.mdx`, whose first sentence says that a session has one library, and `guides/transports.mdx`, where each session of a command starts a server: one for all imports that share it;
  - `guides/values-and-types.mdx` and `reference/library.mdx`: remote objects of other libraries of the session, and the option `rpc_session`;
  - `reference/protocol.mdx`: several imports in a session;
  - `roadmap.mdx`: several libraries over one connection move from planned to available; progress messages stay planned.

  Run `npm run build` in `docs/` without broken links, verify that the example fails with the unchanged client, and review the implementation against the pages.

## 2. Failures in a shared session

- [ ] 2.1 Keep the loss and a changed definition by library in the slot, and handle a further import that fails (design decisions 5 and 6). Add:
  - `test_a_refused_import_leaves_the_session_to_the_other_library`;
  - `test_the_second_import_starts_a_session_after_the_first_was_refused`;
  - `test_an_import_without_an_answer_leaves_the_session_to_the_other_library`, with connect retry and `rpc_timeout=0.5`;
  - `test_a_lost_connection_fails_the_calls_of_both_libraries`, without connect retry and with one connection;
  - `test_a_library_imported_after_a_loss_fails_to_import`, without connect retry;
  - `test_a_reconnect_imports_each_library_again_with_a_warning_of_its_own`, with two connections and two warnings;
  - `test_a_server_that_stops_during_the_second_import_is_connected_again`, with the code `SHUTTING_DOWN`;
  - `test_a_changed_definition_of_one_library_leaves_the_other_usable`, with two connections.

  Verify the failures in copies that take a timeout of an import for a loss, that do not repeat an import that the server refused because it stops, that keep the loss only for the library of the call, and that close the session for a changed definition of one library. No new Robot test: the failures need scripted answers of the server, and the Robot suites of lost connections cover the messages.
- [ ] 2.2 Update `docs/src/content/docs/guides/lost-connections.mdx`: a lost connection concerns every library of the session, the client connects once, and each library warns at its next call. Run `npm run build` in `docs/`, and review the implementation against the page.

## 3. Integration checks

- [ ] 3.1 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run mypy --platform win32`, and verify that they pass.
- [ ] 3.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [ ] 3.3 Run `tests/client/test_client_shared_sessions.py` and `tests/client/test_client_scopes.py` with Robot Framework 7.2, 7.3 and 7.4 (`uv run --all-packages --with robotframework==7.2`, `~=7.3.0`, `~=7.4.0`), and verify that they pass.

## Workflow follow-up

- Run `tests/client/`, `atests/library/shared_sessions.robot` and the suites in `atests/pipe/` and `atests/stdio/` on the Windows test VM before archiving.
- Archive the change once CI passes on Linux, macOS and Windows.
