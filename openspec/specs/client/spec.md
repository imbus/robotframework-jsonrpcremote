# client Specification

## Purpose

Defines the behavior of the `JsonRpcRemote` Robot Framework library: how it starts, uses and ends sessions with a remote server and how it reports failures to Robot Framework.

## Requirements

### Requirement: Keyword failures affect only their own call

When a keyword call fails, the client SHALL report the failure for that call only. This covers a remote keyword that raises, a server that answers the request with a JSON-RPC error, and a request that cannot complete. Later calls in the same session SHALL NOT re-raise that failure.

#### Scenario: Remote keyword raises

- **WHEN** a remote keyword raises an error
- **THEN** the call fails with that error
- **AND** the next keyword call in the same session returns its result

#### Scenario: Server answers a keyword call with a JSON-RPC error

- **WHEN** the server answers a keyword call with a JSON-RPC error
- **THEN** that call fails
- **AND** the next keyword call in the same session is sent to the server and returns its result

### Requirement: A failed session start is not kept

If starting a session fails because the server cannot be reached or the handshake fails, the client SHALL raise that error for the call that started the session and SHALL NOT keep the failed session. The next call SHALL make a new connection attempt.

#### Scenario: Server is not reachable when a session starts

- **WHEN** a session starts while the server is not reachable
- **THEN** the call that started it fails with the connection error
- **AND** the next call, made after the server became reachable, connects again and returns its result

#### Scenario: Server rejects the handshake

- **WHEN** the server rejects the handshake, for example because the requested library is not allowed
- **THEN** the call that started the session fails with the server's error
- **AND** the next call makes a new connection attempt instead of re-raising that error

### Requirement: A timed-out session start is stopped

If a session does not finish starting within `rpc_timeout`, the client SHALL stop it, closing any connection it opened, and SHALL raise a `TimeoutError`. The next call SHALL make a new connection attempt.

#### Scenario: Server accepts the connection but never answers the handshake

- **WHEN** the server accepts the connection but does not answer the handshake within `rpc_timeout`
- **THEN** the call fails with a `TimeoutError`
- **AND** the client closes the connection it opened
- **AND** the next call opens a new connection

### Requirement: A failed session start releases its resources

If starting a session fails, the client SHALL close the connection it opened before it reports the failure. For the `stdio` transport, it SHALL also wait for the server process it spawned to exit, terminating and finally killing it if it does not exit within `rpc_timeout`, before it reports the failure.

#### Scenario: Handshake fails over TCP

- **WHEN** the server rejects the handshake of a session over TCP
- **THEN** the call that started the session fails with the server's error
- **AND** the client has closed the connection

#### Scenario: Handshake fails over stdio

- **WHEN** the server spawned for a `stdio:` URI rejects the handshake
- **THEN** the call that started the session fails with the server's error
- **AND** the spawned server process has exited by the time the failure is reported

### Requirement: Calls never hang on an ended session

A keyword call on a session whose connection handling has ended, or ends before the call has started, SHALL fail with a `ConnectionError`. It SHALL NOT wait forever.

#### Scenario: Call on a session that has ended

- **WHEN** a keyword call is made on a session whose connection handling has already ended
- **THEN** the call fails at once with a `ConnectionError`

#### Scenario: Session ends before the call starts

- **WHEN** a keyword call has been handed over to the session
- **AND** the session's connection handling ends before the call has started
- **THEN** the call fails with a `ConnectionError`

### Requirement: Ending a session never raises

Ending a session SHALL NOT raise. This covers the end of its `rpc_scope`, garbage collection of the library instance, and interpreter exit. Each teardown step SHALL be bounded by `rpc_timeout`, also when the connection or the session's worker do not respond.

#### Scenario: Worker does not respond to the teardown

- **WHEN** a session is ended while its worker does not process the teardown
- **THEN** ending it returns after a bounded time
- **AND** no exception is raised

#### Scenario: Session's event loop is already closed

- **WHEN** a session is ended after its event loop has been closed
- **THEN** ending it returns without raising

### Requirement: Session errors are not printed by the worker thread

Errors that end a session's worker thread SHALL be reported to the caller that is affected by them: the call that started the session, or the keyword call that failed. They SHALL NOT be printed as an unhandled thread exception.

#### Scenario: Session fails to start

- **WHEN** a session fails to start because the server is not reachable
- **THEN** the call that started it fails with the connection error
- **AND** no unhandled exception of the session's worker thread is reported

#### Scenario: Closing the connection is cancelled from outside the session

- **WHEN** a session ends
- **AND** waiting for its connection to close is cancelled by something other than the session itself
- **THEN** the session still releases its connection and, over stdio, reaps its server process
- **AND** no unhandled exception of the session's worker thread is reported

### Requirement: A lost connection fails every later call until the session ends

When the connection of an established session ends without the client closing it and connect retry is not enabled, every following keyword call in that session SHALL fail with a `ConnectionError` whose message is "Connection to '<uri>' was lost: <cause>". This SHALL last until the session ends according to `rpc_scope`. Without connect retry, the client SHALL NOT reconnect on its own.

#### Scenario: Server goes away while the session is idle

- **WHEN** connect retry is not enabled
- **AND** the server goes away while no keyword is running
- **AND** the next keyword call is made
- **THEN** the call fails with `ConnectionError: Connection to '<uri>' was lost: <cause>`

#### Scenario: Further calls in the same session

- **WHEN** connect retry is not enabled
- **AND** the connection of the session has been lost
- **AND** several further keyword calls are made in the same session
- **THEN** each of them fails with the same lost-connection error
- **AND** none of them opens a new connection

#### Scenario: Session ends according to its scope

- **WHEN** the connection of a session with `rpc_scope` `TEST` has been lost
- **AND** the test ends
- **AND** the server is reachable again when the next test makes a keyword call
- **THEN** the call starts a new session and returns its result

### Requirement: The lost-connection message names the cause

The cause in a lost-connection message SHALL be "the connection was closed by the server" when the server closed the connection cleanly. Otherwise it SHALL be the type and message of the error that ended the connection. For the `stdio` transport, the cause SHALL also name the exit code of the server process.

#### Scenario: Server closes the connection cleanly

- **WHEN** the server closes the connection cleanly
- **THEN** the cause in the message is "the connection was closed by the server"

#### Scenario: Connection ends with an error

- **WHEN** the connection ends because of an error, for example a reset connection
- **THEN** the cause in the message names the error's type and message

#### Scenario: stdio server process exits

- **WHEN** the server process spawned for a `stdio:` URI exits with exit code 3
- **THEN** the cause in the message states that the server process exited with code 3

### Requirement: A keyword running when the connection is lost fails and is not sent again

A keyword call that is running when the connection is lost SHALL fail with a `ConnectionError` whose message is "Connection to '<uri>' was lost while running keyword '<name>': <cause>". The client SHALL NOT send that call again.

#### Scenario: Server goes away during a keyword call

- **WHEN** the server goes away while a keyword call is running
- **THEN** the call fails with `ConnectionError: Connection to '<uri>' was lost while running keyword '<name>': <cause>`
- **AND** the server received the call exactly once

### Requirement: Ending a session on the client side is not a loss

When the client ends a session itself, at the end of its `rpc_scope` or when the library is torn down, it SHALL NOT treat that as a lost connection. The next call SHALL start a new session.

#### Scenario: Test with rpc_scope TEST ends

- **WHEN** a test with a session in `rpc_scope` `TEST` ends
- **AND** the next test makes a keyword call
- **THEN** the call starts a new session and returns its result instead of failing with a lost-connection error

### Requirement: Connect retry is an opt-in configured by two options

The client SHALL accept `rpc_connect_retry_timeout`, defaulting to 0 (connect retry disabled), and `rpc_connect_retry_interval`, defaulting to 1 second. Both options and `rpc_timeout` SHALL accept seconds or Robot Framework time strings, also as plain strings. The client SHALL reject invalid or negative values, and an interval of 0 while retry is enabled, at import. These options SHALL NOT be forwarded to the remote library.

#### Scenario: Options given as Robot time strings

- **WHEN** the library is imported with `rpc_connect_retry_timeout=1 minute`, `rpc_connect_retry_interval=2s` and `rpc_timeout=15s`
- **THEN** the client waits up to 60 seconds for a connection, retries every 2 seconds and limits each attempt to 15 seconds

#### Scenario: Invalid option value

- **WHEN** the library is imported with `rpc_connect_retry_timeout=soon`
- **THEN** the import fails with an error that names `rpc_connect_retry_timeout`

#### Scenario: Interval of zero while retry is enabled

- **WHEN** the library is imported with `rpc_connect_retry_timeout=10s` and `rpc_connect_retry_interval=0`
- **THEN** the import fails with an error that names `rpc_connect_retry_interval`

#### Scenario: Options are not forwarded

- **WHEN** the library is imported with the connect retry options and a named init argument for the remote library
- **THEN** the remote library receives only its own init argument

### Requirement: With connect retry every connection attempt is repeated within the window

When connect retry is enabled and a connection attempt fails with a connection failure, the client SHALL try again every `rpc_connect_retry_interval` until an attempt succeeds or `rpc_connect_retry_timeout` has passed. This SHALL apply at library import, when a new session starts and when a lost session is replaced. Each attempt SHALL be limited by `rpc_timeout`.

#### Scenario: Server comes up during the library import

- **WHEN** connect retry is enabled
- **AND** the server starts accepting connections a few seconds after the library import began
- **THEN** the import waits and succeeds

#### Scenario: Server is down when a new session starts

- **WHEN** connect retry is enabled
- **AND** a test with `rpc_scope` `TEST` makes its first keyword call while the server is still starting
- **THEN** the call waits until the server accepts connections and returns its result

### Requirement: Connect retry repeats only connection failures

A connection failure SHALL be a failure to reach the server or to keep the connection while a session starts, such as a refused, reset or closed connection, a pipe that does not exist, or an attempt that exceeds `rpc_timeout`, and an answer of the server with the code `SHUTTING_DOWN` (`-32002`). With connect retry, every other failure of a session start SHALL fail the call at once, with the same error as without connect retry.

#### Scenario: Server does not serve the library

- **WHEN** connect retry is enabled with a window of 10 seconds
- **AND** the server answers the library import with the message `Library 'OtherLibrary' is not available.`
- **THEN** the import fails at once with the message `Library 'OtherLibrary' is not available.`
- **AND** the server receives a single library import

#### Scenario: Library fails to import on the server

- **WHEN** connect retry is enabled with a window of 10 seconds
- **AND** the library fails to import on the server because a module it needs is missing
- **THEN** the import fails at once with the error of the server, which names the missing module

#### Scenario: Server is stopping during the library import

- **WHEN** connect retry is enabled
- **AND** the server answers the first library import with the code `SHUTTING_DOWN`
- **AND** the next attempt reaches a server that imports the library
- **THEN** the import succeeds

#### Scenario: Stopping server without connect retry

- **WHEN** connect retry is disabled
- **AND** the server answers the library import with the code `SHUTTING_DOWN` and the message `server is shutting down`
- **THEN** the import fails at once with the message `server is shutting down`

#### Scenario: URI that the client cannot use

- **WHEN** connect retry is enabled with a window of 10 seconds
- **AND** the library is imported with the URI `htp://127.0.0.1:8271`
- **THEN** the import fails at once with an error that names the unsupported scheme `htp`

#### Scenario: Refused import when a lost session is replaced

- **WHEN** connect retry is enabled
- **AND** the connection of the session is lost
- **AND** the server answers the library import of the next call with the message `Library 'MyLibrary' is not available.`
- **THEN** the call fails at once with the message `Library 'MyLibrary' is not available.`

### Requirement: Connect retry gives up once per outage

If the window passes without a successful connection, the waiting call SHALL fail with a `ConnectionError` naming the URI, the window, the number of attempts and the last error. Until a connection succeeds again, every further call SHALL make exactly one connection attempt without waiting. After a successful connection, the next outage SHALL get the full window again.

#### Scenario: Server stays down

- **WHEN** connect retry is enabled with a window of 2 seconds
- **AND** the server stays down
- **THEN** the first call fails after about 2 seconds with a `ConnectionError` naming the URI, the window, the number of attempts and the last error
- **AND** the next call fails after a single connection attempt, without waiting for the window

#### Scenario: Server comes back after the window expired

- **WHEN** connect retry gave up during an outage
- **AND** the server is reachable again
- **THEN** the next call connects and returns its result
- **AND** a later outage again gets the full window

### Requirement: A reconnect after a lost connection is logged as a warning

When connect retry is enabled, the next call after a lost connection SHALL replace the session. That re-imports the remote library. On success, the client SHALL log a warning naming the cause of the loss, the time until it reconnected, the number of attempts, and that the server-side state was reset; for a `GLOBAL` library whose server states `shared_execution`, that its state is kept unless the server restarted. Connection attempts that do not follow a lost connection SHALL NOT log a warning.

#### Scenario: Server restarts while the session is idle

- **WHEN** connect retry is enabled for a remote library whose scope is not `GLOBAL`
- **AND** the server restarts while the session is idle
- **AND** the next keyword call is made
- **THEN** the call returns its result
- **AND** a warning names the cause of the loss, the time until it reconnected, the number of attempts and the reset of the server-side state

#### Scenario: stdio server process exited

- **WHEN** connect retry is enabled for a `stdio:` URI
- **AND** the server process exits with exit code 3 during a keyword call
- **THEN** that keyword call fails and is not sent again
- **AND** the next call starts a new server process and returns its result
- **AND** the warning names exit code 3

#### Scenario: Reconnect to a GLOBAL library on a server that the client did not start

- **WHEN** connect retry is enabled for a `tcp://` or a `pipe://<name>` URI and a remote library with the scope `GLOBAL`, on a server that states `shared_execution` as `true`
- **AND** the connection is lost while the session is idle
- **AND** the next keyword call is made
- **THEN** the call returns its result
- **AND** the warning says that the library's server-side state is kept unless the server restarted, and not that it was reset

#### Scenario: Reconnect to a GLOBAL library on a server with a process per session

- **WHEN** connect retry is enabled for a `tcp://` or a `pipe://<name>` URI and a remote library with the scope `GLOBAL`, on a server that does not state `shared_execution`
- **AND** the connection is lost while the session is idle
- **AND** the next keyword call is made
- **THEN** the call returns its result
- **AND** the warning says that the library's server-side state was reset

#### Scenario: Reconnect to a GLOBAL library on a server that the client started

- **WHEN** connect retry is enabled for a `stdio:` or a `pipe:<command>` URI and a remote library with the scope `GLOBAL`
- **AND** the server process exits during a keyword call
- **THEN** the next call starts a new server process, with a new instance of the library
- **AND** the warning says that the library's server-side state was reset

### Requirement: A changed library definition after a reconnect makes the library unusable until the session ends

After reconnecting following a lost connection, the client SHALL compare the definition of the remote library, including its name, with the one registered when the library was imported. If they differ, it SHALL close the new session and fail the call with a `ConnectionError` stating that the library definition changed. Every further call SHALL fail the same way, without connecting, until the session ends according to `rpc_scope`.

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

### Requirement: Server log messages are forwarded on every supported Robot Framework version

The client SHALL write every log message that the server sends during a keyword call to Robot Framework's log of that call, with the message's level and HTML flag. This SHALL hold on every Robot Framework version from the minimum that the client's package declares.

#### Scenario: Oldest supported Robot Framework version

- **WHEN** the tests run with the oldest Robot Framework version that the client's package declares
- **AND** a remote keyword logs a message at level INFO
- **THEN** the message appears in Robot Framework's log of that keyword call at level INFO

#### Scenario: HTML message

- **WHEN** a remote keyword logs a message as HTML
- **THEN** the message appears in Robot Framework's log of that keyword call as HTML

### Requirement: Console messages from the server reach the console

When the server marks a log message for the console, the client SHALL write it to Robot Framework's log and to the console. This SHALL also hold on Robot Framework versions before 7.4.

#### Scenario: Console message on a Robot Framework version before 7.4

- **WHEN** the tests run with a Robot Framework version before 7.4
- **AND** the server sends a log message marked for the console during a keyword call
- **THEN** the message appears in Robot Framework's log of that keyword call
- **AND** the message is written to the console

### Requirement: Log messages outside a keyword call are handled like those of a local library

The client SHALL NOT drop a log message that the server sends while no keyword call is running. It SHALL hand the message to Robot Framework from the thread that runs the tests as soon as control returns there, keeping the order in which the messages arrived. Robot Framework then treats it like a message that a local library logs at the same moment.

#### Scenario: Server sends a warning while the library is imported

- **WHEN** the server sends a warning while the remote library is imported
- **THEN** the warning appears among Robot Framework's execution errors, as a warning that a local library logs during its import does

#### Scenario: Server sends an info message while the library is imported

- **WHEN** Robot Framework's syslog is enabled
- **AND** the server sends an info message while the remote library is imported
- **THEN** the message appears in the syslog, as an info message that a local library logs during its import does

#### Scenario: A keyword call starts a new session

- **WHEN** a keyword call starts a new session, for example in the next test with `rpc_scope=TEST`
- **AND** the server sends a log message while the remote library is imported again
- **THEN** the message appears in Robot Framework's log of that keyword call

#### Scenario: Remote library logs a warning when its session ends with its scope

- **WHEN** a session ends with its `rpc_scope`
- **AND** the remote library logs a warning while the server finalizes it
- **THEN** the warning appears among Robot Framework's execution errors, as a warning that a local library's listener logs at that moment does

#### Scenario: Messages keep their order

- **WHEN** the server sends several log messages while no keyword call is running
- **THEN** Robot Framework receives them in the order in which the server sent them

### Requirement: Ending a session does not wait for a worker that has ended

When a session is ended while its worker has already ended or ends meanwhile, ending it SHALL return as soon as the worker has ended, without waiting for `rpc_timeout`. It SHALL NOT leave behind a coroutine or task that Python reports as never awaited or as destroyed while pending.

#### Scenario: Lost session ends with its scope

- **WHEN** the connection of a session has been lost
- **AND** the session ends according to its `rpc_scope` while its worker is just finishing
- **THEN** ending it returns well within `rpc_timeout`
- **AND** Python reports no coroutine that was never awaited and no task that was destroyed while pending

#### Scenario: Worker has already ended

- **WHEN** the worker of a session has ended, but its event loop is not closed yet
- **AND** the session is ended
- **THEN** ending it returns at once
- **AND** Python reports no coroutine that was never awaited

#### Scenario: Connect retry replaces a lost session

- **WHEN** connect retry is enabled
- **AND** a keyword call finds the connection of its session lost and connects again
- **THEN** ending the lost session does not delay the call by `rpc_timeout`

### Requirement: `rpc_scope` accepts the scope names as strings

The client SHALL accept `rpc_scope` as a `SessionScope` member or as the name of one. It SHALL convert a name the way Robot Framework converts an argument to `SessionScope`, ignoring case, spaces and underscores, also when the name comes from Python code. An unknown name SHALL fail the import with an error that lists the valid names.

#### Scenario: Library built on the client passes the scope as a string

- **WHEN** Robot Framework imports a library that subclasses the client and passes `rpc_scope="TEST"`
- **THEN** each test of the suite runs in a session of its own

#### Scenario: Name in a different spelling

- **WHEN** the client is created from Python with `rpc_scope="test"`
- **THEN** its session ends with each test, as with `SessionScope.TEST`

#### Scenario: Unknown name

- **WHEN** the client is created with `rpc_scope="weekly"`, from Python or from a `.robot` file
- **THEN** the import fails with an error that lists `GLOBAL`, `SUITE` and `TEST`

### Requirement: A failed remote keyword fails with the server's message

When a remote keyword fails, the client SHALL fail the keyword call with exactly the message that the server reports for it, without a prefix and without the protocol's error record, as Robot Framework fails a local keyword with the message of its error.

#### Scenario: Remote keyword raises a ValueError

- **WHEN** a remote keyword raises `ValueError("bad value")`
- **THEN** the keyword call fails with the message `ValueError: bad value`

#### Scenario: Remote keyword fails an assertion

- **WHEN** a remote keyword raises `AssertionError("boom")`
- **THEN** the keyword call fails with the message `boom`

### Requirement: A skipped remote keyword skips the test

When the server reports that a remote keyword skipped the test, the client SHALL skip the test with the reported message, as Robot Framework does when a local keyword skips it.

#### Scenario: Remote keyword raises SkipExecution

- **WHEN** a remote keyword raises `SkipExecution("not today")`
- **THEN** the test is skipped with the message `not today`

### Requirement: A continuable failure of a remote keyword lets the test continue

When the server reports a continuable failure of a remote keyword, the client SHALL fail the keyword call as a continuable failure, so that the test runs on and fails at its end with the reported message, as with a local keyword.

#### Scenario: Remote keyword raises ContinuableFailure

- **WHEN** a remote keyword raises `ContinuableFailure("go on")` and the test has further keywords
- **THEN** the further keywords of the test run
- **AND** the test fails with the message `go on`

### Requirement: A fatal failure of a remote keyword stops the run

When the server reports a fatal failure of a remote keyword, the client SHALL fail the keyword call as a fatal error, so that Robot Framework stops the run as it does after a fatal error of a local keyword.

#### Scenario: Remote keyword raises FatalError

- **WHEN** a remote keyword raises `FatalError("stop all")` and the suite has further tests
- **THEN** the test fails with the message `FatalError: stop all`
- **AND** the further tests are not run and fail as stopped by a fatal error

### Requirement: The traceback of a failed remote keyword is logged at DEBUG level

When the server reports the traceback of a failed remote keyword, the client SHALL write it to the log at DEBUG level, as Robot Framework logs the traceback of a failed local keyword.

#### Scenario: Traceback of a failed remote keyword

- **WHEN** a remote keyword raises an error and the server reports its traceback
- **THEN** the log contains that traceback once at DEBUG level under the failed keyword, marked as described in "Debug and trace messages from the server are marked in the log"

### Requirement: A failure that a server reports with a message only is a normal failure

The failure mode, the type and the traceback of a failed remote keyword are optional. When the server reports a failure with a message only, the client SHALL fail the keyword call with that message as a normal failure.

#### Scenario: Server reports only a message

- **WHEN** the server reports a failed remote keyword with the message `boom` and no other fields
- **THEN** the keyword call fails with the message `boom`
- **AND** the test does not continue after it and is not skipped

### Requirement: The client reports its log level to the server

When a session starts, the client SHALL tell the server the log level of the Robot Framework run. When the log level has changed since the client last reported it, for example by `Set Log Level`, the client SHALL report the new level before its next keyword call in that session.

#### Scenario: Log level at the start of a session

- **WHEN** the suite runs with `--loglevel DEBUG` and a session starts
- **THEN** the client reports the log level `DEBUG` to the server

#### Scenario: Log level changed during the run

- **WHEN** a test calls `Set Log Level    TRACE` and then a remote keyword
- **THEN** the client reports the log level `TRACE` to the server before that keyword call

### Requirement: Debug and trace messages from the server are marked in the log

The client SHALL put `[remote] ` in front of the log messages at DEBUG and TRACE level that a server sends and in front of the traceback of a failed remote keyword, so that they can be told from the client's own messages at these levels, such as Robot Framework's `Arguments` and `Return` lines. Messages at other levels SHALL appear unchanged.

#### Scenario: Debug message from the server

- **WHEN** the server sends the log message `details` at DEBUG level
- **THEN** the log contains `[remote] details` at DEBUG level

#### Scenario: Robot Framework's trace lines from both sides

- **WHEN** the suite runs at TRACE level and calls a remote keyword with the argument `value`
- **THEN** the log contains `Arguments: [ 'value' ]` from the client
- **AND** `[remote] Arguments: [ 'value' ]` from the server

#### Scenario: Info message from the server

- **WHEN** the server sends the log message `hello` at INFO level
- **THEN** the log contains `hello` at INFO level

#### Scenario: Traceback of a failed remote keyword is marked

- **WHEN** the server reports a traceback that starts with `Traceback (most recent call last):`
- **THEN** the message at DEBUG level starts with `[remote] Traceback (most recent call last):`

### Requirement: A protocol-level error fails a keyword call with its message

When the server answers a keyword call with a JSON-RPC error, the client SHALL fail the keyword call with exactly the message of the error, without its code, the name of an exception or its data, as a normal failure. The data of the error SHALL go to the log at DEBUG level under the keyword, marked with `[remote] `.

#### Scenario: Unknown keyword

- **WHEN** the server answers a keyword call with the code `-32001` and the message `Keyword 'Gone' not found in library 'MyLibrary'.`
- **THEN** the keyword call fails with the message `Keyword 'Gone' not found in library 'MyLibrary'.`
- **AND** the test does not continue after it and is not skipped

#### Scenario: Data of the error

- **WHEN** the server answers a keyword call with a JSON-RPC error with the message `boom` and the data `details`
- **THEN** the keyword call fails with the message `boom`
- **AND** the log contains `[remote] details` at DEBUG level under the failed keyword

### Requirement: A protocol-level error fails the start of a session with its message

When the server answers the library import of a new session with a JSON-RPC error, the call that started the session SHALL fail with the message of the error, without its code, the name of an exception or the client's own traceback. At a library import, the data of the error SHALL follow the message, marked with `[remote] `, as Robot Framework shows the traceback of a local library that fails to import.

#### Scenario: Refused library import

- **WHEN** the server answers the import of `JsonRpcRemote` in a suite with the message `Library 'OtherLibrary' is not available.`
- **THEN** the import fails with an error that reads `failed: Library 'OtherLibrary' is not available.` after Robot Framework's introduction
- **AND** the error holds neither `RPC Error` nor a traceback

#### Scenario: Data of the error at a library import

- **WHEN** the server answers the import of `JsonRpcRemote` in a suite with the message `boom` and the data `details`
- **THEN** the import error holds the message `boom`, followed by `[remote] details`

#### Scenario: Refused import when a later session starts

- **WHEN** `rpc_scope` is `TEST` and the server answers the import of the next test's session with the message `Library 'OtherLibrary' is not available.`
- **THEN** the keyword call that started the session fails with the message `Library 'OtherLibrary' is not available.`

### Requirement: A connection reset while a session starts fails only the call that started it

If the connection is reset while a session starts, the client SHALL raise a connection error for the call that started the session and SHALL NOT keep the session. The Robot Framework run SHALL go on as after any other failed call: later tests and teardowns run, and the output files are complete.

#### Scenario: Reset during the library import

- **WHEN** a suite imports the library
- **AND** the connection is reset before the server has answered the handshake
- **THEN** the import fails with a connection error, which Robot Framework lists as an execution error
- **AND** the tests of the suite still run
- **AND** the run ends with a complete output file

#### Scenario: Reset when a later session starts

- **WHEN** a keyword call starts a new session
- **AND** the connection is reset before the server has answered the handshake
- **THEN** the keyword fails with a connection error, which `Run Keyword And Expect Error` can expect
- **AND** the next test runs
- **AND** the next call, made after the server became reachable, connects again and returns its result

#### Scenario: Every attempt of connect retry is reset

- **WHEN** connect retry is enabled
- **AND** every attempt within the window is reset before the server has answered the handshake
- **THEN** the call fails with the error that names the window and the number of attempts
- **AND** the run goes on

#### Scenario: The error chain has an end

- **WHEN** a session fails to start because of a connection reset
- **THEN** the error has the reset as its cause
- **AND** following the causes and contexts of the error comes to an end

#### Scenario: Asyncio reports nothing

- **WHEN** a session fails to start because of a connection reset
- **THEN** asyncio reports no exception that was never retrieved

### Requirement: JSON values from the server keep their nesting

The client SHALL accept return values and argument defaults that hold lists and objects nested to any depth, and SHALL hand them over unchanged.

#### Scenario: Return value with nested objects

- **WHEN** a server answers a keyword call with the result `[{"id": 1}, {"id": [2, 3]}]`
- **THEN** the keyword returns that list, with the same objects and lists in it

#### Scenario: Argument default with nested values

- **WHEN** a library definition has an argument with the default `{"a": [1, 2]}`
- **THEN** the argument of the keyword has that dict as its default

#### Scenario: Boolean as a return value

- **WHEN** a server answers a keyword call with a boolean
- **THEN** the keyword returns that boolean, not a number

### Requirement: The source of a remote keyword comes with its line

The client SHALL report the source of a remote keyword to Robot Framework together with the line that the server reports for it, so that what reads the source, such as the spec files of Libdoc and listeners, gets the same as for a local library.

#### Scenario: Source and line

- **WHEN** the server reports the source `/srv/MyLibrary.py` and the line `14` for a keyword
- **THEN** Robot Framework has that source and that line for the keyword

#### Scenario: Spec file of Libdoc

- **WHEN** Libdoc writes a JSON or XML spec file for a remote library whose server reports the lines of its keywords
- **THEN** the spec file holds for each keyword its source and its line

#### Scenario: Source without a line

- **WHEN** the server reports a source and no line for a keyword
- **THEN** Robot Framework has that source and no line for the keyword

#### Scenario: Line without a source

- **WHEN** the server reports a line and no source for a keyword
- **THEN** Robot Framework has no line for the keyword, because it would otherwise pair that line with the source file of the client

### Requirement: Problems that the peer reports reach Robot Framework

The client SHALL write every problem that its peer reports to Robot Framework's log as an error, which also puts it on the console and among the execution errors. The message SHALL name the URI of the server and the problem. A report SHALL NOT fail a keyword call by itself.

#### Scenario: Message without a valid length during a keyword call

- **WHEN** a keyword call is running
- **AND** the server sends a message with the header `Content-Length: abc`
- **THEN** an error that names the URI of the server and holds `abc` appears in Robot Framework's log and on the console
- **AND** the keyword call keeps waiting for its response

#### Scenario: Keyword call that gets its response after a report

- **WHEN** the server sends a message that the peer cannot read during a keyword call
- **AND** a valid response to the keyword call follows
- **THEN** the keyword passes
- **AND** the error stays among Robot Framework's execution errors

#### Scenario: Message without a valid length while the library is imported

- **WHEN** the server answers `robot/initialize` with the header `Content-Length: abc`
- **THEN** the library import fails with a timeout after `rpc_timeout`
- **AND** an error that holds `abc` appears among Robot Framework's execution errors

#### Scenario: Log message with params that cannot be converted

- **WHEN** the server sends a `robot/log` notification whose params cannot be converted
- **THEN** an error that names `robot/log` appears among Robot Framework's execution errors

#### Scenario: Error response without an id

- **WHEN** the server sends an error response with `id: null`, the code `-32700` and the message `bad`
- **THEN** an error that holds the code and the message appears among Robot Framework's execution errors

### Requirement: A log message from the server reaches the console as that of a local library

A log message that does not say whether it is for the console SHALL be handled as Robot Framework handles such a message of a local library: `WARN` and `ERROR` go to the console, other levels do not. On Robot Framework 7.4 and later, `console: false` SHALL keep a message off the console.

#### Scenario: Warning from a remote keyword

- **WHEN** a remote keyword logs a warning or an error
- **THEN** the message appears in Robot Framework's log and on the console, on every supported Robot Framework version

#### Scenario: Info message from a remote keyword

- **WHEN** a remote keyword logs a message at level INFO
- **THEN** the message appears in Robot Framework's log and not on the console

#### Scenario: Warning that is not for the console

- **WHEN** the tests run with Robot Framework 7.4 or later
- **AND** the server sends a warning with `console: false`
- **THEN** the warning appears in Robot Framework's log and not on the console

### Requirement: Argument defaults from the server are used as they arrive

The client SHALL hand every argument default of a library definition to Robot Framework as it arrives and SHALL NOT decode a pickle in it, so that importing a library runs no code from the server on the client. A call without an argument that has a default SHALL send neither the argument nor its default.

#### Scenario: Default as text with a type that the client does not know

- **WHEN** a library definition has a keyword with the argument `button` of the type `mytypes.Button`, which the client cannot import, and the default `"LEFT"`
- **THEN** the keyword is available in Robot Framework
- **AND** Libdoc shows the argument as `button: mytypes.Button = LEFT`

#### Scenario: Default that holds a pickle

- **WHEN** a library definition has the default `{"__pickled__": "<hex>"}`, whose pickle names a module that the client does not have
- **THEN** the keyword is available in Robot Framework
- **AND** the argument has that dict as its default, unchanged

#### Scenario: Call without an argument that has a default

- **WHEN** a keyword has the arguments `f` and `g`, both with defaults
- **AND** it is called once without arguments and once with only `g=5`
- **THEN** neither call sends a value for `f` to the server

### Requirement: The stdio transport works on Windows

On Windows, the client SHALL start the server of a `stdio:` URI and talk to it over its stdin and stdout, as on other platforms, with the requirements for sessions, lost connections and connect retry holding there too.

#### Scenario: Python server

- **WHEN** a suite on Windows uses a `stdio:` URI with `robot-jsonrpcremote-server --stdio`
- **THEN** keywords run and return their results, log messages reach the Robot Framework log, and a failing keyword fails only its call

#### Scenario: Server in another language

- **WHEN** a suite uses a `stdio:` URI with a server written in Node that reads its stdin and writes its stdout with one reader and one writer
- **THEN** keywords run and return their results, with a message of 1 MiB passing in both directions
- **AND** this holds on Linux and macOS as well

#### Scenario: Server that exits during a call

- **WHEN** the server process exits with exit code 3 during a keyword call
- **THEN** the call fails with the lost-connection error that names the exit code

#### Scenario: Wrapper script

- **WHEN** the command of the `stdio:` URI is a `.cmd` file that starts the server
- **THEN** keywords run and return their results

### Requirement: On Windows a backslash in a stdio command is an ordinary character

On Windows, the client SHALL treat a backslash in the command of a `stdio:` URI as an ordinary character, while quotes still group an argument. On other platforms, the client SHALL go on splitting the command as a POSIX shell does.

#### Scenario: Path with backslashes

- **WHEN** the URI is `stdio:C:\path\to\python.exe -m robot_jsonrpcremote_server --stdio Lib`
- **THEN** the client starts `C:\path\to\python.exe` with the remaining arguments

#### Scenario: Quoted path with a space

- **WHEN** the URI is `stdio:"C:\Program Files\tool\server.exe" --stdio`
- **THEN** the client starts `C:\Program Files\tool\server.exe` with the argument `--stdio`

#### Scenario: Backslash on POSIX

- **WHEN** the URI on a POSIX system is `stdio:server my\ library`
- **THEN** the client starts `server` with the single argument `my library`, as before

### Requirement: On Windows a session does not depend on the event loop policy

On Windows, the client SHALL run its session on a proactor event loop, whatever event loop policy the process has set.

#### Scenario: A library has set the selector policy

- **WHEN** the process has set `asyncio.WindowsSelectorEventLoopPolicy`, and a suite uses a `stdio:` URI
- **THEN** the session starts, and keywords run and return their results

### Requirement: A pipe URI with a command starts the server and talks to it over a pipe

For a `pipe:<command>` URI, the client SHALL split the command as for `stdio:`, listen on a new pipe, start the command with `--pipe=<address>` as its last argument, and talk to the server over the first connection to that pipe. The requirements for sessions, lost connections and connect retry SHALL hold as for `stdio:`, and the client SHALL end the server with its session as for `stdio:`.

#### Scenario: Python server

- **WHEN** a suite uses a `pipe:` URI with `robot-jsonrpcremote-server` and a library, without a mode option
- **THEN** keywords run and return their results, log messages reach the Robot Framework log, and a failing keyword fails only its call

#### Scenario: Server in another language

- **WHEN** a suite uses a `pipe:` URI with a server written in Node that connects to the address of its `--pipe=` argument
- **THEN** keywords run and return their results, with a message of 1 MiB passing in both directions, on Linux, macOS and Windows

#### Scenario: Command with backslashes on Windows

- **WHEN** the URI on Windows is `pipe:C:\path\to\server.exe Lib`
- **THEN** the client starts `C:\path\to\server.exe` with the arguments `Lib` and `--pipe=<address>`

#### Scenario: Server that exits during a call

- **WHEN** the server process exits with exit code 3 during a keyword call
- **THEN** the call fails with the lost-connection error that names the exit code

#### Scenario: Server that exits while a child process runs

- **WHEN** a keyword starts a child process that keeps running for 15 seconds, and the next keyword ends the server process with exit code 3
- **THEN** that call fails in less than 10 seconds with the lost-connection error that names the exit code

#### Scenario: A server for each session

- **WHEN** a library with `rpc_scope=TEST` uses a `pipe:` URI
- **THEN** each test runs against a server process of its own, and that process has ended after the test

#### Scenario: Command that cannot be found

- **WHEN** the command of a `pipe:` URI does not exist
- **THEN** the import fails with an error that names the command and says that `pipe://<name>` connects to a server that listens on a pipe

#### Scenario: URI without a command

- **WHEN** the URI is `pipe:` with nothing after it
- **THEN** the import fails with an error that shows the form `pipe:<command>`

### Requirement: A server started over a pipe gets an empty stdin and writes to the stderr of the client

The client SHALL start the server of a `pipe:` URI with the null device as its stdin, and with its stdout going where the stderr of the client process goes, as its stderr does.

#### Scenario: A child process reads stdin

- **WHEN** a keyword starts a child process that inherits stdin and reads it
- **THEN** the child process sees the end of its input at once, and the next keyword call works

#### Scenario: Output of the server

- **WHEN** the server writes text to its stdout, with `os.write(1, ...)` or from a child process
- **THEN** the text appears on the stderr of the client process and not on its stdout

### Requirement: A pipe URI with a name connects to a server that listens on a pipe

For a `pipe://<name>` URI, the client SHALL connect, within `rpc_timeout`, to the pipe that the text after `pipe://` names. On Windows, a bare name SHALL mean `\\.\pipe\<name>`, elsewhere the path of a Unix domain socket, relative to the working directory unless it is absolute. Connect retry SHALL work as for `tcp://`.

#### Scenario: Server that listens on a pipe

- **WHEN** a suite uses `pipe://<name>`, and a server listens on that pipe with `--pipe-server <name>`
- **THEN** keywords run and return their results

#### Scenario: Two libraries on one server

- **WHEN** a suite imports two libraries with the same `pipe://` URI
- **THEN** the keywords of both run, each library over a connection of its own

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

### Requirement: A stdio URI has its command right after the colon

The client SHALL refuse a URI that starts with `stdio://`, with an error that says that the command follows `stdio:` directly, and SHALL start no process for it. For a URI with any other unknown scheme, the error SHALL name `tcp`, `pipe` and `stdio` as the supported schemes.

#### Scenario: stdio with two slashes

- **WHEN** the URI is `stdio://robot-jsonrpcremote-server --stdio MyLibrary`
- **THEN** the import fails with an error that shows `stdio:robot-jsonrpcremote-server --stdio MyLibrary` as the form to write, and no process is started

#### Scenario: Unknown scheme

- **WHEN** the URI is `http://127.0.0.1:8271`
- **THEN** the import fails with an error that names `tcp`, `pipe` and `stdio` as the supported schemes

### Requirement: The command of a pipe or stdio URI can be a list

`uri` SHALL also take a list for a `pipe:` or `stdio:` URI with a command. Its first element SHALL be the scheme, alone or in front of the program, and the other elements SHALL be the further arguments. The client SHALL start the server with these arguments as they are, without splitting or unquoting them, on every platform. It SHALL turn an element that is not a string into a string. A string `uri` SHALL keep its meaning.

#### Scenario: The scheme as an element of its own

- **WHEN** a suite imports a library with `uri=${SERVER}`, where `@{SERVER}` is `pipe:` followed by a list variable with the program of our server and its arguments
- **THEN** the client starts that program with those arguments and `--pipe=<address>`, and keywords run and return their results

#### Scenario: The scheme in front of the program

- **WHEN** the first element of the list is `pipe:` directly followed by the program, as in `pipe:robot-jsonrpcremote-server`
- **THEN** the client starts that program with the other elements as its arguments, as for the scheme as an element of its own

#### Scenario: A stdio command as a list

- **WHEN** the first element of the list is `stdio:`, and the other elements are the program of our server, its arguments and `--stdio`
- **THEN** the client starts the server with those arguments and talks to it over its stdin and stdout

#### Scenario: An argument with a space, a quote or a backslash

- **WHEN** an element of the list holds a space, a quote or a backslash, such as the path of a program in a folder with a space
- **THEN** the server gets it as one argument, unchanged, on Linux, macOS and Windows

#### Scenario: An element that is not a string

- **WHEN** an element of the list is a number, such as `${8271}`
- **THEN** the server gets it as the string `8271`

#### Scenario: A string that looks like a list

- **WHEN** `uri` is the string `['pipe:', 'server']`
- **THEN** the client takes it as a string URI, and the import fails with the error for an unsupported scheme

### Requirement: A list URI is named as the string that it stands for

The client SHALL name a URI that was given as a list in its messages by its string form: the scheme followed by the command, with each argument quoted as a POSIX shell needs it. That string, given as `uri`, SHALL start the server with the same arguments.

#### Scenario: A lost connection

- **WHEN** the server of a list URI exits with exit code 3 during a keyword call
- **THEN** the call fails with the lost-connection error, which names the URI as `pipe:` followed by the command, as in `Connection to 'pipe:<command>' was lost while running keyword '<name>'`, and the exit code

#### Scenario: An argument that needs quotes

- **WHEN** an element of the list holds a space, as in `my library`
- **THEN** the URI in the messages shows it quoted, as in `'my library'`
- **AND** that string, given as `uri`, starts the server with the same arguments as the list

### Requirement: A list without a command is refused

The client SHALL refuse a list for `uri` that holds no command of a `pipe:` or `stdio:` URI when the library is imported, with an error that says that a list holds the command of a `pipe:` or `stdio:` URI, and it SHALL start no process for it.

#### Scenario: An empty list

- **WHEN** `uri` is an empty list
- **THEN** the import fails with that error

#### Scenario: The scheme alone

- **WHEN** `uri` is a list with the element `pipe:` alone
- **THEN** the import fails with that error, and no process is started

#### Scenario: A URI with two slashes

- **WHEN** the first element of the list is a URI with two slashes, such as `tcp://127.0.0.1:8271`, `pipe://robot` or `stdio://robot-jsonrpcremote-server`
- **THEN** the import fails with that error, and no process is started

#### Scenario: No supported scheme

- **WHEN** the first element of the list is a program without a scheme, such as `robot-jsonrpcremote-server`
- **THEN** the import fails with that error, and no process is started

### Requirement: The client states the pickle protocol that it reads

In `initialize`, the client SHALL state the highest pickle protocol of its Python as `pickle_protocol`, unless pickles are turned off with `rpc_pickles`; then it SHALL state none.

#### Scenario: By default

- **WHEN** the client starts a session without `rpc_pickles`
- **THEN** its `initialize` carries `pickle_protocol` with the highest pickle protocol of its Python

#### Scenario: Pickles turned off

- **WHEN** the library is imported with `rpc_pickles=False`
- **THEN** its `initialize` carries no `pickle_protocol`

### Requirement: `rpc_pickles` turns pickles off for the client

The client SHALL accept `rpc_pickles`, defaulting to true, as a boolean or as a text that Robot Framework converts to a boolean. With a false value, the client SHALL send no pickles and SHALL unpickle none. The option SHALL NOT be forwarded to the remote library.

#### Scenario: Turned off from a suite

- **WHEN** a suite imports the library with `rpc_pickles=no`
- **THEN** the session agrees no pickles with the server

#### Scenario: The option is not forwarded

- **WHEN** the library is imported with `rpc_pickles=False` and a named init argument for the remote library
- **THEN** the remote library gets the init argument and not `rpc_pickles`

### Requirement: Keyword values travel in the value format of the protocol

The client SHALL encode the arguments of a keyword call and decode its return value in the value format of the protocol, with the pickles that the session agreed, the declared types of the keyword's arguments and its return type from the library definition, and Robot Framework's `DotDict` as a further dict type.

#### Scenario: Lists and dicts as plain JSON

- **WHEN** a keyword is called with `[1, 2]` and with a dict that `&{dict}` gives
- **THEN** the server gets `[1, 2]` and a plain JSON object, not pickles

#### Scenario: A value without a declared type and pickles agreed

- **WHEN** a keyword without type hints is called with the tuple `(1, 2)` while pickles are agreed
- **THEN** the server gets a pickle of `(1, 2)`

#### Scenario: A return value of a declared class from a server without pickles

- **WHEN** a server that reads no pickles answers a keyword whose return type is `mytypes.Point` with `{"x": 1, "y": 2}`
- **AND** `mytypes` is installed on the client
- **THEN** the keyword returns `Point(x=1, y=2)` of `mytypes.Point`

#### Scenario: A typed value without a declared type

- **WHEN** a server answers a keyword without a return type with `{"__type__": "mytypes.Point", "x": 1, "y": 2}`
- **THEN** the keyword returns `Point(x=1, y=2)`

### Requirement: The client gives Robot Framework the declared classes

The client SHALL give Robot Framework the types of a keyword's arguments with the classes that the library definition names, imported on the client, also inside lists, dicts and unions, so that Robot Framework converts arguments on the client and Libdoc shows the classes. A class that the client cannot import SHALL go to Robot Framework by the name that the definition gives.

#### Scenario: An enum that the client has installed

- **WHEN** a keyword has the argument `color` of the type `mytypes.Color`, an enum installed on the client
- **AND** a suite calls it with `red`
- **THEN** Robot Framework converts the argument on the client to the member `RED`
- **AND** the server gets `"RED"`
- **AND** the spec file of Libdoc describes the enum with its members

#### Scenario: A class that the client cannot import

- **WHEN** a keyword has the argument `at` of the type `notinstalled.Point`
- **THEN** the keyword is available in Robot Framework
- **AND** Libdoc shows the type as `notinstalled.Point`

### Requirement: A keyword value that may not travel fails the call

A keyword call SHALL fail with a `TypeError` that names the argument or the return value, its type, and that the server reads no pickles or that `rpc_pickles` turned them off: for an argument that needs a pickle, before the call is sent; for a return value that arrives as a pickle without the agreement, without unpickling it.

#### Scenario: An argument for a server without pickles

- **WHEN** a keyword without type hints is called with an object of a class that is no dataclass, enum or named tuple, and the server reads no pickles
- **THEN** the call fails with a `TypeError` that names the argument, the class and that the server reads no pickles
- **AND** nothing is sent to the server

#### Scenario: An argument with pickles turned off

- **WHEN** the library is imported with `rpc_pickles=False`, and a keyword is called with such an object
- **THEN** the call fails with a `TypeError` that names `rpc_pickles`

#### Scenario: A pickle without the agreement

- **WHEN** the library is imported with `rpc_pickles=False`, and the server answers with an object that has the key `__pickled__`
- **THEN** the call fails with a `TypeError`
- **AND** the pickle is not unpickled

### Requirement: A return value that does not fit its type fails the call

When a typed return value does not fit its type, its class, declared or named in `__type__`, is not installed on the client, or its `__type__` names none of the supported kinds, the keyword call SHALL fail with a `ValueError` worded as Robot Framework words a failed conversion, naming the return value, the type and the reason.

#### Scenario: A class that is not installed

- **WHEN** a server answers with `{"__type__": "notinstalled.Point", "x": 1}`, and no module `notinstalled` is installed on the client
- **THEN** the call fails with a `ValueError` that names the return value, `notinstalled.Point` and that the module cannot be imported

#### Scenario: A declared class that is not installed

- **WHEN** a server answers a keyword whose return type is `notinstalled.Point` with `{"x": 1, "y": 2}`, and no module `notinstalled` is installed on the client
- **THEN** the call fails with a `ValueError` that names the return value, `notinstalled.Point` and that the module cannot be imported

#### Scenario: A return value that needs nothing of the missing class

- **WHEN** a server answers a keyword whose return type is `list[notinstalled.Point]` with `[]`, or one whose return type is `notinstalled.Point | None` with `null`
- **THEN** the keyword returns `[]` or `None`

#### Scenario: A form that does not fit

- **WHEN** a server answers a keyword whose return type is `mytypes.Point` with `{"x": 1}`, and `Point` needs the field `y`
- **THEN** the call fails with a `ValueError` that names the return value, `mytypes.Point` and the field `y`

### Requirement: A reference from the server becomes a remote object

The client SHALL decode a reference in a return value as an instance of `JsonRpcRemote.RemoteObject` that belongs to the session, whatever return type the keyword declares, also when the declared class is not installed on the client, and also inside lists, dicts, typed values and pickles.

#### Scenario: A returned object

- **WHEN** a remote keyword returns an object that stays on the server
- **THEN** the keyword returns a `RemoteObject` in the suite

#### Scenario: A declared class that is not installed

- **WHEN** a keyword whose return type is `notinstalled.Cart` returns a reference, and no module `notinstalled` is installed on the client
- **THEN** the keyword returns a `RemoteObject`, without a failure

#### Scenario: In a list

- **WHEN** a keyword returns a list of two objects that stay on the server
- **THEN** the keyword returns a list of two `RemoteObject`s, which a `FOR` loop goes through

### Requirement: A remote object shows the description from the server

`str()` and `repr()` of a remote object SHALL give the text of `repr` that the server sent with the reference, so that the Robot Framework log shows it as for a local library.

#### Scenario: Logged

- **WHEN** a suite logs a remote object whose reference carries the `repr` `<Cart with 2 items>`
- **THEN** the log shows `<Cart with 2 items>`

### Requirement: Remote objects for the same object are equal

Two remote objects of the same session SHALL be equal when they stand for the same reference, without a request, or when the server finds their objects equal. Remote objects of different sessions SHALL NOT be equal. The hash of a remote object SHALL be the `hash` that its reference carries; a remote object whose reference carries none SHALL raise `TypeError` for `hash()`. A copy or deep copy of a remote object SHALL be the remote object itself.

#### Scenario: The same object returned twice

- **WHEN** a keyword returns the same object in two calls of a session
- **THEN** `Should Be Equal` passes for the two remote objects

#### Scenario: Two objects that the server finds equal

- **WHEN** two calls return two different objects that compare equal on the server and have the same hash
- **THEN** the two remote objects are equal and have the same hash

#### Scenario: Two different objects

- **WHEN** two calls return two different objects that do not compare equal on the server
- **THEN** the two remote objects are not equal

#### Scenario: A copy

- **WHEN** a dictionary that holds a remote object is copied with `Copy Dictionary` and `deepcopy=True`
- **THEN** the copy holds the same remote object

### Requirement: A remote object travels back as its reference

A remote object that belongs to the session SHALL travel to the server as its reference, as an argument or as a part of one, to any keyword of the library of that session, whatever type the argument declares and whether or not pickles are agreed. Robot Framework SHALL get it unchanged for an argument whose declared class it has no conversion for.

#### Scenario: Back to the library

- **WHEN** `Open Cart` returns a remote object, and a suite calls `Add Item` twice with it and then `Count Items` with it
- **THEN** `Count Items` returns `2`

#### Scenario: A declared class that is installed on the client

- **WHEN** a keyword declares its argument as `shop.Cart | None`, `shop` is installed on the client, and the keyword is called with a remote object for a `shop.Cart`
- **THEN** the server gets the reference, and the keyword gets the cart

#### Scenario: An argument that also takes a text

- **WHEN** a keyword declares its argument as `str | shop.Cart`, and the suite passes a remote object for a `shop.Cart`
- **THEN** the keyword gets the cart, not the text of the remote object

#### Scenario: In a list, with and without pickles

- **WHEN** a keyword without type hints is called with a list that holds a remote object, once with pickles agreed and once with `rpc_pickles=False`
- **THEN** the keyword gets a list that holds the original object both times

### Requirement: The client releases a reference that the suite no longer reaches

When Python collects the last remote object for a reference, the client SHALL release that reference, with the count of results that this remote object got, in a `robot/release_references` notification. It SHALL send it without waiting for another keyword call, and at the latest before the next request of the session. It SHALL send none for a session that has ended.

#### Scenario: A local variable of a keyword

- **WHEN** a user keyword assigns a remote object to a local variable and ends, Python's garbage collection runs, and the suite makes no further call of the library
- **THEN** a release of that reference reaches the server

#### Scenario: Before the next call

- **WHEN** a user keyword assigns a remote object to a local variable and ends, Python's garbage collection runs, and the test then calls a keyword of the same library
- **THEN** the release of that reference reaches the server before that call

#### Scenario: A new remote object while the old one is collected

- **WHEN** the remote object for a reference is collected in one thread while a result that carries the same reference is decoded in another
- **THEN** the release carries only the count of the collected remote object
- **AND** the new remote object keeps the reference valid on the server

#### Scenario: A return value that is not assigned

- **WHEN** a suite calls a keyword that returns an object that stays on the server, without assigning it, and then calls another keyword of the library
- **THEN** a release of that reference reaches the server before the second call

#### Scenario: A suite variable

- **WHEN** a suite keeps a remote object in a suite variable
- **THEN** the client sends no release for it while the suite runs

#### Scenario: A session that has ended

- **WHEN** Python collects a remote object of a session that has ended
- **THEN** the client sends nothing

### Requirement: References work without pickles

Every behavior of remote objects SHALL be the same whether pickles are agreed or not, including when the client turns them off with `rpc_pickles=False` or the server with `--no-pickles`.

#### Scenario: The client turns pickles off

- **WHEN** the library is imported with `rpc_pickles=False`, a keyword returns an object that stays on the server, and the suite passes the remote object to another keyword
- **THEN** that keyword gets the object
- **AND** no pickle travels in either direction

#### Scenario: The server turns pickles off

- **WHEN** the server was started with `--no-pickles`, and a keyword returns a tuple of two objects that stay on the server
- **THEN** the keyword returns a tuple of two remote objects
- **AND** no pickle travels in either direction

### Requirement: A remote object from another session fails the call

A keyword call that has a remote object of another session as an argument, or as a part of one, SHALL fail before anything is sent, with a `TypeError` that names the argument, the class from the reference, and that the object belongs to a session that has ended or to a session of another suite, test or import of `JsonRpcRemote`.

#### Scenario: A session that has ended

- **WHEN** a suite with `rpc_scope=TEST` keeps a remote object in a suite variable and passes it to a keyword in the next test
- **THEN** the call fails with a `TypeError` that names the argument and that the object belongs to a session that has ended
- **AND** nothing is sent to the server

#### Scenario: Another import

- **WHEN** a suite imports the same remote library twice under different names, and passes a remote object from the first import to a keyword of the second
- **THEN** the call fails with a `TypeError` that names the argument and that the object belongs to a session of another suite, test or import of `JsonRpcRemote`

#### Scenario: A remote object of the suite setup

- **WHEN** a suite setup keeps a remote object in a suite variable, with `rpc_scope=TEST`, and a test passes it to a keyword
- **THEN** the call fails with a `TypeError` that names the argument and that the object belongs to a session of another suite, test or import of `JsonRpcRemote`
- **AND** nothing is sent to the server

#### Scenario: After a reconnect

- **WHEN** the connection was lost and the client reconnected with connect retry, and a suite passes a remote object from before the loss to a keyword
- **THEN** the call fails with a `TypeError` that says that the object belongs to a session that has ended

### Requirement: Reading an attribute of a remote object asks the server

Reading an attribute of a remote object whose name does not start with `_` and is not one of its methods SHALL send `robot/get_attribute` and give the value in the result, a remote object for a reference included. Each read SHALL ask the server again.

#### Scenario: Extended variable syntax

- **WHEN** a suite uses `${el.name}` with a remote object for a UI element named `OK`
- **THEN** the variable resolves to `OK`

#### Scenario: An attribute that holds an object

- **WHEN** a suite uses `${attr.value}` where the value is an object that stays on the server
- **THEN** the variable resolves to a remote object for it

#### Scenario: Two reads

- **WHEN** an attribute changes on the server between two reads
- **THEN** the second read gives the new value

### Requirement: Calling a method of a remote object asks the server once

For each name in the `methods` of its reference, a remote object SHALL have a method that sends `robot/call_method` with the arguments, encoded as keyword arguments, and gives the value in the result. Getting the method SHALL send no request.

#### Scenario: A method that returns an object

- **WHEN** a suite uses `${el.parent()}`
- **THEN** one request reaches the server, and the variable resolves to a remote object for the parent

#### Scenario: A method with a remote object as its argument

- **WHEN** a suite uses `${cart.merge($other)}`, where `$other` is a remote object of the same session
- **THEN** the method gets the object that `$other` stands for

#### Scenario: A method as an argument

- **WHEN** a suite passes `${cart.add_item}` to a keyword
- **THEN** the call fails before anything is sent, with a `TypeError` that says that the method of a remote object does not travel

### Requirement: Comparisons and the truth value of a remote object are the server's

`==`, `!=`, `<`, `<=`, `>` and `>=` with a remote object, and `bool()` of it, SHALL send `robot/operation` and give its result. Two remote objects for the same reference of the same session SHALL be equal without a request, and a remote object SHALL NOT be equal to one of another session, without a request. `==` and `!=` with a value that cannot be sent SHALL compare by identity, without a request, as Python does for a comparison that does not apply.

#### Scenario: An attribute compared with its value

- **WHEN** a suite runs `Should Be Equal    ${attr}    OK` with a remote object whose object compares equal to `OK`
- **THEN** the keyword passes

#### Scenario: The truth value

- **WHEN** a suite runs `IF    ${el}` with a remote object whose object is false
- **THEN** the branch does not run

#### Scenario: The same reference

- **WHEN** a suite compares a remote object with itself
- **THEN** they are equal, and no request is sent

### Requirement: A remote object has the operations of its object

A remote object SHALL support `len()`, `in`, `[]`, iteration and calling exactly when the `operations` of its reference name them, each with a `robot/operation` request, calling also with named arguments. A key that is a slice SHALL travel also without pickles.

#### Scenario: A FOR loop over the children of an element

- **WHEN** a suite runs `FOR    ${child}    IN    @{el.children()}`, and the element has four children
- **THEN** the loop runs four times, with a remote object for each child

#### Scenario: An object without operations

- **WHEN** a remote object's reference names no operations
- **THEN** `isinstance(obj, collections.abc.Iterable)` is false, and `len(obj)` raises `TypeError` without a request

#### Scenario: A sequence without `__iter__`

- **WHEN** the object has `__getitem__` and `__len__`, but no `__iter__`, and a suite evaluates `list($shelf)`
- **THEN** it gets the items, as Python's iteration by index ends at the `IndexError` of the server

#### Scenario: A slice without pickles

- **WHEN** a suite with `rpc_pickles=False` uses `${cart}[1:]`
- **THEN** the server gets the slice, and the variable resolves to what `[]` gave there

### Requirement: A remote iterator gives one item per request

`iter()` of a remote object SHALL give the iterator that the server returns, as any result travels, or the remote object itself when its object is an iterator. Each `next()` of a remote iterator SHALL ask for exactly one item, and the end SHALL raise `StopIteration`.

#### Scenario: One item per request

- **WHEN** a suite takes two items from a remote iterator of a generator with ten items
- **THEN** the generator on the server has produced exactly two items

### Requirement: An exception on the server keeps its type where Python relies on it

When a request about a remote object gives an `error`, the client SHALL raise `AttributeError`, `IndexError`, `KeyError`, `StopIteration` or `TypeError` for those types, with the traceback of the server as a note, and otherwise an error whose message names the type and the message from the server.

#### Scenario: hasattr

- **WHEN** a suite evaluates `hasattr($el, 'nonexistent')`
- **THEN** it is false

#### Scenario: Another exception

- **WHEN** a method of the object raises `ValueError: bad item`
- **THEN** the call fails with a message that names `ValueError` and `bad item`

#### Scenario: An index beyond the end

- **WHEN** a suite uses `${shelf}[9]`, and the object has fewer items
- **THEN** the variable fails to resolve with the message of Robot Framework for an index that a sequence does not have

### Requirement: Requests about remote objects of an ended session fail

Reading an attribute, getting or calling a method or applying an operation to a remote object of a session that has ended SHALL fail with a `TypeError` that says that the object belongs to a session that has ended, without a request.

#### Scenario: After the session ended

- **WHEN** a suite with `rpc_scope=TEST` keeps a remote object in a suite variable and uses `${obj.name}` in the next test
- **THEN** the variable fails to resolve with a `TypeError` that says that the object belongs to a session that has ended

### Requirement: The references of a result that the client does not decode are released

When the client does not decode a result in full, because a part of it fails, or not at all, because it no longer waits for it, it SHALL release each reference in the result once, also one inside a pickle, without making a remote object for it, so that the server does not keep its object until the session ends.

#### Scenario: A part that fails

- **WHEN** a keyword returns a value of a class that the client cannot import, and a reference after it
- **THEN** the keyword fails, and the client releases the reference once

#### Scenario: A result that nobody waits for

- **WHEN** a timeout of Robot Framework interrupts a method call of a remote object, and its result with a reference arrives later
- **THEN** the client releases the reference once

### Requirement: A refused request about a remote object says what was tried and on which object

When the server answers a request about a remote object with a JSON-RPC error, the client SHALL fail with an error whose message starts with `Cannot`, says in words what was tried, names the remote object by its description, and ends with the message of the server.

#### Scenario: The truth value with object access turned off

- **WHEN** a suite runs `IF    ${el}`, and the server was started with `--no-object-access`
- **THEN** the condition fails with a message that starts with `Cannot get the truth value of UiNode(runtime_id='mock://button/ok'):` and names `--no-object-access`

#### Scenario: A comparison with object access turned off

- **WHEN** a suite runs `Should Be Equal    ${a}    ${b}` with two remote objects for different references, and the server was started with `--no-object-access`
- **THEN** the keyword fails with a message that starts with `Cannot compare` and the description of `${a}`, and names `==`

#### Scenario: An attribute with object access turned off

- **WHEN** a suite uses `${el.name}`, and the server was started with `--no-object-access`
- **THEN** the variable fails to resolve with a message that contains `Cannot read the attribute 'name' of` and the description of the element

#### Scenario: A reference that the session does not hold

- **WHEN** the server answers a method call with the code `-32602` because the session holds no object for the reference
- **THEN** the call fails with a message that starts with `Cannot call the method` and contains the message of the server

### Requirement: The client names the actions on remote objects in words

The words of an action in such a message SHALL be: `read the attribute '<name>' of <object>`, `call the method '<name>' of <object>`, `compare <object> with <operator>` for `==`, `!=`, `<`, `<=`, `>` and `>=`, `get the truth value of <object>`, `get the length of <object>`, `look for an item in <object>`, `get an item of <object>`, `iterate over <object>`, `get the next item of <object>` and `call <object>`, where `<object>` is the description of the remote object.

#### Scenario: An item

- **WHEN** a suite uses `${shelf}[0]`, and the server refuses the request
- **THEN** the message starts with `Cannot get an item of <Shelf with 2 items>:`

### Requirement: Keyword values declared as a TypedDict travel by the types of their keys

The client SHALL encode an argument and decode a return value whose declared type is a `TypedDict`, also in a union with `None`, by the types of its keys, as the protocol defines, with the pickles that the session agreed or without.

#### Scenario: An argument that the suite gives as text

- **WHEN** a keyword has the argument `overrides` of the type `mytypes.Overrides | None`, a `TypedDict` with the key `timeout` of the type `float` and the key `color` of the type `mytypes.Color`
- **AND** a suite calls it with `overrides={'timeout': 1, 'color': 'red'}`
- **THEN** the call does not fail on the client
- **AND** the keyword gets a dict whose `timeout` is `1.0` and whose `color` is the member `RED`

#### Scenario: A return value

- **WHEN** a keyword whose return type is `mytypes.Plan` returns a dict whose `when` is a `datetime` and whose `color` is the member `RED` of `mytypes.Color`
- **THEN** the keyword returns a dict whose `when` is that `datetime` and whose `color` is the member `RED`, with pickles and without

### Requirement: Keyword values declared as an abstract container travel by the type of their items

The client SHALL encode an argument and decode a return value whose declared type is an abstract container of a list or a dict, such as `Sequence[X]` or `Mapping[str, X]`, by the type of its items, as the protocol defines, with the pickles that the session agreed or without.

#### Scenario: A sequence of points

- **WHEN** a keyword whose argument and return type are `Sequence[mytypes.Point]` gets `[Point(x=1, y=2)]` and returns it
- **THEN** the keyword gets a list of `Point`, and the suite gets the list `[Point(x=1, y=2)]` back, with pickles and without

#### Scenario: A mapping of members

- **WHEN** a keyword whose return type is `Mapping[str, mytypes.Color]` returns `{"a": Color.RED}`
- **THEN** the suite gets the dict `{"a": Color.RED}`, with pickles and without

### Requirement: The client reports the start and end of its scopes to a server that offers it

When the server states `client_scopes` as `true` and the import argument `rpc_client_scopes` is on, the client SHALL report the start and the end of every suite, test and user keyword of the run to the session of the suite or test that runs, with `robot/start_scope` and `robot/end_scope`, and SHALL wait for each answer before the run goes on. Otherwise it SHALL report nothing.

#### Scenario: Nested user keywords

- **WHEN** a test calls the user keyword `Outer`, which calls `Inner`
- **THEN** the client reports the starts of the test, `Outer` and `Inner`, in that order, and their ends in the opposite order

#### Scenario: Calls in a loop

- **WHEN** a user keyword is called in each round of a `FOR` loop
- **THEN** each call is reported with another id

#### Scenario: Suites that do not import the library

- **WHEN** `JsonRpcRemote` is imported with `rpc_scope=GLOBAL` in the suite files `a/child.robot` and `b/sibling.robot` of the folder `root`, and in no other suite
- **THEN** the session gets the starts of `Root` and `A` before that of `Child`, the end of `A` before the start of `B`, and the ends of `B` and `Root` at the end of the run, each with the status of its result

#### Scenario: Library keywords and control structures

- **WHEN** a test runs a `FOR` loop that calls the library keyword `Log`
- **THEN** the client reports neither the loop nor `Log`

#### Scenario: The status of a test

- **WHEN** a test fails with the message `boom`
- **THEN** its end is reported with the status `FAIL` and the message `boom`

#### Scenario: The client waits for the server

- **WHEN** the server takes one second to answer the end of a test
- **THEN** the next test starts only after that answer

#### Scenario: The end of a test with rpc_scope=TEST

- **WHEN** a library is imported with `rpc_scope=TEST` from a server that states `client_scopes`, and a test ends
- **THEN** the session gets the end of the test with the test's status before the client ends the session

#### Scenario: Messages that arrive with a report

- **WHEN** the server sends an error with `robot/log` while it handles the report of the end of a test
- **THEN** the client writes it after the answer, and it shows in the execution errors of the run, as an error of a local library listener does

#### Scenario: A server that does not offer it

- **WHEN** the server states no `client_scopes`
- **THEN** the client sends neither `robot/start_scope` nor `robot/end_scope`

#### Scenario: Turned off for a library

- **WHEN** a library is imported with `rpc_client_scopes=False` from a server that states `client_scopes`
- **THEN** the client sends neither `robot/start_scope` nor `robot/end_scope` to its session

#### Scenario: An outer suite with a session of its own

- **WHEN** the suite setup of an outer suite calls a remote keyword, and a suite below it runs in a session of its own
- **THEN** the session of the outer suite gets the start and the end of the outer suite, and no report of the suite below and its tests
- **AND** the session of the suite below gets the starts of both suites, the reports of its tests, and the end of its own suite

### Requirement: A new session learns the scopes that run already

Before its first report or request to a session that started after the run did, after the library import or a reconnect, the client SHALL report the starts of every suite and test that runs, outermost first, also those that started before `JsonRpcRemote` was imported, and of every user keyword that runs and started after the import.

#### Scenario: A library imported in an inner suite

- **WHEN** `JsonRpcRemote` is imported in the suite `Inner`, which lies in the suites `Root` and `Middle`, and a test of `Inner` starts
- **THEN** the session first gets the starts of `Root`, `Middle` and `Inner`, and then the start of the test

#### Scenario: A reconnect in a user keyword

- **WHEN** the connection is lost and a new session starts while the test `First` runs the user keyword `Prepare`
- **THEN** the new session gets the starts of the suites, of `First` and of `Prepare` before the next request

### Requirement: A session belongs to the suite or test in which it began

With `rpc_scope=SUITE`, the keyword calls of a suite SHALL run in a session of that suite. With `rpc_scope=TEST`, those of a test SHALL run in a session of that test, and those of a suite outside its tests, as in its setup and teardown, in a session of the suite. The session SHALL end when its suite or test ends, and not when another one inside it ends. With `rpc_scope=GLOBAL`, one session SHALL serve the whole run.

#### Scenario: A suite below another one

- **WHEN** an `__init__.robot` and the suites `A` and `B` below it import `JsonRpcRemote` with the same arguments and `rpc_scope=SUITE`, and the suite setup and teardown of the outer suite and the tests of `A` and `B` call remote keywords
- **THEN** the setup and the teardown of the outer suite run in one session, and the tests of `A` and those of `B` each in a session of their own

#### Scenario: The state of an outer suite

- **WHEN** the suite setup of an `__init__.robot` sets a value in the instance of a remote library, with `rpc_scope=SUITE`
- **THEN** a suite below it that imports the library with the same arguments does not find the value
- **AND** the suite teardown of the outer suite finds it

#### Scenario: A suite setup with rpc_scope=TEST

- **WHEN** the suite setup, two tests and the suite teardown of a suite call remote keywords, with `rpc_scope=TEST`
- **THEN** the setup and the teardown run in one session, and each test in a session of its own

#### Scenario: One session for the run

- **WHEN** an `__init__.robot` and the suites below it import `JsonRpcRemote` with the same arguments and `rpc_scope=GLOBAL`
- **THEN** all their keyword calls run in one session

#### Scenario: The end of an inner suite

- **WHEN** a suite below an outer suite with a session of its own ends
- **THEN** the client ends the session of the inner suite before the next suite starts, and that of the outer suite only when the outer suite ends

#### Scenario: A call after the end of a test

- **WHEN** a listener calls a remote keyword after the client has ended the session of a test, with `rpc_scope=TEST`
- **THEN** the call runs in a session that the client ends before the first keyword call of the next test, and the next test runs in a session of its own

### Requirement: The session of the library import goes to the first suite or test that needs it

A session in which no keyword call has been made SHALL pass on to the next suite or test below that starts with the same import of the library, and end with it, so that the client starts no further session for that suite or test.

#### Scenario: The first test with rpc_scope=TEST

- **WHEN** a suite without setup and teardown has two tests that call remote keywords, with `rpc_scope=TEST`
- **THEN** the first test runs in the session that the library import started, and the client connects twice in the run

#### Scenario: An outer suite that only imports the library

- **WHEN** an `__init__.robot` imports `JsonRpcRemote` and calls no remote keyword, and two suites below it import it with the same arguments and `rpc_scope=SUITE`
- **THEN** the first suite runs in the session that the library import started, and the client connects twice in the run

### Requirement: A lost connection concerns only the suite or test of its session

When the connection of a session is lost, or the library definition changed after a reconnect, only the calls of the suite or test to which the session belongs SHALL fail or reconnect. The calls of another suite or test SHALL run in its own session. The warning about the reconnect SHALL appear with the call that replaces the lost session.

#### Scenario: A loss in the setup of an outer suite

- **WHEN** connect retry is not enabled, and the connection is lost during the suite setup of an outer suite, which catches the failure
- **THEN** the suites below it call remote keywords in sessions of their own
- **AND** a remote keyword in the suite teardown of the outer suite fails with the lost-connection error

#### Scenario: A loss before the first keyword call

- **WHEN** connect retry is not enabled, and the connection is lost before the suite setup of an outer suite makes its first call, which fails and is caught
- **THEN** the suites below it call remote keywords in sessions of their own

#### Scenario: The outer suite reconnects later

- **WHEN** connect retry is enabled, the connection is lost in the suite setup of an outer suite, and its attempt to reconnect fails
- **AND** the suites below it connect again
- **THEN** no warning about a reconnect appears in the suites below
- **AND** the suite teardown of the outer suite starts a new session, and the warning about the lost connection appears there

#### Scenario: A changed library definition in an outer suite

- **WHEN** connect retry is enabled, and an outer suite finds another library definition after a reconnect in its suite setup
- **THEN** the suites below it call remote keywords in sessions of their own
- **AND** a remote keyword in the suite teardown of the outer suite fails because the library definition changed
