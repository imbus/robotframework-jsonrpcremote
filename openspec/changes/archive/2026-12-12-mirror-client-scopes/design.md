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

Seen with Robot Framework 7.5 while implementing:

- A library listener hears only the suites that import its library. A suite imports its libraries before `start_suite`, so the listener hears the start and end of such a suite, but a suite that does not import the library, such as the folder around a suite file, gives it no event at all.
- The `owner` of a user keyword's result is the name of its resource file, and `None` for a keyword of the suite file itself. `data.assign` holds the assignment as written, `${x}=`, the result's `assign` the normalized `${x}`.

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

From the client's listener objects, a start carries `kind`, the `id` of the result, `name`, `full_name`, `doc`, `tags`, `source` and `lineno`; a keyword also carries `args` and `assign` as written in the data, its `owner`, the name of the resource file that defines it as the result names it, and its `type`, `KEYWORD`, `SETUP` or `TEARDOWN`. The `source` and `lineno` of a keyword are those of the call, as listeners of version 2 get them. An end carries `kind`, `id`, `status`, `message`, `start_time` and `end_time`. These are what listeners of both versions get from Robot Framework for a user keyword: version 2 names the owner `libname`.

Why the result's `id`: it identifies one call, not one keyword, so the second call of the same user keyword in a loop is a new scope, as Robot Framework gives it a new variable scope. The server keys its stack of scopes by it.

Arguments travel as written, such as `${user}`, not resolved: resolved values may be objects that cannot travel, and a listener of version 3 sees the written arguments in the data too.

### 4. The client reports what a session has not learned yet

A session starts at the library import and anew after a reconnect or at the first keyword call after the end of an `rpc_scope`, often in the middle of a test. And the listener of `JsonRpcRemote` hears no event of a suite that does not import the library (see Context), so the start and end events alone would miss the folders around a suite file. So before each report and before each keyword call, the client compares the scopes that run with those that the session knows, and reports the difference:

- The scopes that run are the suites and the test from the `parent` chain of the current result, also those that started before `JsonRpcRemote` was imported or that do not import it, and the user keywords that the client saw start since the import and that have not ended, outermost first. Before a keyword call, the current result is the test or suite of Robot Framework's execution context.
- The client keeps, per session, the result objects of the scopes whose start the session got and whose end it did not. It compares them with the scopes that run by identity, so a keyword call costs no ids.
- First come the ends of the scopes that the session knows and that no longer run, innermost first, with the status, message and times of their results, then the starts of the scopes that run and that the session does not know, outermost first.

So a new session first gets the starts of the scopes that run, and the folder around a suite file starts before the first scope inside it and ends before the next scope outside it starts. At the end of the run, the listener's `close` reports the ends of the scopes that are still open, such as the outermost suite, with the status of their results, before the session ends.

A user keyword that already ran when the library was imported is not reported: the chain does not tell it from a library keyword such as `Run Keyword`. A remote keyword that it calls sets a local variable in the scope of the test then, until the test ends. Rare, since a library is mostly imported in the settings of a suite.

Alternative: report to a new session only, from the latest result, as planned first. The server would then keep the folder around one suite file open for the rest of a session with `rpc_scope=GLOBAL`, and nest the suites of the next folder inside it.

### 5. The session's execution follows the scopes with a `VariableScopes` of its own

The client's scopes do not nest inside the server's internal suite and test: `end_test()` and `end_suite()` reset the pointers of `VariableScopes` to the current test and suite, so ending a client's test inside the internal test would leave the internal state broken. Instead, before the session's first library import, the server makes a `VariableScopes` of its own, with the global variables from the server's options, and sets it as `namespace.variables` of the context in which it runs the session's commands; `initialize` needs no command of the runner. It starts with a suite scope of the session, so that a library can set suite and test variables before the client's first scope, or for a client that reports none, such as with `rpc_client_scopes=False`; they last as long as the session. When the connection ends, the namespace gets its own variable scopes back, before the server's internal test and suite end; when the server stops with sessions still open, the runner does it itself as its loop ends, since it no longer runs the commands of the connections.

In the runner thread, so in order with the keyword calls:

1. `robot/start_scope` starts a scope with `start_suite()`, `start_test()` or `start_keyword()` and pushes it on the session's stack, keyed by id. After `start_suite()` the server sets `${SUITE NAME}` in the suite scope, after `start_test()` it sets `${TEST NAME}` in the test scope.
2. `robot/end_scope` ends the scope of that id and any scope above it on the stack, innermost first, with `end_keyword()`, `end_test()` or `end_suite()`, and empties each with `Variables.clear()`. The values in it, and the objects of a library among them, lose their last reference there, in the runner thread, instead of when the cyclic collector frees the scope in whatever thread it runs. A value that another scope still holds stays. An id that is not on the stack changes nothing.

### 6. The listeners of the session's libraries hear the scopes through Robot Framework's output

For each report, the runner builds Robot Framework's model objects from it, `running.TestSuite`, `TestCase` or `Keyword` with a `UserKeyword` as its implementation, and their `result` counterparts, nested as reported so that names and full names match, with doc, tags, source, line, status, message and times. It passes them to `start_suite`, `start_test` or `start_user_keyword`, or their `end_*`, of the current context's `Output`. That calls the listeners of the libraries that the session imported, as for a local run, and Robot Framework builds the attributes for listeners of version 2. As Robot Framework does locally, a start comes after the variable scope has started, so a listener sees `${TEST NAME}` in `start_test`, and an end comes before the variable scope ends, so it still sees the test's variables in `end_test`. The server answers the report after the listeners have returned.

A suite of the client has no tests on the server, so Robot Framework would compute its status as `SKIP`; the server uses a result class of its own for the client's suites, whose status is the one reported. The source of a keyword is that of its call, which the client reports; a call of the server's model takes it from its parent, so the server's class for the client's keyword calls returns the reported one.

The server's own hook listener hears these events as well; it reacts only to the internal keyword of `InternalRunner`. The ids of the model objects are those of the server's model, not the client's: Robot Framework derives them from the position in the parent, which the server does not rebuild. For the same reason a suite has no children on the server: a listener of version 2 gets empty `suites` and `tests`, `totaltests` 0 and empty `statistics`, which Robot Framework computes from the children.

The client reports the end of a test or suite before it ends a session with `rpc_scope=TEST` or `SUITE` at that end, so that the listener hears the real end and not the end of the session.

Robot Framework calls listeners of version 2 and 3 alike from `Output`, so the server does nothing of its own for version 2.

A listener that raises does not fail the report: Robot Framework catches it and logs `Calling method '...' of listener '...' failed: ...` as an error, through `LOGGER`, which gives it to the `message` hook of listeners, not to `log_message`. The server's hook listener gets a `message` method that sends warnings and errors that arise while a report is handled to the reporting client with `robot/log`, as `log_message` does for a keyword call. A warning or an error that a listener logs reaches `log_message` first and then `message`; the server sends it once. The client gets them while it waits for the answer, on the session's worker thread, and writes them from its log sink right after the answer, on the test thread, where Robot Framework shows warnings and errors as execution errors, as it does for a local library listener. Alternative: leave them in the server's log only; then a failing listener would go unseen in the client's run. Rejected by the maintainer.

### 7. Scopes end with the session

When the connection ends, or when the client finalizes the last library of the session, the runner ends all scopes that are still on the stack as in decision 5, innermost first and emptying each, and calls the listeners for their ends, with the status `FAIL` and the message `The session of the client ended before this scope.`, before the libraries of the session are finalized. With `rpc_scope=TEST`, a variable that a library sets globally therefore does not reach the next test. Keeping variables across the sessions of a run would need an identity of the run and state between sessions on the server. Rejected; the maintainer chose that scopes end with the session.

### 8. The switches

`--client-scopes` / `--no-client-scopes` is built like `--pickles`, with `ROBOT_JSONRPC_CLIENT_SCOPES` read with the same truth values, and part of the server's settings, so session processes get it. `rpc_client_scopes` is an import argument of `JsonRpcRemote` like `rpc_pickles`, converted by Robot Framework, on by default.

## Risks / Trade-offs

- [Each report is a round trip, for every suite, test and user keyword, and for every session of the run that follows them, about as long as the call of a remote keyword; a suite that calls user keywords in long loops pays for each call] → `rpc_client_scopes=False` for a library, or `--no-client-scopes` on the server. The docs say what it costs. Measured with a suite that calls a user keyword with `No Operation` 1000 times against a server on the same machine, through a session process: on Linux, 0.82 to 0.93 s with the reports and 0.18 s without, so about 0.35 ms for each report; 1000 calls of a remote keyword took 0.38 to 0.41 s there. On the Windows test VM, 3.9 to 4.6 s with the reports and 0.31 s without, so about 2 ms for each report; 1000 calls of a remote keyword took 2.1 to 2.3 s there.
- [`VariableScopes`, `namespace.variables`, `Output` and the model classes are Robot Framework's internals, not its API] → The tests of the server's scopes run on every Robot Framework version of the test matrix; checked with 7.2, 7.3, 7.4 and 7.5.
- [A library listener that relies on library keywords, control structures or log messages of the client, on the ids of the model objects, or, with version 2, on the children of a suite and its statistics, does not get them] → Only suites, tests and user keywords are reported, the ids are the server's, and a suite has no children on the server. The docs say so.
- [A listener that changes a result on the server, such as a status, changes nothing on the client] → Non-goal; the client's result stays as Robot Framework made it.
- [A library that keeps state outside Robot Framework's variables, in attributes of its instance, follows only what its listener does with the scopes] → As locally.

## Migration Plan

None. The remote library has not been released as 1.0.
