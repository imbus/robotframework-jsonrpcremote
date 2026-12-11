# Proposal

## Why

Libraries keep state in Robot Framework's variable scopes: `Set Test Variable`, `VAR ... scope=TEST`, or a library's own keywords with a scope argument, such as PlatynUI's `Set Root` and `Set Query Settings` with `LOCAL`, `TEST`, `SUITE`, `SUITES` or `GLOBAL`. Locally, a value set for a test ends with that test, and one set in a user keyword ends with that keyword.

On the server, every keyword of every client runs inside one internal keyword of one internal test of one internal suite. Every scope there lasts until the server stops, so `LOCAL`, `TEST` and `SUITE` all mean "for the rest of the session". With BareMetal behind the server, a root that the first test sets with the default scope `LOCAL` is still the root in the second test; checked against BareMetal with its mock. A suite that relies on scopes behaves differently remotely, without an error.

## What Changes

- **The scope path travels with each request:** every request that runs library code on the server — `robot/run_keyword`, and the object requests of `add-remote-object-access` — carries `scope`, the client's current path. It runs from the outermost suite through the test to the innermost running user keyword, each frame with its kind, the id that Robot Framework gives its result, and for suites and tests their name.
- **The client tracks the path itself:** `JsonRpcRemote` follows the start and end of suites, tests and user keywords as a listener, and builds the path from the result of the innermost one and its parents. This also covers suites that started before the library was imported. It sends nothing when a scope starts or ends.
- **The server follows the path:** before it runs a request, the server ends its frames that are not in the path, innermost first, and starts the frames that are new, with Robot Framework's own variable scopes. So `Set Test Variable` on the server lasts as long as the client's test, a local variable of a user keyword as long as that keyword, and `${TEST NAME}` and `${SUITE NAME}` on the server are those of the client.
- **When a scope ends on the server:** the server notices that a client's scope ended with the next request that carries another path, or when the session ends. The variables of the ended scope go in the runner thread.
- **Scopes end with the session:** each session starts with fresh scopes on the server and drops them at its end. A variable that a library sets for a suite, for the suites below it or globally lasts at most as long as the session; with `rpc_scope=TEST`, not past the test.
- **Builds on a Robot Framework process per session:** a server with one Robot Framework context for all clients cannot follow the paths of two clients at once. Since `add-session-processes`, the server runs each session in a process of its own, and a server in `stdio` or `pipe` mode serves one session anyway. A server started with `--no-session-processes`, which runs all sessions in one execution and states `shared_execution` in its answer to `initialize`, ignores `scope`: its requests run in the frames as they are, and its variables last until it stops, as today. The client sends `scope` to every server.
- **Tests:** unit tests of the path on the client and of following it on the server, and of a server with `--no-session-processes` that ignores it; Robot tests with a library that sets and reads variables of each scope, and with BareMetal's `Set Root` as the motivating case where it can run.
- **Docs:** the guide Sessions and rpc_scope says how scopes behave on the server, that they end with the session, and that a server with `--no-session-processes` does not follow them; the protocol page describes `scope`; the roadmap lists it.

Assumptions recorded for review:

- Robot Framework gives each suite, test and keyword call a result id that is unique within a run, also for calls inside loops, such as `s1-t1-k1-k1-k1`; checked with Robot Framework 7.2.
- The listener's parent chain reaches the outermost suite also when `JsonRpcRemote` is imported in an inner suite; checked with Robot Framework 7.2.
- Robot Framework's `VariableScopes` has `start_suite`, `start_test` and `start_keyword` with their `end_*`, in 7.2 to 7.5.1.

Out of scope: following other automatic variables than `${TEST NAME}` and `${SUITE NAME}`, such as `${OUTPUT DIR}` or `${TEST TAGS}`; keeping variables of the server across sessions of the same run; following the client's scopes on a server with `--no-session-processes`, where one Robot Framework context serves several clients.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `protocol`: adds the param `scope` of the requests that run library code, with its frames.
- `client`: adds tracking the scope path and sending it with each such request.
- `server`: adds following the scope path with Robot Framework's variable scopes, setting `${TEST NAME}` and `${SUITE NAME}`, and ending the scopes with the session, in a session with an execution of its own; a server with `--no-session-processes` ignores the path.

## Impact

- **Code:** the params in the protocol package's `__init__.py`; the client's listener methods and requests in `src/JsonRpcRemote/__init__.py`; the runner in `packages/server/src/robot_jsonrpcremote_server/_runner.py`, which follows the path before it runs a request, unless the endpoint states `shared_execution`.
- **Wire format:** the param `scope`. A request without it runs in the scopes as they are, so a client that sends none behaves as today.
- **Builds on:** `add-session-processes`, which runs each session in a Robot Framework process of its own, and for the object requests `add-remote-object-access`; both are archived.
- **Users:** suites whose remote libraries use variable scopes, such as BareMetal's `Set Root`, behave remotely as locally.
