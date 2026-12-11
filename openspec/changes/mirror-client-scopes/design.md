# Design

## Context

See proposal.md for the motivation and the specs for the requirements; this document only explains how.

The server runs Robot Framework with a suite of its own (`REPL_SUITE` in `_runner.py`): one suite, one test, and in it the library keyword of `InternalRunner`, inside which `RobotRemoteContext._hook_loop` takes the commands of all clients from `_command_queue`, one after another, in the runner thread. Robot Framework's variable scopes there are those of that one suite and test, so every variable that a library sets lives until the server stops. The runner already switches state per command: it sets the log level of the command's client before each one.

Robot Framework's variable scopes (`robot/variables/scopes.py`, `VariableScopes`, the same from 7.2 to 7.5.1):

- `start_suite()` makes a suite scope from the global one, and `start_test()` a test scope from the suite scope.
- `start_keyword()` makes a keyword scope from the suite scope and the suite's locals. Variables set for the test or for the suites below reach it through `SetVariables`.
- `end_suite()` and `end_test()` pop the scope and reset the pointers to the current suite and test: `end_test()` sets `_test` to `None`, and `end_suite()` sets `_suite` to whatever scope is then on top.
- `Variables.clear()` empties a scope, in 7.2 and 7.5.1.
- The scopes belong to the namespace (`namespace.variables`); `EXECUTION_CONTEXTS.current.variables` returns them.

On the client, verified with Robot Framework 7.2:

- A listener of API version 3 gets `start_suite`, `start_test` and `start_user_keyword` with their `end_*`, also as a library listener such as `JsonRpcRemote`.
- The result of each has an `id` that is unique within the run, also for calls in loops: `s1-t1-k1-k1-k1`, `s1-t1-k1-k2-k1`.
- Its `parent` chain reaches the outermost suite, also when the library was imported in an inner suite: `Keyword:s1-s1-s1-t1-k1-k1-k1 <- ForIteration <- For <- TestCase:s1-s1-s1-t1 <- TestSuite:s1-s1-s1 <- TestSuite:s1-s1 <- TestSuite:s1`.

Robot Framework frees an ended scope only when Python's cyclic garbage collector runs, because each `Variables` is a reference cycle (see the design of `add-remote-object-references`).

## Goals / Non-Goals

**Goals:**

- A variable that a library sets on the server lasts as long as the client's frame it was set in, as it would locally.
- No message for scopes that never touch the server.
- Variables of ended scopes, and the objects in them, go in the runner thread and without waiting for the garbage collector.

**Non-Goals:**

- Following the client on a server with `--no-session-processes`, where one Robot Framework context serves several sessions (see decision 1).
- Variables that outlive the session.
- Other automatic variables than `${TEST NAME}` and `${SUITE NAME}`.

## Decisions

### 1. Only with a Robot Framework process per session

Several clients that share one context share one stack of scopes. Following the path of one client would end or start frames under another's running keywords. Switching a stack per session before each command, as the runner switches the log level, was considered; the maintainer decided to wait for a Robot Framework process per session instead, which `add-session-processes` brought for other reasons as well: sessions do not see each other's libraries, variables or failures. A server in `stdio` or `pipe` mode serves one session anyway.

A server started with `--no-session-processes` still runs all sessions in one execution. The maintainer decided that it ignores `scope`: the runner follows the path only when the endpoint does not state `shared_execution`, which the endpoint already knows, and the client sends `scope` to every server, without logic of its own. Such a server keeps its variables as before this change, until it stops.

Alternatives for that server: the client leaves `scope` out when the server states `shared_execution`, which saves the bytes, but the server still has to handle another client that sends it; or the server follows the path while only one client is connected, which is hard to predict. Both rejected.

### 2. The path travels with each request

The client sends no message when a scope starts or ends; each request that runs library code carries the current path in `scope`. The server compares it with its own frames when the request arrives in the runner. Keywords and tests that never call the remote library therefore cost nothing, which matters for user keywords, of which a suite calls many.

The price: the server learns that a frame ended only with the next request that carries another path, or at the end of the session. Variables of a test, and the objects in them, stay until then. A frame cannot end too early, though, since a frame that is still running is in every path that the client sends.

Alternative: a notification for each start and end of a suite, test and user keyword. Exact, but one message per user keyword call of the suite, also of those that never touch the server. Rejected; the maintainer chose the path.

### 3. Frames are the results of suites, tests and user keywords, by their id

`JsonRpcRemote`, already a listener of its own, keeps a stack of the results of the suites, tests and user keywords that started and did not end, from `start_suite`, `start_test` and `start_user_keyword` and their ends.

For a request, it builds the path from the innermost result up its `parent` chain:

- It keeps results of suites and tests, and keyword results that are on its stack, since those are user keywords. It skips the results of loops, branches and library keywords.
- Each frame gets its kind and the id of its result; a suite also gets its full name, and a test its name.
- Following the parent chain, not the events, gives the suites that started before `JsonRpcRemote` was imported.

Why the result's `id`: it identifies one call, not one keyword, so the second call of the same user keyword in a loop is a new frame, as Robot Framework gives it a new scope.

### 4. The session's process follows the path with a `VariableScopes` of its own

The client's frames do not nest inside the server's internal suite and test: `end_test()` and `end_suite()` reset the pointers of `VariableScopes` to the current test and suite, so ending a client's test inside the internal test would leave the internal state broken. Instead, when the session's process starts, or a server in `stdio` or `pipe` mode, it makes a `VariableScopes` of its own, with the global variables from the server's options, and sets it as `namespace.variables` of the context in which it runs the session's commands.

Before each request with `scope`, the runner compares the path with its stack of frames by id:

1. It ends its frames below the longest common prefix, innermost first, with `end_keyword()`, `end_test()` or `end_suite()`.
2. It empties each scope that it ended with `Variables.clear()`. The values in it, and the objects of a library among them, lose their last reference there, in the runner thread, instead of when the cyclic collector frees the scope in whatever thread it runs. A value that another scope still holds stays.
3. It starts the new frames, outermost first, with `start_suite()`, `start_test()` or `start_keyword()`. After `start_suite()` it sets `${SUITE NAME}` in the suite scope, after `start_test()` it sets `${TEST NAME}` in the test scope.

A request without `scope` runs in the frames as they are.

### 5. Scopes end with the session

When the connection ends, the runner ends all frames as in decision 4, innermost first and emptying each, before the libraries of the session are finalized. With `rpc_scope=TEST`, a variable that a library sets globally therefore does not reach the next test. Keeping variables across the sessions of a run would need an identity of the run and state between sessions on the server. Rejected; the maintainer chose that scopes end with the session.

## Risks / Trade-offs

- [`VariableScopes`, its methods and `namespace.variables` are Robot Framework's internals, not its API] → They are the same from 7.2 to 7.5.1. The unit tests of the runner run on every Robot Framework version of the test matrix.
- [Variables of an ended test stay on the server until the next request or the end of the session] → They are emptied then, in the runner thread. A library that needs its state gone at once ends the test with a keyword of its own.
- [A library that keeps state outside Robot Framework's variables, in attributes of its instance, does not follow the client's scopes] → This change covers variables only; the library's own state follows the scope of its instance, as locally.
- [The path grows with deeply nested user keywords] → One frame per level, a few dozen bytes each.

## Migration Plan

None. The remote library has not been released as 1.0.
