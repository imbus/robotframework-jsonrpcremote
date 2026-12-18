# Proposal

## Why

A library that a suite imports is fresh in each suite: Robot Framework keeps one instance of it per suite, or per test with the scope `TEST`, and the instance of an outer suite stays until the teardown of that suite. `JsonRpcRemote` does not do that with its sessions. The client ends its session at the next end of any suite or test, whichever one it began in. When an `__init__.robot` and the suites below it import `JsonRpcRemote` with the same arguments, the first suite below runs in the session of the outer suite and sees its state, and the teardown of the outer suite gets a new session without the state of its setup. With `rpc_scope=TEST`, the state of a suite setup reaches the first test.

Measured with a library that counts the calls of its instance, as a local library and behind a server, with Robot Framework 7.5:

| Call                            | Local, scope `SUITE` | Remote, `rpc_scope=SUITE` |
| ------------------------------- | -------------------- | ------------------------- |
| setup of the outer suite        | 1                    | 1                         |
| setup of the first suite below  | 1                    | 2                         |
| setup of the second suite below | 1                    | 1                         |
| teardown of the outer suite     | 2                    | 1                         |

## What Changes

- **A session belongs to the suite or test in which it began.** With `rpc_scope=SUITE`, each suite has a session of its own, and the session of an outer suite stays open until that suite ends. With `rpc_scope=TEST`, each test has a session of its own, and the setup and teardown of a suite share one of the suite. `GLOBAL` stays one session for the run.
- **The session of the library import goes to the first suite or test that starts, if no keyword has used it yet**, as today. A suite without a suite setup therefore starts no more sessions than before.
- **A lost connection concerns only the suite or test of its session,** and so does a library definition that changed after a reconnect. The calls of the others run in their own sessions.
- **A session hears only the scopes that run in it:** the session of an outer suite gets no reports of the suites and tests that have sessions of their own, as a local library instance of the outer suite hears none of them.
- **The message about a remote object of another session** names another suite or test, too: until now, it spoke of another import of `JsonRpcRemote` only.
- **Tests:** unit tests with nested suites against the fake server, and Robot tests with nested runs against a real server.
- **Docs:** the pages Sessions and rpc_scope, JsonRpcRemote arguments, Values and types, Lost connections and connect retry, and Protocol, and the example `rpc-scope`.

Two sessions of one import can now be open at the same time: that of an outer suite or of a suite setup, and that of the suite or test that runs.

Out of scope: several imports that share one session, which is the planned change `share-sessions` and builds on this one; keeping a session while a suite or test runs that makes no keyword call, which stays as it is.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `client`: adds to which suite or test a session belongs, what happens to the session of the library import, and that a loss concerns only its own suite or test. Modifies which session gets the reports of the client's scopes, and the message about a remote object of another session.

## Impact

- **Code:** `src/JsonRpcRemote/__init__.py`: what the class `JsonRpcRemote` holds about its session, and the listener methods that end it. `_Session` stays as it is.
- **Wire format, protocol and server:** none.
- **Users:** a suite that relied on the state of an `__init__.robot` in the first suite below it, or on that of a suite setup in the first test, no longer finds it there. `rpc_scope=GLOBAL` keeps one session for all. A server must accept a second connection while the first one is open, when an outer suite or a suite setup calls remote keywords.
- **The open change `add-request-cancellation`** changes `_Session` and adds requirements of its own, so the two can be implemented in any order.
