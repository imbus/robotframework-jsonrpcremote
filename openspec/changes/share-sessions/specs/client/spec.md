# Spec Delta

## ADDED Requirements

### Requirement: Imports with the same URI and options share a session

In a run of Robot Framework, imports of `JsonRpcRemote` SHALL share the session of a suite, a test or the run when their `uri`, as a string, and the values of all their `rpc_` options are equal. Other imports SHALL have sessions of their own. Outside a run, each import SHALL have its own.

#### Scenario: Two libraries in a suite

- **WHEN** a suite imports two libraries with the same `uri` and without options, and calls a keyword of each
- **THEN** the client connects once, imports both libraries over that connection, and ends the session once, after it has finalized both

#### Scenario: The same value written differently

- **WHEN** one import gives `rpc_timeout=1 minute` and `rpc_scope=suite`, and the other `rpc_timeout=60` and `rpc_scope=SUITE`
- **THEN** they share a session

#### Scenario: Another value of an option

- **WHEN** two imports with the same `uri` differ in one of `rpc_timeout`, `rpc_scope`, `rpc_connect_retry_timeout`, `rpc_connect_retry_interval`, `rpc_pickles`, `rpc_client_scopes` and `rpc_session`
- **THEN** each has a session of its own

#### Scenario: A session for each test

- **WHEN** two imports share their sessions with `rpc_scope=TEST`, the first test calls both libraries, and the second test only one of them
- **THEN** each test has one session, and that of the second test imports only the library that it calls

#### Scenario: Suites inside a suite

- **WHEN** an `__init__.robot` imports one library and calls it in its suite setup and teardown, and a suite below it imports the same and another library with the same `uri` and options
- **THEN** both libraries of the inner suite share the session of the inner suite, and the outer suite keeps its own

#### Scenario: Two runs in one process

- **WHEN** a Python process runs a suite twice, with `rpc_scope=GLOBAL`
- **THEN** the second run has a session of its own

### Requirement: `rpc_session` names the session of an import

The client SHALL accept `rpc_session`, a text, by default none. Imports SHALL share a session only if they give the same name or none. The option SHALL NOT be forwarded to the remote library.

#### Scenario: One import apart

- **WHEN** a suite imports a library without `rpc_session` and another one with the same `uri` and `rpc_session=own`
- **THEN** each has a session of its own

#### Scenario: The option is not forwarded

- **WHEN** the library is imported with `rpc_session=own` and a named init argument for the remote library
- **THEN** the remote library gets the init argument and not `rpc_session`

### Requirement: The libraries of a session work together

A remote object SHALL travel to the keywords of every library of its session. The keywords of all libraries of a session SHALL run in the one Robot Framework execution that the server has for the session.

#### Scenario: A remote object for another library

- **WHEN** a keyword of one library returns an object that stays on the server, and the suite passes it to a keyword of another library of the session
- **THEN** that keyword gets the object itself

#### Scenario: A variable for another library

- **WHEN** a keyword of one library sets a test variable on the server
- **THEN** a keyword of another library of the session reads it in the same test, and no longer in the next one

### Requirement: The client reports its scopes once to a shared session

A session that several imports share SHALL get each start and each end of a suite, a test and a user keyword once. A library that is imported while a user keyword runs SHALL NOT end the report of that keyword.

#### Scenario: A user keyword that calls two libraries

- **WHEN** a user keyword calls keywords of two libraries that share a session
- **THEN** the session gets one start and one end of the suite, the test and the user keyword

#### Scenario: An import in a user keyword

- **WHEN** a user keyword calls one library and then imports another one that shares its session
- **THEN** the session gets the end of the user keyword only when the keyword ends

### Requirement: An import that fails leaves the session to the other libraries

When the server refuses a further import in a session, or does not answer it within `rpc_timeout`, only that import SHALL fail. The other libraries of the session SHALL go on in it.

#### Scenario: A library that the server does not serve

- **WHEN** a suite imports a library, and then one that the server refuses, with the same `uri` and options
- **THEN** the second import fails with the message of the server, and the keywords of the first library run in the session

#### Scenario: The first import is refused

- **WHEN** the server refuses the first of two imports with the same `uri` and options
- **THEN** the second import starts a new session, and its keywords run

#### Scenario: An import that takes too long

- **WHEN** connect retry is enabled, and the server does not answer the second import within `rpc_timeout`
- **THEN** the second import fails with a timeout error that names the library, and the first library keeps its session

### Requirement: A lost connection concerns every library of the session

When the connection of a shared session is lost, the calls of all its libraries SHALL fail or reconnect as the calls of one library do, and so SHALL an import that would join the session. With connect retry, the client SHALL connect once for all of them. Each library SHALL be imported again at its next call, with a warning of its own.

#### Scenario: Without connect retry

- **WHEN** connect retry is not enabled, and the connection is lost during a keyword of one library
- **THEN** the next calls of both libraries in the suite fail with the lost-connection error, without a new connection

#### Scenario: With connect retry

- **WHEN** connect retry is enabled, and the connection is lost during a keyword of one library
- **THEN** the next calls of both libraries run in one new session
- **AND** the first call of each library after the loss logs a warning that names the cause and that the state of the library was reset

#### Scenario: The server stops during a further import

- **WHEN** connect retry is enabled, and the server answers the second import with the code `SHUTTING_DOWN`
- **THEN** the client connects again, and both libraries run in the new session

## MODIFIED Requirements

### Requirement: A changed library definition after a reconnect makes the library unusable until the session ends

After reconnecting following a lost connection, the client SHALL compare the definition of the remote library, including its name, with the one registered when the library was imported. If they differ, it SHALL close the new session, unless another library uses it, and fail the call with a `ConnectionError` stating that the library definition changed. Every further call SHALL fail the same way, without connecting, until the session ends according to `rpc_scope`.

#### Scenario: Server comes back with the same library

- **WHEN** connect retry is enabled
- **AND** the server restarts with the same library, which it imports as a new instance
- **THEN** the next call returns its result

#### Scenario: Server comes back with a different library version

- **WHEN** connect retry is enabled
- **AND** the server restarts with a library whose definition differs from the one registered at import
- **THEN** the next call fails with a `ConnectionError` stating that the library definition changed
- **AND** further calls in the same session fail the same way without opening a connection
- **AND** after the session ended according to `rpc_scope`, the next call starts a new session

#### Scenario: Server comes back with a library of another name

- **WHEN** connect retry is enabled
- **AND** the server restarts with a library whose definition differs from the one registered at import only in its name
- **THEN** the next call fails with a `ConnectionError` stating that the library definition changed

#### Scenario: One of two libraries changed

- **WHEN** connect retry is enabled, two libraries share a session, and the server restarts with another version of one of them
- **THEN** the calls of that library fail with a `ConnectionError` stating that the library definition changed
- **AND** the calls of the other library run in the new session

### Requirement: A remote object from another session fails the call

A keyword call that has a remote object of another session as an argument, or as a part of one, SHALL fail before anything is sent, with a `TypeError` that names the argument, the class from the reference, and that the object belongs to a session that has ended or to a session of another suite, test or import of `JsonRpcRemote`.

#### Scenario: A session that has ended

- **WHEN** a suite with `rpc_scope=TEST` keeps a remote object in a suite variable and passes it to a keyword in the next test
- **THEN** the call fails with a `TypeError` that names the argument and that the object belongs to a session that has ended
- **AND** nothing is sent to the server

#### Scenario: Another import

- **WHEN** a suite imports the same remote library twice under different names, the second time with `rpc_session=own`, and passes a remote object from the first import to a keyword of the second
- **THEN** the call fails with a `TypeError` that names the argument and that the object belongs to a session of another suite, test or import of `JsonRpcRemote`

#### Scenario: A remote object of the suite setup

- **WHEN** a suite setup keeps a remote object in a suite variable, with `rpc_scope=TEST`, and a test passes it to a keyword
- **THEN** the call fails with a `TypeError` that names the argument and that the object belongs to a session of another suite, test or import of `JsonRpcRemote`
- **AND** nothing is sent to the server

#### Scenario: After a reconnect

- **WHEN** the connection was lost and the client reconnected with connect retry, and a suite passes a remote object from before the loss to a keyword
- **THEN** the call fails with a `TypeError` that says that the object belongs to a session that has ended

### Requirement: A pipe URI with a name connects to a server that listens on a pipe

For a `pipe://<name>` URI, the client SHALL connect, within `rpc_timeout`, to the pipe that the text after `pipe://` names. On Windows, a bare name SHALL mean `\\.\pipe\<name>`, elsewhere the path of a Unix domain socket, relative to the working directory unless it is absolute. Connect retry SHALL work as for `tcp://`.

#### Scenario: Server that listens on a pipe

- **WHEN** a suite uses `pipe://<name>`, and a server listens on that pipe with `--pipe-server <name>`
- **THEN** keywords run and return their results

#### Scenario: Two libraries on one server

- **WHEN** a suite imports two libraries with the same `pipe://` URI
- **THEN** the keywords of both run over one connection

#### Scenario: Nobody listens

- **WHEN** nobody listens on the pipe, and connect retry is off
- **THEN** the import fails with an error that names the pipe

#### Scenario: A server that starts later

- **WHEN** `rpc_connect_retry_timeout` is 10 seconds, and a server starts listening on the pipe 2 seconds after the import began
- **THEN** the import succeeds

#### Scenario: Absolute path

- **WHEN** a suite on Linux or macOS uses `pipe://` followed by an absolute path, such as `pipe:///tmp/jsonrpc/robot.sock`
- **THEN** the client connects to the socket file at that path

#### Scenario: URI without a name

- **WHEN** the URI is `pipe://` with nothing after it
- **THEN** the import fails with an error that shows the form `pipe://<name>`
