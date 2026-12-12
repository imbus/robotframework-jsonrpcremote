# Proposal

## Why

A warning or an error that a library logs while it is imported, at the import of its module or in its constructor, and an error that Robot Framework logs about the library, such as for a keyword that it cannot create, appear among the execution errors of a local run. Behind the server, the client never sees them: the server forwards only what Robot Framework gives to the listener hook `log_message`, and during an import Robot Framework gives these messages to the hook `message` instead. A library that warns about a missing configuration or a deprecated argument at its import therefore warns nobody remotely (backlog SERVER-11).

The import also creates the instance of a library more often than a local import does (backlog SERVER-25). The server imports every library under the token of the session as an alias, and Robot Framework's import with an alias creates a further instance for its copy, and another one when it looks for the listeners of the copy; the server also starts a test scope for the library, since it imports in its internal test. Probed with Robot Framework 7.5: a library with the scope `TEST` is created four times by one remote import, one with the scope `SUITE` three times, where a local suite creates such a library once at its import and once when a test first uses it. A constructor that takes time, or that opens something, does so up to four times, and once the server forwards the messages of an import, its warning would reach the client four times.

## What Changes

- **Warnings and errors of an import reach the client:** while the server imports a library for a session, it sends the warnings and errors that Robot Framework logs, those of the library and those of Robot Framework about the library, to the client that imports it, with `robot/log`, before it answers the import, also when the import fails. Messages below `WARN` stay on the server: locally, they would only reach the syslog. The client writes them as it already writes messages that arrive during its own import: they appear among the execution errors of the client's run, as those of a local library do.
- **No more instances than Robot Framework needs:** the server imports a library as a suite does in its settings, under the token of the session, without the further instances: it takes Robot Framework's import of the library, with its cache, and makes the copy for the token without creating an instance for it, with what Robot Framework already found out about the listeners of the library, and it starts no test scope for the library. One remote import then creates a library with the scope `GLOBAL` once, as before, one with the scope `SUITE` or `TEST` twice, once for Robot Framework to find its keywords and once for the session, and one with a listener and the scope `TEST` three times, as a local import does.
- **Tests:** unit tests over the protocol against a real server for the messages of an import, for the number of instances by scope, and for the listener of a library after the import; Robot tests with a library that warns in its constructor and one with a keyword that Robot Framework cannot create, whose messages appear among the execution errors of a nested run, and with a library that counts its instances.
- **Docs:** the server reference says what reaches the client of an import and how often the server creates the instance of a library; the roadmap lists the messages of an import.

Assumptions recorded for review:

- During an import, Robot Framework logs the messages of the library through `OutputCapturer(library_import=True)`, which turns off `log_message` for listeners and gives every message to the hook `message`; seen in Robot Framework 7.5, the same code in 7.2.
- `TestLibrary.copy`, `_has_listeners`, `_logger`, the `instance` property and the steps of `Namespace._import_library` are the same in Robot Framework 7.2, 7.3, 7.4 and 7.5; checked.
- Without the test scope at its import, a library with a listener still hears the client's tests; probed with the code of this change.

Out of scope: messages below `WARN` of an import; a fresh instance of a library with the scope `TEST` for each test of the client, which would make the library scopes follow the client's scopes; console output of a library at its import, which goes to the console of the server.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `server`: adds forwarding the warnings and errors of a library import to the importing client, and importing a library without the instances that the alias and the test scope of the import add.

## Impact

- **Code:** `_runner.py` of the server: the import, which makes the copy for the token itself and starts no test scope, and the forwarding of the hook `message`, which runs during an import as during a report of the client's scopes. The client is unchanged: it already writes messages that arrive during an import.
- **Wire format:** none; the messages travel as `robot/log`, as those of a keyword do.
- **Robot Framework internals:** the import uses `IMPORTER`, `Namespace._resolve_name`, the `_kw_store` and attributes of `TestLibrary` that Robot Framework does not document; the tests run on every version of the test matrix.
- **Users:** a remote library that warns at its import warns as a local one does, and a library whose constructor takes time or opens something is created as often as locally.
