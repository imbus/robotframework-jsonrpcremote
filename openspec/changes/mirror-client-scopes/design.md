# Design

## Context

See proposal.md for the motivation and the specs for the requirements; this document only explains how.

The server runs Robot Framework with a suite of its own (`REPL_SUITE` in `_runner.py`): one suite, one test, and in it the library keyword of `InternalRunner`, inside which `RobotRemoteContext._hook_loop` takes the commands of the session from `_command_queue`, one after another, in the runner thread. Robot Framework's variable scopes there are those of that one suite and test, so every variable that a library sets lives until the session ends. The runner already switches state per command: it sets the log level of the command's client before each one. Since `add-session-processes`, each session in `tcp` and `pipe-server` mode has a process and a Robot Framework execution of its own, unless the server runs with `--no-session-processes`; a server in `stdio` or `pipe` mode serves one session anyway.

Robot Framework's variable scopes (`robot/variables/scopes.py`, `VariableScopes`, the same from 7.2 to 7.5.1):

- `start_suite()` makes a suite scope from the global one, and `start_test()` a test scope from the suite scope.
- `start_keyword()` makes a keyword scope from the suite scope and the suite's locals. Variables set for the test or for the suites below reach it through `SetVariables`.
- `end_suite()` and `end_test()` pop the scope and reset the pointers to the current suite and test: `end_test()` sets `_test` to `None`, and `end_suite()` sets `_suite` to whatever scope is then on top.
- `Variables.clear()` empties a scope, in 7.2 and 7.5.1.
- The scopes belong to the namespace (`namespace.variables`); `EXECUTION_CONTEXTS.current.variables` returns them.

Robot Framework's listeners (`robot/output/output.py`, `robot/output/listeners.py`, seen in 7.5):

- `Output.start_suite(data, result)`, `start_test`, `start_user_keyword(data, implementation, result)` and their `end_*` pass the event on to `LOGGER`, which calls the registered listeners and `LibraryListeners`.
- `LibraryListeners` keeps the listeners of the libraries of the current suite scope; a library import registers its listeners there.
- A listener of API version 3 gets the model objects; for one of version 2, Robot Framework builds the attributes from them. A library listener gets suite, test, keyword, control structure and log message events, and `close` when its library goes out of scope; a listener of version 3 may change the result.

On the client, verified with Robot Framework 7.2:

- A listener of API version 3 gets `start_suite`, `start_test` and `start_user_keyword` with their `end_*`, also as a library listener such as `JsonRpcRemote`.
- The result of each has an `id` that is unique within the run, also for calls in loops: `s1-t1-k1-k1-k1`, `s1-t1-k1-k2-k1`.
- Its `parent` chain reaches the outermost suite, also when the library was imported in an inner suite: `Keyword:s1-s1-s1-t1-k1-k1-k1 <- ForIteration <- For <- TestCase:s1-s1-s1-t1 <- TestSuite:s1-s1-s1 <- TestSuite:s1-s1 <- TestSuite:s1`. A keyword result in that chain names its `owner`, a library or a resource file, but not whether it is a user keyword: `Run Keyword` of `BuiltIn` is a library keyword with keywords inside.

Robot Framework frees an ended scope only when Python's cyclic garbage collector runs, because each `Variables` is a reference cycle (see the design of `add-remote-object-references`).

## Goals / Non-Goals

**Goals:**

- A variable that a library sets on the server lasts as long as the client's scope it was set in, as it would locally.
- A library listener on the server hears the start and end of the client's suites, tests and user keywords when they happen, with names, tags, status and message, and is done with it before the run goes on.
- Variables of ended scopes, and the objects in them, go in the runner thread and without waiting for the garbage collector.
- No reports to a server that does not want them, and a way to turn them off on either side.

**Non-Goals:**

- Following the client on a server with `--no-session-processes`, where one Robot Framework context serves several sessions (see decision 1).
- Library keywords, control structures and log messages of the client for library listeners on the server (see decision 2).
- Bringing back to the client what a listener on the server changes in a result.
- Variables that outlive the session.
- Other automatic variables than `${TEST NAME}` and `${SUITE NAME}`.

## Decisions

### 1. Only with a Robot Framework execution per session, and only where both sides want it

Several clients that share one context share one stack of scopes. Following one client would end or start scopes under another's running keywords. Switching a stack per session before each command, as the runner switches the log level, was considered; the maintainer decided to wait for a Robot Framework process per session instead, which `add-session-processes` brought.

The server states `client_scopes` in its answer to `initialize` when the session has an execution of its own and `--no-client-scopes` (or `ROBOT_JSONRPC_CLIENT_SCOPES`) does not turn the offer off. The client reports only to a server that offers it and only while the import argument `rpc_client_scopes` is on, by default. So a server with `--no-session-processes` and a server in another language that does not know the requests cost nothing, and both the operator of the server and the user of a library can turn the reports off. A server that does not offer it answers the requests anyway, without following them.

Alternatives: the client reports to every server, and a server without an execution per session ignores the reports; each report costs a round trip there, and a server in another language answers with an error. Or the client leaves the reports out when the server states `shared_execution`; a server in another language would still get them. The maintainer chose the offer, with a switch on both sides.

### 2. The client reports each start and end as a request, for every suite, test and user keyword

`JsonRpcRemote`, already a listener of its own, sends `robot/start_scope` from `start_suite`, `start_test` and `start_user_keyword`, and `robot/end_scope` from their `end_*`, to each of its sessions that wants them, and waits for the answers. The server learns of an end when it happens, with the status, and a listener on the server that cleans up at the end of a test is done before the next test starts.

Library keywords, control structures and log messages are not reported. A library listener gets them locally, but they are by far the most events of a run, and a library that acts on them would need the client's library keywords anyway.

Alternatives, all rejected by the maintainer:

- The path of scopes with each request that runs library code, which was the plan before. Free for scopes that never touch the server, but the server learns of an end only with the next request, and without the status, so a listener cannot act on it.
- Notifications instead of requests. Each report would cost only the sending, but the client would not know that the server has acted on the end of a test before the next test starts.
- Reporting user keywords only once a remote keyword runs in them. Fewer messages, but a library listener would miss the user keywords.

### 3. A report carries what a listener needs, from the client's model objects

From the client's listener objects, a start carries `kind`, the `id` of the result, `name`, `full_name`, `doc`, `tags`, `source` and `lineno`; a keyword also carries `args` and `assign` as written in the data, its `owner`, the resource file or suite that defines it, and its `type`, `KEYWORD`, `SETUP` or `TEARDOWN`. An end carries `kind`, `id`, `status`, `message`, `start_time` and `end_time`. These are what listeners of both versions get from Robot Framework for a user keyword: version 2 names the owner `libname`.

Why the result's `id`: it identifies one call, not one keyword, so the second call of the same user keyword in a loop is a new scope, as Robot Framework gives it a new variable scope. The server keys its stack of scopes by it.

Arguments travel as written, such as `${user}`, not resolved: resolved values may be objects that cannot travel, and a listener of version 3 sees the written arguments in the data too.

### 4. A new session learns the scopes that run already

A session starts at the library import and anew after a reconnect, often in the middle of a test. Before its first report or request, the client reports to it the starts of the scopes that run, outermost first:

- Suites and the test from the `parent` chain of the latest result that the client's listener got, also those that started before `JsonRpcRemote` was imported.
- User keywords that the client saw start since the import and that have not ended.

A user keyword that already ran when the library was imported is not reported: the chain does not tell it from a library keyword such as `Run Keyword`. A remote keyword that it calls sets a local variable in the scope of the test then, until the test ends. Rare, since a library is mostly imported in the settings of a suite.

### 5. The session's execution follows the scopes with a `VariableScopes` of its own

The client's scopes do not nest inside the server's internal suite and test: `end_test()` and `end_suite()` reset the pointers of `VariableScopes` to the current test and suite, so ending a client's test inside the internal test would leave the internal state broken. Instead, when the session starts, the server makes a `VariableScopes` of its own, with the global variables from the server's options, and sets it as `namespace.variables` of the context in which it runs the session's commands.

In the runner thread, so in order with the keyword calls:

1. `robot/start_scope` starts a scope with `start_suite()`, `start_test()` or `start_keyword()` and pushes it on the session's stack, keyed by id. After `start_suite()` the server sets `${SUITE NAME}` in the suite scope, after `start_test()` it sets `${TEST NAME}` in the test scope.
2. `robot/end_scope` ends the scope of that id and any scope above it on the stack, innermost first, with `end_keyword()`, `end_test()` or `end_suite()`, and empties each with `Variables.clear()`. The values in it, and the objects of a library among them, lose their last reference there, in the runner thread, instead of when the cyclic collector frees the scope in whatever thread it runs. A value that another scope still holds stays. An id that is not on the stack changes nothing.

### 6. The listeners of the session's libraries hear the scopes through Robot Framework's output

For each report, after the variable scopes, the runner builds Robot Framework's model objects from it, `running.TestSuite`, `TestCase` or `Keyword` with a `UserKeyword` as its implementation, and their `result` counterparts, nested as reported so that names and full names match, with doc, tags, source, line, status, message and times. It passes them to `start_suite`, `start_test` or `start_user_keyword`, or their `end_*`, of the current context's `Output`. That calls the listeners of the libraries that the session imported, as for a local run, and Robot Framework builds the attributes for listeners of version 2. The server answers the report after the listeners have returned.

The server's own hook listener hears these events as well; it reacts only to the internal keyword of `InternalRunner`. The ids of the model objects are those of the server's model, not the client's: Robot Framework derives them from the position in the parent, which the server does not rebuild. For the same reason a suite has no children on the server: a listener of version 2 gets empty `suites` and `tests`, `totaltests` 0 and empty `statistics`, which Robot Framework computes from the children.

The client reports the end of a test or suite before it ends a session with `rpc_scope=TEST` or `SUITE` at that end, so that the listener hears the real end and not the end of the session.

Robot Framework calls listeners of version 2 and 3 alike from `Output`, so the server does nothing of its own for version 2.

A listener that raises does not fail the report: Robot Framework catches it and logs `Calling method '...' of listener '...' failed: ...` as an error, through `LOGGER`, which gives it to the `message` hook of listeners, not to `log_message`. The server's hook listener gets a `message` method that sends warnings and errors that arise while a report is handled to the reporting client with `robot/log`, as `log_message` does for a keyword call. The client gets them while it waits for the answer, on the session's worker thread, and writes them from its log sink right after the answer, on the test thread, where Robot Framework shows warnings and errors as execution errors, as it does for a local library listener. Alternative: leave them in the server's log only; then a failing listener would go unseen in the client's run. Rejected by the maintainer.

### 7. Scopes end with the session

When the connection ends, the runner ends all scopes that are still on the stack as in decision 5, innermost first and emptying each, and calls the listeners for their ends, with the status `FAIL` and a message that the session ended, before the libraries of the session are finalized. With `rpc_scope=TEST`, a variable that a library sets globally therefore does not reach the next test. Keeping variables across the sessions of a run would need an identity of the run and state between sessions on the server. Rejected; the maintainer chose that scopes end with the session.

### 8. The switches

`--client-scopes` / `--no-client-scopes` is built like `--pickles`, with `ROBOT_JSONRPC_CLIENT_SCOPES` read with the same truth values, and part of the server's settings, so session processes get it. `rpc_client_scopes` is an import argument of `JsonRpcRemote` like `rpc_pickles`, converted by Robot Framework, on by default.

## Risks / Trade-offs

- [Each report is a round trip, for every suite, test and user keyword, and for every session of the run that follows them: about 0.2 ms on Linux on the same machine, about 1 ms on the Windows VM, more over a network; a suite that calls user keywords in long loops pays for each call] → `rpc_client_scopes=False` for a library, or `--no-client-scopes` on the server. The docs say what it costs.
- [`VariableScopes`, `namespace.variables`, `Output` and the model classes are Robot Framework's internals, not its API] → The unit tests of the runner run on every Robot Framework version of the test matrix.
- [A library listener that relies on library keywords, control structures or log messages of the client, on the ids of the model objects, or, with version 2, on the children of a suite and its statistics, does not get them] → Only suites, tests and user keywords are reported, the ids are the server's, and a suite has no children on the server. The docs say so.
- [A listener that changes a result on the server, such as a status, changes nothing on the client] → Non-goal; the client's result stays as Robot Framework made it.
- [A library that keeps state outside Robot Framework's variables, in attributes of its instance, follows only what its listener does with the scopes] → As locally.

## Migration Plan

None. The remote library has not been released as 1.0.
