# Proposal

## Why

Libraries tie state to the scopes of a Robot Framework run. Some keep it in Robot Framework's variable scopes: `Set Test Variable`, `VAR ... scope=TEST`, or a library's own keywords with a scope argument, such as PlatynUI's `Set Root` and `Set Query Settings` with `LOCAL`, `TEST`, `SUITE`, `SUITES` or `GLOBAL`. Others act when a scope starts or ends, through a library listener: a library can close the browser or the pages that a test opened when the test ends, or take a screenshot of a test that failed. Locally, a value set for a test ends with that test, and a library listener gets `end_test` when the test ends.

On the server, every keyword of every client runs inside one internal keyword of one internal test of one internal suite. Every variable scope there lasts until the session ends, so `LOCAL`, `TEST` and `SUITE` all mean "for the rest of the session". With BareMetal behind the server, a root that the first test sets with the default scope `LOCAL` is still the root in the second test; checked against BareMetal with its mock. A library listener on the server hears only the internal suite and test and the remote keywords; it never learns that a test of the client ended. A suite that relies on scopes or on a library listener behaves differently remotely, without an error.

## What Changes

- **The client reports its scopes:** `JsonRpcRemote` reports the start and the end of every suite, test and user keyword of the run to the server, as the requests `robot/start_scope` and `robot/end_scope`, and waits for each answer. A start carries the kind of the scope, the id of its result, its name and full name, its documentation, tags, source and line, and for a keyword its arguments as written and whether it is a setup, a teardown or a keyword. An end carries the id, the status, the message and the start and end time.
- **What the server does with them is its own matter.** The Python server does two things with them:
  - **Variable scopes:** it starts and ends Robot Framework's variable scopes of suites, tests and keywords with the client's, so that `Set Test Variable` on the server lasts as long as the client's test, a local variable as long as the client's user keyword, and `${TEST NAME}` and `${SUITE NAME}` on the server are those of the client. The variables of an ended scope go at once, in the runner thread.
  - **Library listeners:** it calls the listeners of the session's libraries for the start and end of the client's suites, tests and user keywords, with Robot Framework's model objects built from what the client sent, status and message included. Since the client waits, a listener that cleans up at the end of a test is done before the next test starts.
- **Only where both sides agree:** the server offers it as `client_scopes` in its answer to `initialize`, and the client reports only to a server that offers it. The Python server offers it when each session has a Robot Framework execution of its own, as in a session process or a server for one session, unless it was started with `--no-client-scopes` or `ROBOT_JSONRPC_CLIENT_SCOPES`. A server started with `--no-session-processes` does not offer it, nor does a server in another language that does not know the requests. On the client, the import argument `rpc_client_scopes`, on by default, turns the reports off for one library.
- **A session learns the scopes that run already:** before its first report or request, the client reports to a new session, after an import or a reconnect, every suite and test that runs, outermost first, and every user keyword that started since the library was imported.
- **Scopes end with the session:** each session starts with fresh scopes on the server and ends them at its end. A variable that a library sets for a suite, for the suites below it or globally lasts at most as long as the session; with `rpc_scope=TEST`, not past the test.
- **Tests:** unit tests of the reports on the client and of the variable scopes and listeners on the server; Robot tests with a library that sets and reads variables of each scope and records its listener's events, of `rpc_client_scopes`, `--no-client-scopes` and `--no-session-processes`, and with BareMetal's `Set Root` as the motivating case where it can run.
- **Docs:** the guide Sessions and rpc_scope says how scopes and library listeners behave on the server, that scopes end with the session, and when the server does not follow them; the protocol page describes the requests and `client_scopes`; the references Library and Server describe `rpc_client_scopes` and `--no-client-scopes`; the roadmap lists it.

Assumptions recorded for review:

- Robot Framework gives each suite, test and keyword call a result id that is unique within a run, also for calls inside loops, such as `s1-t1-k1-k1-k1`; checked with Robot Framework 7.2.
- The listener's parent chain reaches the outermost suite also when `JsonRpcRemote` is imported in an inner suite; checked with Robot Framework 7.2.
- Robot Framework's `VariableScopes` has `start_suite`, `start_test` and `start_keyword` with their `end_*`, in 7.2 to 7.5.1.
- `Output.start_suite`, `start_test` and `start_user_keyword` with their `end_*` of the current execution context pass events on to the listeners of the libraries of the current suite scope, through `LOGGER`; seen in Robot Framework 7.5.

Out of scope: reporting library keywords, control structures and log messages of the client, which a library listener gets locally too; bringing back to the client what a listener on the server changes in a result, such as a status; following other automatic variables than `${TEST NAME}` and `${SUITE NAME}`, such as `${OUTPUT DIR}` or `${TEST TAGS}`; keeping variables of the server across sessions of the same run; following the client's scopes on a server with `--no-session-processes`.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `protocol`: adds the requests `robot/start_scope` and `robot/end_scope` with their params, and the field `client_scopes` of `ServerCapabilities`.
- `client`: adds reporting the start and end of the run's suites, tests and user keywords to a server that offers it, with what a new session must learn first, and the import argument `rpc_client_scopes`.
- `server`: adds following the client's scopes with Robot Framework's variable scopes and setting `${TEST NAME}` and `${SUITE NAME}`, calling the listeners of the session's libraries for them, ending the scopes with the session, offering `client_scopes`, and the option `--no-client-scopes` with `ROBOT_JSONRPC_CLIENT_SCOPES`.

## Impact

- **Code:** the requests, their params and the capability in the protocol package's `__init__.py`; the client's listener methods, the reports and the import argument in `src/JsonRpcRemote/__init__.py`; the endpoint and the runner in `packages/server/src/robot_jsonrpcremote_server/` (`_endpoint.py`, `_runner.py`), which follow the scopes and call the listeners in the runner thread, and the option in `__main__.py` and `_settings.py`.
- **Wire format:** two requests and one field of `ServerCapabilities`. A server without the field gets no reports.
- **Performance:** each report is a round trip, for every suite, test and user keyword of the run and for every session that follows them, about 0.35 ms on Linux on the same machine, about as long as the call of a remote keyword, and more over a network. `rpc_client_scopes` and `--no-client-scopes` turn it off.
- **Builds on:** `add-session-processes`, which runs each session in a Robot Framework process of its own, and `add-remote-object-access`; both are archived.
- **Users:** suites whose remote libraries use variable scopes, such as BareMetal's `Set Root`, or library listeners, such as a library that closes what a test opened, behave remotely as locally.
