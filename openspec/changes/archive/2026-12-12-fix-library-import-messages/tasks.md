# Tasks

The unit tests run over the protocol against a real server, in `tests/server/test_server_end_to_end.py`, with libraries that its fixture `library_directory` writes: `ImportWarningLib` (a warning at the import of its module, a warning, an INFO and a DEBUG message in its constructor), `FailingImportLib` (a warning in its constructor, then an exception), `BrokenKeywordLib` (a keyword that gives a type to an argument that it does not have, which Robot Framework 7.2 to 7.5 all refuse; an embedded argument with the pattern `[`, the first idea, Robot Framework 7.2 accepts), and `CountingTestLib`, `CountingSuiteLib`, `CountingGlobalLib`, `CountingListenerLib` and `SharedCountingLib`, whose constructors count their calls in a class attribute and which have a keyword `Instances` that returns the count; `CountingListenerLib` has the scope `TEST` and a listener that records `end_test`. Every new test is run against a copy of the server without the part of the change that it covers, and must fail there; the task names that copy.

## 1. Warnings and errors of an import reach the client

- [x] 1.1 In `_runner.py`, let the flag that `_report` sets for a report of the client's scopes stand for every command whose messages of the hook `message` go to its client, and set it while an import command runs, with the same filter and the same guard against a message that `log_message` has forwarded (design decision 1). In `tests/server/test_server_end_to_end.py`, add, against a server without libraries:
  - `test_a_warning_in_the_constructor_reaches_the_importing_client`, with the level `WARN` and the message, before the answer to the import;
  - `test_a_warning_at_the_import_of_the_module_reaches_the_importing_client`;
  - `test_an_error_about_a_keyword_that_robot_framework_cannot_create_reaches_the_client`, a message at `ERROR` that starts with `Error in library 'BrokenKeywordLib': Adding keyword`;
  - `test_messages_of_an_import_below_warn_stay_on_the_server`, with a client at `DEBUG`, which gets neither the INFO nor the DEBUG message of the constructor nor a message that starts with `Imported library`;
  - `test_the_warning_of_an_import_that_fails_comes_before_the_error`;
  - `test_only_the_importing_client_gets_the_warnings_of_an_import`, with two clients of a server started with `--no-session-processes` and without libraries, a new module fixture.

  Verify the failures in copies that do not set the flag during an import, that forward every level, and that schedule the messages after the command's future is done.

## 2. No more instances than a local import creates

- [x] 2.1 In `_robot_import_library`, import with `IMPORTER.import_library` without an alias, make the copy for the token without reading the `instance` property, call `LOGGER.library_import`, store the copy under the token and call `start_suite()` of its scope manager, without `start_test()` (design decision 2). In `tests/server/test_server_end_to_end.py`, add:
  - `test_an_import_creates_a_library_with_the_scope_test_twice`, where two calls of a keyword run in the same instance;
  - `test_an_import_creates_a_library_with_the_scope_suite_twice`;
  - `test_an_import_creates_a_library_with_the_scope_global_once`;
  - `test_the_listener_of_a_library_with_the_scope_test_hears_the_end_of_a_test`, with three instances and `end_test` heard after a report of the end of a test;
  - `test_a_global_library_in_one_execution_is_created_once_for_two_clients`, with `SharedCountingLib` and the fixture of 1.1.

  The tests of `fix-server-library-import` (finalizing a library, its listener's `close`) and `test_with_one_execution_sessions_share_a_global_library` of `tests/server/test_session_processes.py` stay as they are and must still pass. Verify the failures in copies that import with the token as the alias (the code before this change), that copy the library with `TestLibrary.copy`, and that still call `start_test()`.

## 3. Robot tests

- [x] 3.1 Add `atests/library/import_messages.robot`, which starts a server of its own on port 8298 with `ImportWarningLib`, `BrokenKeywordLib` and `CountingTestLib` from `atests/libraries/`, where `ImportWarningLib` has the scope `GLOBAL`, so that it warns once, with these tests:
  - `A Warning At The Import Of A Remote Library Is An Execution Error`, with a nested run of `atests/_nested/import_messages.robot` whose execution errors hold the warning of the constructor once and that of the module once;
  - `An Error About A Keyword That Robot Framework Cannot Create Is An Execution Error`, in the same nested run, named after the library;
  - `A Remote Library With The Scope TEST Is Created Twice At Its Import`, which imports `CountingTestLib` and reads `Instances`.

  Run the suite also with `--randomize tests`. Verify that each test fails in the copy of 1.1 or 2.1 that its behavior comes from.

## 4. Docs

- [x] 4.1 Update `docs/src/content/docs/reference/server.mdx` (section "Robot Framework on the server") with the warnings and errors of an import, which appear among the execution errors of the client's run as those of a local library, and with how often an import creates the instance of a library of each scope; and `docs/src/content/docs/roadmap.mdx`, whose bullet on log messages names the warnings and errors of an import. Review the implementation against the pages, and run `npm run build` in `docs/` without broken links.

## 5. Integration checks

- [x] 5.1 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run mypy --platform win32`, and verify that they pass.
- [x] 5.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [x] 5.3 Run the tests of 1.1 and 2.1 with `uv run --all-packages --with robotframework==7.2`, `~=7.3.0` and `~=7.4.0`, since the import uses Robot Framework's internals, and verify that they pass.

## Workflow follow-up

- Run the new tests on the Windows test VM before archiving. Done on 2026-12-12: `tests/server/test_server_end_to_end.py` with 167 passed and 1 skipped, and `atests/library/import_messages.robot` and `atests/library/scopes.robot` with 22 of 22.
- Archive the change once CI passes on Linux, macOS and Windows.
