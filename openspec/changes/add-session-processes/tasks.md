# Tasks

Every new test is run against a copy of the package without the part of the change that it covers, and must fail there; the task names that copy. Tests that start real servers clean up before they assert (see the existing tests in `tests/server/test_server_end_to_end.py`), so a failing test does not hang. Each test starts its own server and depends on no other test.

## 1. The capability `shared_execution` and the client's warning

- [ ] 1.1 In `packages/protocol/src/robot_jsonrpcremote_protocol/__init__.py`, add `shared_execution: bool | None = None` to `ServerCapabilities` (design decision 8). In `tests/protocol/test_protocol.py`, add `test_server_capabilities_read_shared_execution` and `test_server_capabilities_without_shared_execution_read_none`, for the two protocol scenarios. Update `docs/src/content/docs/reference/protocol.mdx` with the field and review the protocol package against it. No Robot test: the field shows in Robot Framework only through the client's warning, which 1.3 and 3.4 test. Verify the failures in a copy without the field.
- [ ] 1.2 In `packages/server/src/robot_jsonrpcremote_server/_endpoint.py`, state `shared_execution=True` in the answer to `initialize` when `__main__.py` serves several sessions in one execution, which until group 3 is every server in `tcp` and `pipe-server` mode, and leave it out in `stdio` and `pipe` mode. In `tests/server/test_endpoint.py`, add `test_initialize_states_shared_execution_when_sessions_share_one_execution` and `test_initialize_leaves_shared_execution_out_for_one_session`; in `tests/server/test_server_stdio.py`, add `test_a_stdio_server_states_no_shared_execution`. No Robot test, for the reason of 1.1. Verify the failures in copies that always and that never state the field.
- [ ] 1.3 In `src/JsonRpcRemote/__init__.py`, word the warning after a reconnect by the `shared_execution` of the new session's capabilities instead of `started_server` (design decision 8). Let `tests/fake_server.py` state `shared_execution` on request. In `tests/client/test_client_connect_retry.py`, make `test_reconnect_warning_for_a_global_library_says_its_state_is_kept` use a fake server that states `shared_execution`, and add `test_reconnect_warning_for_a_global_library_on_a_server_without_shared_execution_says_reset`, both for `tcp` and `pipe`. The existing Robot tests `A Reconnect To A Global Library Over TCP Says Its State Is Kept Unless The Server Restarted` in `atests/library/global_library.robot` and `A Reconnect To A Global Library Over Stdio Says Its State Was Reset` and `... Over A Pipe Says Its State Was Reset` in `atests/stdio/connect_retry.robot` and `atests/pipe/connect_retry.robot` cover the client scenarios with real servers; the scenario of a server with a process per session gets its Robot test in 3.4. Verify the failures in a copy that still decides by `started_server`.

## 2. Settings that a session process can take

- [ ] 2.1 In `packages/server/src/robot_jsonrpcremote_server/__main__.py`, split `run()` into parsing the command line into a picklable settings dataclass and serving with it (design decision 4), without changing behavior. In `tests/server/test_server_cli.py`, add `test_the_settings_of_the_command_line_survive_pickling` and `test_serving_with_settings_in_pipe_mode_serves_one_client`. No Robot test: nothing changes that Robot Framework can observe; all suites run in 5.2 as a regression check. Verify the failures in copies whose settings hold an object that pickle cannot copy and that drop `--variablefile`.
- [ ] 2.2 Check `multiprocessing` with `spawn` against the real entry points before group 3 builds on it: a small target in the server package that serves one session in `pipe` mode, started from a server run as `python -m robot_jsonrpcremote_server` and as the console script `robot-jsonrpcremote-server`, on Linux and on the Windows test VM (ask the maintainer to start it). Record the result in design.md under decision 3. In `tests/server/test_session_processes.py`, add `test_a_spawned_session_process_serves_one_client`, run by CI on Linux, macOS and Windows.

## 3. A process per session

- [ ] 3.1 Add `--session-processes` / `--no-session-processes` with `ROBOT_JSONRPC_SESSION_PROCESSES` to `build_arg_parser()`, built like `--pickles` and `--object-access`, with the truth values and a usage error that names the variable, reusing `_truth_value()`, which takes the name of its variable (design decision 9). Let `_endpoint.py` state `shared_execution` only in `tcp` and `pipe-server` mode with `--no-session-processes`. In `tests/server/test_server_cli.py`, add `test_session_processes_are_on_by_default`, `test_no_session_processes_turns_them_off`, `test_the_environment_turns_session_processes_off`, `test_the_command_line_takes_precedence_over_the_environment` and `test_a_value_that_is_no_truth_value_is_a_usage_error`. No Robot test here: the option is a command line of the server; its effect is tested in 3.2 to 3.4. Verify the failures in copies without the option and with `ROBOT_JSONRPC_PICKLES` read instead.
- [ ] 3.2 In a new module `packages/server/src/robot_jsonrpcremote_server/_sessions.py`, with its use in `__main__.py`: in `tcp` and `pipe-server` mode with session processes, run the event loop in the main thread without Robot Framework (design decision 6); for each connection, start a session process with `spawn` in a worker thread, connect it over a private pipe as `create_pipe_subprocess()` does, relay the bytes both ways with back-pressure, close the session's side when the client's side ends and the client's connection when the session's side ends (design decisions 2 to 4); log the start and the end of each session with its number, and prefix the log lines of a session process with it (design decision 7); close the client's connection and log an error when a session process ends before it connects. In `tests/server/test_session_processes.py`, for `tcp` and `pipe-server` mode, add:
  - `test_two_clients_do_not_wait_for_each_other`, with a keyword that sleeps for 3 seconds;
  - `test_each_session_has_its_own_global_library`;
  - `test_each_session_has_its_own_module_state`;
  - `test_a_session_process_ends_when_its_client_ends_the_session` and `test_a_session_process_ends_when_its_client_disconnects`, both with a new client served afterwards;
  - `test_the_server_states_no_shared_execution_with_session_processes`;
  - `test_a_session_process_that_ends_before_it_connects_closes_the_connection`;
  - `test_the_log_names_each_session`.

  Verify the failures in copies that serve the sessions in the main process, that never close the session's side, and that do not wait for the session process to connect.
- [ ] 3.3 Call the `close` method of the listeners of a session's libraries when its session process ends, if Robot Framework does not do so at the end of the session's execution already. In `tests/server/test_session_processes.py`, add `test_the_listener_of_a_global_library_is_closed_with_its_session`. Verify the failure in a copy whose session process exits without ending its Robot Framework execution.
- [ ] 3.4 Add `session_processes` to `start_jsonrpc_server` in `atests/resources/ServerControl.py`. Start the server of `atests/library/global_library.robot` with `session_processes=${False}` and keep its tests, which cover the renamed `GLOBAL` requirements. Add `atests/library/session_processes.robot`, with a server of its own on a free port of the suites, and these tests:
  - `Each Session Has Its Own Global Library`, with two nested runs of `atests/_nested/counters.robot` expecting `GLOBAL:1` each;
  - `The Listener Of A Global Library Is Closed With Its Session`, with the events file of `GlobalCounterLib`;
  - `Two Clients Do Not Wait For Each Other`, with a nested run started in the background with the Process library that calls a keyword sleeping for 3 seconds, while the suite's own call returns first;
  - `A Reconnect To A Global Library Over TCP Says Its State Was Reset`, for the client scenario of a server with a process per session.

  Verify that each test fails against the code without this change, and the reconnect test also in the copy of 1.3.
- [ ] 3.5 Update `docs/src/content/docs/guides/several-libraries.mdx` (the section on one Robot Framework execution for all sessions becomes one on session processes and `--no-session-processes`), `docs/src/content/docs/guides/sessions.mdx` (What a new session keeps), `docs/src/content/docs/guides/lost-connections.mdx` (the warning for `GLOBAL` libraries), `docs/src/content/docs/reference/server.mdx` (the option and its variable, Robot Framework on the server, variable files per session process, the log) and `docs/src/content/docs/roadmap.mdx` (a Robot Framework process per session moves to available). Review the implementation against the pages. The runnable examples in `docs/examples/` need no change; `uv run --all-packages pytest tests/docs/test_docs_examples.py` runs them in 5.3.

## 4. Stopping with session processes

- [ ] 4.1 Give each session process a stop channel and stop as design decision 5 gives it: on SIGTERM or SIGINT, the main process stops accepting, sends `stop` to each session process, relays until each session's side ends, waits for the session processes and exits with exit code 0; a session process ignores SIGINT until Robot Framework's handler is in place, and stops on `stop` or on the end of its stop channel. In `tests/server/test_session_processes.py`, add:
  - `test_sigterm_closes_every_session_and_exits`, with two idle sessions (POSIX);
  - `test_a_running_keyword_delivers_its_result_when_the_server_stops`, with another idle session (POSIX);
  - `test_a_request_that_arrives_after_the_stop_began_is_rejected_in_a_session_process` (POSIX);
  - `test_sigint_to_the_process_group_stops_the_server_and_its_sessions`, as Ctrl+C in a terminal does (POSIX);
  - `test_killing_the_server_ends_its_session_processes`, with `Popen.kill()`, on every platform.

  Parametrize the existing stop tests in `tests/server/test_server_end_to_end.py` and `tests/server/test_server_pipe.py` over both modes, so that the unchanged stop requirements are checked with `--no-session-processes` too. `atests/connection/shutdown.robot` and `atests/connection/shutdown_with_clients.robot` now run against session processes; add `Stopping With Two Sessions Closes Both And Exits` to `shutdown_with_clients.robot`. Verify the failures in copies that stop a session by closing its input, that terminate the session processes, and that make them daemonic.
- [ ] 4.2 Update the section Stopping the server of `docs/src/content/docs/reference/server.mdx` with how session processes stop, and review the implementation against it.

## 5. Integration checks

- [ ] 5.1 Run `uv run ruff check .`, `uv run ruff format --check .` and `uv run mypy`, and verify that they pass.
- [ ] 5.2 Run `uv run --all-packages pytest` and `uv run --all-packages robotcode run`, and verify that all unit tests and all Robot suites pass; also with `--randomize tests` for the new suites.
- [ ] 5.3 Run `npm run build` in `docs/` and `uv run --all-packages pytest tests/docs/test_docs_examples.py`, and verify that the site builds without broken links and the examples pass.
- [ ] 5.4 Run `tests/server/test_session_processes.py` and the suites `atests/library/session_processes.robot` and `atests/connection/` on the Windows test VM (ask the maintainer to start it), and verify that they pass.

## Workflow follow-up

- Archive the change once CI passes on Linux, macOS and Windows.
- Update `mirror-client-scopes`: its proposal names this change as the one that brings a process per session, and it states what happens with `--no-session-processes`.
- Mark SERVER-13 done in the backlog and update SERVER-5 and SERVER-9 there.
