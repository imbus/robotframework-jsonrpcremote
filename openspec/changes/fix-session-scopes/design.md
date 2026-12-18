# Design

## Context

See proposal.md for the motivation and specs/client/spec.md for the requirements.

`JsonRpcRemote` is a library with the scope `GLOBAL` and its own listener. Robot Framework caches it by its arguments, so an `__init__.robot` and the suites below it that import it with the same arguments share one client object. The object holds one session in `__session`, and what it knows about a loss in `_outage` and `_incompatible`. Three things use the session:

- `_ensure_session()`, at a keyword call and at the import, returns it or starts one.
- `_report_scopes()`, from the listener, reports the client's scopes to it.
- `_end_test()` and `_end_suite()`, from the listener, report the end and then stop it if `rpc_scope` is `TEST` or `SUITE`, whichever test or suite it began in.

How Robot Framework does it (`robot/running/libraryscopes.py`, behavior compared in 7.2, 7.3, 7.4 and 7.5): `SuiteScopeManager.start_suite()` puts the instance of the outer suite aside and `end_suite()` takes it back; `TestScopeManager` does the same for each test. The listeners of a library are registered per suite, so the instance of an outer suite hears nothing of the suites below.

The listener of the client cannot simply count starts and ends in the same way: it hears no events of suites that do not import the library, and none of the start of a suite or test in which `Import Library` imports it. But the result objects of Robot Framework identify each suite and test, and `_suites_and_test()` already gives those that run, for a result object from the listener or from the execution context.

The design was tried as a prototype on a copy of the client: the counter from the proposal, with setups, teardowns and two tests in each suite, gives the same numbers as a local library with the scopes `SUITE` and `TEST` in Robot Framework 7.2, 7.3, 7.4 and 7.5, and the Robot suites of the repository pass.

## Goals / Non-Goals

**Goals:**

- The sessions of `rpc_scope=SUITE` and `TEST` begin and end as the instances of a local library with these scopes.
- No more connections than today for a run without remote keywords in outer suites and suite setups.

**Non-Goals:**

- Sharing a session between imports. The planned change `share-sessions` builds on the owner of decision 1.
- Changes to `_Session`, the protocol or the server.

## Decisions

### 1. The client holds a stack of slots, each with the suite or test that owns it

A small dataclass `_SessionSlot` holds what belongs to one suite, test or run: the `owner`, which is the result object of the suite or test, or `None` for the run; the `session`, if there is one; `used`, whether a keyword call has asked for it; and `loss` and `incompatible` (decision 4). `JsonRpcRemote` holds them in the list `_slots`, outermost first, in place of `__session`.

For the suites and the test that run, the owner is the innermost suite with `SUITE`, the innermost test or suite with `TEST`, and `None` with `GLOBAL`. Owners are compared by identity, as the client already does for the scopes that a session knows. A keyword call and the import take the scopes that run from Robot Framework's execution context, a listener method from its result object. Outside a run, as under Libdoc, the owner is `None`.

Alternatives:

- Push at each start and pop at each end, as Robot Framework does: the client does not hear every start, see Context.
- Only check in `_end_suite()` and `_end_test()` whether the session began there, and keep one session: the suites below would still run in the session of the outer suite.

### 2. Slots whose owner no longer runs are ended, at each end and before each call

`_end_test()` and `_end_suite()` report the end to the session of the scope that ends, as today, and then end every slot whose owner is not among the suites around, innermost first. Looking up the slot for a keyword call does the same first. The second case covers a listener of another library that calls a remote keyword after `_end_test()`: today, the next test runs in the session that this call started. With `GLOBAL`, no slot ends before the client does. `_stop_session()`, which the tests and `__del__` use, ends all slots.

### 3. An unused slot passes on to the scope that runs

When the top slot has another owner and `used` is not set, the scope that runs becomes its owner. This happens at the lookup for a report as well as for a call, so a test that starts takes over the session of the import, and its start is reported there as today. Without it, each suite with `rpc_scope=TEST` would start one more session than today and keep it open and idle while its tests run. With a command in the URI, that would be one more server process.

`used` is set before the session is looked up for a keyword call, so also when the call then fails because the connection is lost. Otherwise the lost session would pass on to the suites below. The lookups that Robot Framework causes at the import, for the names and the documentation of the keywords, do not set it.

Alternative: start the session of the import without an owner and close it right after reading the library definition. Then every run would connect once more.

### 4. The loss and the changed definition belong to the slot, the outage to the client

`_incompatible` and the `loss` of `_Outage` move into the slot: they describe the session of one suite or test and go with it, which replaces the code in `_stop_session()` that clears them. `_Outage` keeps the time, the failed attempts and `window_spent`, and stays with the client, since it describes the server: connect retry gives up once per outage, also when the next call comes from another suite or test.

When a slot replaces its lost session after another suite has connected in the meantime, there is no outage any more. The warning then gives the time and the attempts of this reconnect.

### 5. Reports go to the slot of the scope that runs, if there is one

`_report_scopes()` looks up the slot for the scope of the event, without creating one, and reports to its session. For the end of a test or suite, that is the slot of the scope that ends. While a suite below runs in a session of its own, or has none yet, the session of the outer suite gets nothing. `_scope_reports()` stays as it is: it compares what the session knows with what runs, so the session of the outer suite goes on correctly in the teardown, and a new session first learns the suites around it. `_close()`, at the end of the run, reports to the slot that is left, which exists only with `GLOBAL`.

### 6. One message for every foreign session that is still open

`_ForeignRemoteObjectError` says "a session of another suite, test or import of JsonRpcRemote" instead of "another import of JsonRpcRemote". With `rpc_scope=TEST`, a remote object from the suite setup is now from another session of the same import. Telling the cases apart would need a reference from the remote objects of a session to the client object, for a message that says the same thing to do: get the object in the session that uses it.

Such an object is still open to `${obj.name}` and method calls in a test, since these go to its own session, which stays open.

## Risks / Trade-offs

- [Two sessions of one import can be open at the same time, so a server that serves only one connection at a time lets the second one wait until `rpc_timeout`] → It needs two connections only when an outer suite or a suite setup calls remote keywords and `rpc_scope` is not `GLOBAL`. The page Sessions and rpc_scope says so and names `GLOBAL`. Our server and the example servers accept several connections.
- [The session of an outer suite is idle while the suites below run, and a network may drop an idle connection; the suite teardown then fails] → As for any idle session, for example a `GLOBAL` one; connect retry replaces it.
- [A suite relies on state that leaked from an outer suite or a suite setup] → The proposal and the commit message name the change. The project is in pre-alpha, and `rpc_scope=GLOBAL` gives one session for all.
- [Unit tests call `_end_test()` and `_end_suite()` with mocks, whose endless `parent` chain `_suites_and_test()` would follow forever] → These three calls get real result objects (task 1.1).

## Migration Plan

None.
