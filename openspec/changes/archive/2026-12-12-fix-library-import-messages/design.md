# Design

## Context

See proposal.md for the motivation and specs/server/spec.md for the requirements.

The server imports a library in its runner thread, inside its internal test: `_robot_import_library` in `_runner.py` calls `context.namespace.import_library(name, args, token)`, then builds the library definition from the imported library. Robot Framework's import with an alias goes through these steps, the same in 7.2, 7.3, 7.4 and 7.5 (checked in their sources):

1. `IMPORTER.import_library` imports the module and creates the library with `TestLibrary.from_name`; on a miss of its cache, `create_keywords()` creates an instance to find the keywords and drops it again for a library that is not `GLOBAL`. For a library with a listener, `_log_imported_library` creates one more to say so.
2. For the alias, `TestLibrary.copy` sets `lib.instance = self.instance`: the `instance` property creates an instance where there is none.
3. `Namespace._import_library` calls `LOGGER.library_import`, stores the copy under the alias, and calls `scope_manager.start_suite()`, which keeps the instance aside, sets none, and registers the listeners. The copy does not know yet whether the library has listeners (`_has_listeners` is `None`), so asking for them creates an instance.
4. Inside a test, it also calls `scope_manager.start_test()`; for a library with the scope `TEST`, that keeps the instance aside again and sets none.
5. Building the definition reads the source of each keyword, which needs the method of an instance: it creates the instance that the session then uses.

Probed with Robot Framework 7.5, with a library for each scope that counts its constructor calls: one remote import creates a `GLOBAL` library once, a `SUITE` library three times, a `TEST` library four times, and a `TEST` library with a listener four times. A local suite that imports these libraries in its settings creates a `GLOBAL` library once, a `SUITE` or `TEST` library once at the import and once when a test first uses it, and a `TEST` library with a listener three times at the import.

Robot Framework runs the import of the module and every constructor call of a library in `OutputCapturer(library_import=True)`. While that runs, `LOGGER.log_message` gives a message to no listener's `log_message` and gives it to `message` instead, of every level; Robot Framework's own messages about the import, such as `Imported library ...` at INFO or `Error in library ...: Adding keyword ... failed` at ERROR, go to `message` anyway. Since `mirror-client-scopes`, the server's hook listener has `message`, and `RobotRemoteContext._framework_message` sends warnings and errors from it to the client whose command runs, but only while a report of the client's scopes is handled.

The client already writes messages that arrive during an import: `_start_session` drains its log sink on the test thread once the session has started, inside Robot Framework's own import of `JsonRpcRemote`, so a warning appears among the execution errors and an info message in the syslog, as for a local library (client requirement "Log messages outside a keyword call are handled like those of a local library"). A session that starts later, at a keyword call, writes them under that keyword.

## Goals / Non-Goals

**Goals:**

- The warnings and errors of an import reach the client that imports, once for each time that Robot Framework logs them.
- An import creates the instances of a library that a local import in the settings of a suite creates by the first keyword call, and no instance for the alias or for a test scope.
- Robot Framework's cache of imports keeps working: in one execution for all sessions, a `GLOBAL` library with the same arguments is one instance for all clients.

**Non-Goals:**

- Messages of an import below `WARN`.
- A fresh instance of a `TEST` or `SUITE` library for each test or suite of the client.
- Forwarding the hook `message` during keyword calls and object requests.

## Decisions

### 1. The hook `message` forwards during an import as during a report

The runner sends the warnings and errors that reach `message` while it runs an import command to the client of the command, as it does while it handles a report of the client's scopes: the flag that `_report` sets becomes a flag for both, which the import command sets as well, with the same filter (`WARN` and `ERROR`) and the same guard against a message that `log_message` has already forwarded. The messages leave before the answer to the import, as the messages of a keyword do: they are scheduled on the event loop before the command's future is done. When the import fails, the warnings that came before the failure have left already.

Why only `WARN` and `ERROR`: decided by the maintainer. Locally, the messages of an import below `WARN` reach only the syslog. Forwarding them would also send Robot Framework's own INFO and DEBUG lines about the import, such as `Imported library 'Lib' with name 'Lib_ab12_jsonrpc_0'`, and a session that starts at a keyword call, as with `rpc_scope=TEST` in every test, would write them under that keyword.

Why only during an import: that is where the messages get lost. During a keyword call, `message` gets the warnings that `log_message` has forwarded already, and Robot Framework's own messages, which are out of scope. With decision 2, the constructor of the instance that the session uses runs during the import, and no scope of the library ends during a session on the server, so no constructor runs later.

### 2. The server makes the copy for the token itself

`_robot_import_library` no longer calls `namespace.import_library` with the token as the alias. It takes the same steps itself:

- It makes an `Import` of the library with the name and the arguments, resolves the name with `namespace._resolve_name`, as today, and imports with `IMPORTER.import_library` without an alias, so Robot Framework's cache stays as it is.
- It makes the copy for the token as `TestLibrary.copy` does, with the code, a copy of the arguments of the constructor, the token as the name, the real name, the source and the logger, and copies of the keywords, but it gives the copy the instance attribute of the library as it is, possibly none, instead of reading the `instance` property, which would create one.
- It calls `LOGGER.library_import`, stores the copy under the token in the keyword store, and calls `start_suite()` of its scope manager, but not `start_test()`.

Without `start_test()`: the server's internal test lasts as long as the session, and a suite imports its libraries in its settings, outside a test. `start_test()` only made the instance of `start_suite()` an unused one and added an instance for a library with a listener. Finalizing a library calls `end_suite()` of its scope manager, which takes back the one instance that `start_suite()` kept aside. Probed with this change: a `TEST` library with a listener still hears the end of the client's tests, now with three instances.

The instance of the session is still created during the import, on purpose: `start_suite()` creates it when it asks the copy for its listeners, or the definition does when it reads the sources of the keywords. The constructor of that instance then runs during the import, so its warnings reach the client with the import. Giving the copy what the library already knows of its listeners (`_has_listeners`) was considered: it only moves the creation of that instance from `start_suite()` to the definition, and the tests showed no other difference, so the copy leaves it out.

Afterwards, one import creates a `GLOBAL` library once, a `SUITE` or `TEST` library twice, and a `TEST` library with a listener three times; probed.

Alternatives:

- Import without an alias and keep a map of the tokens: two clients of one execution that import the same library with other arguments would clash in the one namespace, where Robot Framework ignores a second import under a name that it has already.
- Forward each distinct message of an import once: it would hide the further instances instead of avoiding them. The maintainer chose to remove them.
- Read the sources of the keywords from the class, so that no instance is created at the import: the constructor of the session's instance would then run at the first keyword call, where decision 1 does not forward.

## Risks / Trade-offs

- [The import uses Robot Framework's internals: `IMPORTER` from `robot.running.namespace`, `Namespace._resolve_name`, `_kw_store`, and `_instance` and `_logger` of `TestLibrary`] → The same in 7.2 to 7.5, checked in their sources; the tests run on every version of the test matrix.
- [A `SUITE` or `TEST` library still runs its constructor twice at one import, so a warning that it logs there reaches the client twice] → As locally, where such a library runs it once at the import and once when a test first uses it. The server reference says so.
- [An info message that a library logs at its import stays on the server] → As locally, where it reaches only the syslog.

## Migration Plan

None. The remote library has not been released as 1.0.
