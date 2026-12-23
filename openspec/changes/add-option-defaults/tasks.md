# Tasks

The unit tests go into a new file, `tests/client/test_client_option_defaults.py`, against the fake server, with a fixture that removes the six variables from the environment of the test first. Every new test is run against copies of the client without the part of the change that it covers, and must fail there; the tasks name these copies. Run each copy from a folder of its own, since `python -m` puts the current folder first on the module search path.

## 1. Defaults from the environment

- [x] 1.1 Give the six options the default `None`, and resolve them with `_option()` and the converters `_time_option`, `_scope_option` and `_truth_option` (design decisions 2 and 3). Add:
  - `test_without_variables_the_built_in_defaults_apply`;
  - `test_each_option_takes_its_default_from_the_environment`, with all six variables;
  - `test_an_option_of_the_import_takes_precedence_over_the_environment`, with all six;
  - `test_an_option_of_the_import_takes_precedence_over_an_invalid_environment`;
  - `test_truth_values_in_the_environment`, parametrized with `true`, `YES`, `on`, `1`, `false`, `No`, `off`, `0`, `none` and an empty text;
  - `test_an_invalid_value_in_the_environment_fails_the_import_before_connecting`, parametrized with the six variables and the value `maybe`, which checks the name of the variable, the value and that the fake server got no connection.
  - after the review of the implementation: `test_none_in_the_import_counts_as_not_given`, `test_a_number_in_the_import_is_a_truth_value` and `test_pickles_turned_off_in_the_environment_are_not_stated_in_the_handshake`. No Robot test for `none`, `${0}` and `${1}` in an import: Robot Framework turns them into `None`, `0` and `1`, which these tests pass.

  Verify the failures in the unchanged client and in copies that read the environment first, that name the option instead of the variable, that take the text of a truth value as it is, that accept a text that is no truth value, that refuse numbers, and that take `None` in an import as off. The existing tests of the options in `tests/client/test_client_connect_retry.py` and `tests/client/test_client_session.py` must still pass.
- [x] 1.2 Add `atests/library/option_defaults.robot`, with a server of its own on port 8299 for `SessionValueLib`:
  - `The Environment Sets The Scope Of Imports That Give None`, which sets `ROBOT_JSONRPC_SCOPE` to `TEST`, removes it in its teardown, and runs the new `atests/_nested/option_defaults.robot`: its suite setup remembers a value with an import without options and with one with `rpc_scope=SUITE`, and its test finds it only with the second;
  - `An Invalid Value In The Environment Fails The Import With The Name Of The Variable`, with `ROBOT_JSONRPC_TIMEOUT` set to `soon`, which its teardown removes.

  Run each test of the suite on its own, too. Verify that both fail with the unchanged client, and the first in the copy that reads the environment first.
- [x] 1.3 Update the documentation. In `docs/src/content/docs/reference/library.mdx`, add the variables to the column of the defaults, as the server reference does, and a section "Defaults for all imports" with the precedence, the moment at which the client reads them, the truth values, and the `[env]` table of a `robot.toml` as an example. In `docs/src/content/docs/guides/lost-connections.mdx`, say how to turn connect retry on for all imports. In `docs/src/content/docs/reference/server.mdx`, say that the client reads `ROBOT_JSONRPC_PICKLES` and `ROBOT_JSONRPC_CLIENT_SCOPES`, too, and that a server that it starts inherits them. Add the defaults from the environment to the client in `docs/src/content/docs/roadmap.mdx`. No new runnable example: the variables are set outside the suites. Run `npm run build` in `docs/` without broken links, and review the implementation against the pages.

## 2. Integration checks

- [x] 2.1 Run `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run mypy --platform win32`, and verify that they pass.
- [x] 2.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass.
- [x] 2.3 Run `tests/client/test_client_option_defaults.py` with Robot Framework 7.2, 7.3 and 7.4 (`uv run --all-packages --with robotframework==7.2`, `~=7.3.0`, `~=7.4.0`), since Robot Framework converts the values, and verify that it passes.

## Workflow follow-up

- Run the new unit tests and `atests/library/option_defaults.robot` on the Windows test VM before archiving; names of environment variables ignore the case there. Done on 2026-12-22: `tests/client/test_client_option_defaults.py` with `tests/client/test_client_connect_retry.py`, 72 passed, and `atests/library/option_defaults.robot` with 2 of 2; then all of `tests/client/`, 332 passed and 1 skipped, all Robot suites, 348 tests without a failure and 8 skipped, and, after the fixes of the review, the 26 tests of `test_client_option_defaults.py`.
- Archive the change once CI passes on Linux, macOS and Windows.
