# Design

## Context

See proposal.md for the motivation and specs/ for the requirements.

Since `fix-session-scopes`, each `JsonRpcRemote` holds a stack of `_SessionSlot`s, one for each suite or test that has a session, and looks up the slot of the scope that runs. A `_Session` is a connection with a worker thread, and imports exactly one library while it starts: `library_token` and `library_definition` are fields of the session, and `graceful_shutdown()` finalizes that one token.

What speaks for sharing is already there:

- The protocol gives each import a token, and the server's endpoint keeps a set of tokens per connection. When the last library of a connection is finalized, it ends the open scopes and drops the objects that stay on the server. Probed with a raw client: two libraries on one connection run in one Robot Framework execution, see each other's variables and modules, and take each other's objects.
- `known_scopes`, the remote objects and the value format belong to the session, not to the import.
- Robot Framework runs one keyword at a time, so two imports never call at the same moment.

Robot Framework creates one client object per distinct import and keeps it for the run. It also calls the listener of each of them for the same suite, test or user keyword.

The design was tried as a prototype on a copy of the client, with draft versions of the tests in tasks.md, in Robot Framework 7.2, 7.3, 7.4 and 7.5. All Robot suites of the repository pass with it, except for one test that imports a second library after the first one lost its connection (decision 6).

## Goals / Non-Goals

**Goals:**

- Two libraries of one server behave to each other as two local libraries.
- One rule for what is shared, without a case in which two imports of a session want different things.
- A single import behaves as before.

**Non-Goals:**

- Sharing a session between processes, such as those of pabot.
- Names of the client's imports on the server, for `BuiltIn.get_library_instance()`.
- Progress messages while a keyword runs.

## Decisions

### 1. The key is the URI and every `rpc_` option

Decided by the maintainer. Imports share when a frozen `_SessionOptions` with the converted values of `uri`, `rpc_session`, `rpc_timeout`, `rpc_scope`, the two options of connect retry, `rpc_pickles` and `rpc_client_scopes` is equal. The URI is compared in its string form, so a command as a list equals the same command as a text; `localhost` and `127.0.0.1` differ.

Only some options describe the session itself, such as `rpc_pickles`, which both sides agree in `initialize`. But the others would conflict in a shared one: after a lost connection, an import with connect retry would connect again, while one without it has to fail until the suite ends. Comparing all of them needs no rule for such cases. An import that differs in an option gets its own session, and defaults for all imports come from the environment (`add-option-defaults`).

Alternative: compare only the options of the session, and keep the timeout and connect retry per import. It shares more often and needs the rule above.

### 2. `_Sessions` holds what imports share; `JsonRpcRemote` keeps its library

A new class `_Sessions` takes over from `JsonRpcRemote` the options, the slots with their lookup and end, connecting with connect retry, the outage, the log sink, the running user keywords and the reports of the scopes. `JsonRpcRemote` keeps the library that it stands for, the definition that Robot Framework registered, the keyword calls and the listener methods, which hand on to its `_Sessions`.

The imports of a run find their `_Sessions` by the options in a module-level `WeakValueDictionary`, so it lasts as long as one of its imports, and its end ends the sessions. It also remembers the outermost suite of the run by identity: Robot Framework may run twice in one process, and the clients of the first run stay until Python's garbage collector finds them. Outside a run, under Libdoc or in Python code, each import gets a `_Sessions` of its own, as today: there is no suite to share, and Python code may use two clients in two threads.

### 3. A session holds several libraries, and imports one when it is first used

`_Library`, an object of each `JsonRpcRemote` with the name and arguments of the remote library, is the key under which a `_Session` keeps the token and the definition. A session still imports the first library while it starts, so all that applies to a failed start stays as it is. Each further one is imported with `robot/import_library` on the open connection, when its client asks for a session and the session does not have it: at the import in the suite, and in a later session at the first call. A test with `rpc_scope=TEST` therefore imports only the libraries that it calls.

At its end, a session finalizes its libraries in the reverse order of their imports, then sends `robot/shutdown` and `robot/exit` once.

### 4. The listeners of several clients report one run

Each client of a session hears the same start of a suite, test or keyword. The reports need no change: `_scope_reports()` compares what the session knows with what runs, so the second client finds nothing to report. The list of the running user keywords moves to `_Sessions`, which takes a keyword only once. With a list per client, a library imported while a user keyword runs would not know that keyword and report its end.

The first client that hears the end of a test or suite ends the session with all its libraries; the others find no slot any more.

### 5. A failed import fails only itself

A further import that the server refuses raises its error as today and leaves the session open. So does one without an answer within `rpc_timeout`: connect retry does not replace the session for it, since the other libraries would lose their state to a slow constructor. When the connection ends during the import, or the server answers `SHUTTING_DOWN`, connect retry treats it as a lost connection.

### 6. A lost connection is the loss of each library

The slot keeps the loss and a changed definition by library. The first call after a loss connects again and imports its own library. Each other library is imported again at its next call, and checks its definition and logs its warning there, with the duration and the attempts of that reconnect. Importing all of them at once would fail a call for a library that it does not use.

When a definition changed, the session is closed if no other library uses it, as today, and else goes on.

Without connect retry, a library that a suite imports after the connection was lost fails to import until the session ends, as the calls do. This is what the test in `atests/pipe/lost_connection.robot` runs into; it gets an `rpc_session`.

### 7. `rpc_session` is a name, not a switch

A name separates an import from the others and can also join several imports to a second session, which a switch such as `rpc_shared=False` could not. It has no default from the environment: it exists to tell imports apart.

## Risks / Trade-offs

- [A library that crashes takes the others of its session along] → As local libraries do. `rpc_session` keeps one apart, and the guide names this use.
- [On the server, a library that runs a keyword by its short name with `BuiltIn.run_keyword()` may now find it in two libraries, and Robot Framework refuses an ambiguous name] → As locally. `rpc_session` helps here, too.
- [A server in another language may expect one import per connection] → The protocol now says otherwise, and the example servers give each import a token. `rpc_session` gives each import its own connection.
- [A suite relied on two imports being apart] → The proposal and the commit message name the change; the project is in pre-alpha.

## Migration Plan

None.
