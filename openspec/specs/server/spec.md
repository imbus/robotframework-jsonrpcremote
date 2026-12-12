# server Specification

## Purpose

Defines the behavior of the `robot-jsonrpcremote-server` runtime: hosting Robot Framework libraries for connected clients over the supported transports, and starting and stopping cleanly.

## Requirements

### Requirement: Stopping closes client connections and exits

When the server is asked to stop (SIGTERM or SIGINT), it SHALL close every client connection and end every session process, and the process SHALL exit with exit code 0 within a bounded time once no keyword is running anymore. This SHALL hold on every supported Python version and whether or not clients are connected.

#### Scenario: Idle client is connected

- **WHEN** a client is connected and no keyword is running
- **AND** the server receives SIGTERM
- **THEN** the client's connection is closed by the server
- **AND** the server process exits with exit code 0 within 10 seconds, without being killed

#### Scenario: No client is connected

- **WHEN** no client is connected
- **AND** the server receives SIGTERM
- **THEN** the server process exits with exit code 0 within 10 seconds, without being killed

#### Scenario: Sessions in processes of their own

- **WHEN** two clients are connected, each with a session in a process of its own, and no keyword is running
- **AND** the server receives SIGTERM
- **THEN** both connections are closed by the server
- **AND** both session processes and the server process exit with exit code 0 within 10 seconds, without being killed

### Requirement: Requests that can no longer run are rejected

Requests that need the Robot runner (importing or finalizing a library, running a keyword) and that are still waiting when the stop begins, or arrive afterwards, SHALL NOT be executed. The server SHALL answer them with a JSON-RPC error with the code `SHUTTING_DOWN` (`-32002`) and the message `server is shutting down`. None of them SHALL stay unanswered.

#### Scenario: Keyword call is waiting when the stop begins

- **WHEN** a keyword call is waiting for the runner
- **AND** the stop begins
- **THEN** the call is answered with the code `-32002` and the message `server is shutting down`
- **AND** the keyword is not executed

#### Scenario: Keyword call arrives after the stop began

- **WHEN** the stop has begun
- **AND** a keyword call arrives before the client's connection is closed
- **THEN** the call is answered with the code `-32002` and the message `server is shutting down`
- **AND** the keyword is not executed

#### Scenario: Library import arrives after the stop began

- **WHEN** the stop has begun
- **AND** a library import arrives before the client's connection is closed
- **THEN** the import is answered with the code `-32002` and the message `server is shutting down`
- **AND** the library is not imported

### Requirement: The result of a running keyword is delivered

A keyword that is running when the stop begins SHALL run to completion. The server SHALL deliver its result to the client before it closes that client's connection.

#### Scenario: Server is stopped during a keyword call

- **WHEN** a keyword is running
- **AND** the server receives SIGTERM
- **THEN** the client receives the keyword's result
- **AND** the server then closes the connection and exits with exit code 0

#### Scenario: Server is stopped during a keyword call in a session process

- **WHEN** a keyword is running in a session process, and another client's session is idle
- **AND** the server receives SIGTERM
- **THEN** the first client receives the keyword's result
- **AND** the server then closes both connections and exits with exit code 0

### Requirement: A failed start is reported as a failure

When the server cannot start, it SHALL log the reason as an error, and the process SHALL exit with a non-zero exit code as soon as the start has failed. It SHALL NOT report that it is up and running, and it SHALL NOT wait for a start timeout before it exits.

#### Scenario: TCP port is in use

- **WHEN** the server is started on a TCP address and port that another process is already listening on
- **THEN** the log contains an error that names the address that could not be bound
- **AND** the log does not state that the server is up and running
- **AND** the process exits with a non-zero exit code without waiting for a start timeout

### Requirement: stdio mode needs a stdin it can watch

In stdio mode, the server SHALL check at start that its stdin is open and can be watched for input, as a pipe or a socket can. If it cannot, the start SHALL fail as a failed start, with an error stating that stdio mode needs such a stdin. A pipe whose writing end is already closed is a valid stdin and ends the server normally.

#### Scenario: stdin is /dev/null

- **WHEN** the server is started in stdio mode with `/dev/null` as stdin
- **THEN** the start fails with an error stating that stdio mode needs a stdin that can be watched, such as a pipe
- **AND** the process exits with a non-zero exit code instead of waiting for input

#### Scenario: stdin is a regular file

- **WHEN** the server is started in stdio mode with a regular file as stdin
- **THEN** the start fails with the same error
- **AND** the process exits with a non-zero exit code

#### Scenario: stdin is a pipe that is already closed

- **WHEN** the server is started in stdio mode with a pipe on stdin whose writing end is already closed
- **THEN** the server starts, sees the end of its input and exits with exit code 0

### Requirement: The server works with every supported Robot Framework version

The server SHALL start, import libraries and run their keywords with every Robot Framework version from the minimum that its package declares.

#### Scenario: Oldest supported Robot Framework version

- **WHEN** the server runs with the oldest Robot Framework version that its package declares
- **AND** a client imports a library whose keywords have arguments with and without default values
- **THEN** the server starts and the import succeeds
- **AND** the library definition marks exactly the arguments that have a default value as having one
- **AND** the client can run the library's keywords

### Requirement: The error of a failed keyword has the message of a local keyword

When a keyword that the server runs fails, the server SHALL report it with the message that Robot Framework shows for the same failure of a local keyword. It SHALL send the whole message, however long: what a report shows is up to the Robot Framework run that called the keyword.

#### Scenario: Keyword raises a ValueError

- **WHEN** a keyword raises `ValueError("bad value")`
- **THEN** the server reports the failure with the message `ValueError: bad value`

#### Scenario: Keyword fails an assertion

- **WHEN** a keyword raises `AssertionError("boom")`
- **THEN** the server reports the failure with the message `boom`

#### Scenario: Keyword fails with a long message

- **WHEN** a keyword fails with a message of 100 lines
- **THEN** the server reports the failure with all 100 lines

### Requirement: The error of a failed keyword names its type and carries its traceback

When a keyword that the server runs fails, the server SHALL report the name of the exception's type and its traceback, which shows the frames of the library code.

#### Scenario: Type and traceback of a failure

- **WHEN** a keyword raises `ValueError("bad value")`
- **THEN** the server reports the type `ValueError`
- **AND** a traceback that contains the line of the library that raised the error

### Requirement: The error of a failed keyword carries its failure mode

When a keyword that the server runs skips the test, fails continuably or fails fatally, as Robot Framework decides it for a local keyword, the server SHALL report the failure mode `SKIP`, `CONTINUABLE` or `FATAL`. Any other failure SHALL carry no failure mode.

#### Scenario: Skip

- **WHEN** a keyword raises `SkipExecution`
- **THEN** the server reports the failure mode `SKIP`

#### Scenario: Continuable failure

- **WHEN** a keyword raises `ContinuableFailure`
- **THEN** the server reports the failure mode `CONTINUABLE`

#### Scenario: Fatal failure

- **WHEN** a keyword raises `FatalError`
- **THEN** the server reports the failure mode `FATAL`

#### Scenario: Normal failure

- **WHEN** a keyword raises `ValueError`
- **THEN** the server reports no failure mode

### Requirement: A fatal failure of a keyword does not stop the server

A fatal failure of a keyword SHALL end only that keyword call. The server SHALL keep running and SHALL run the keywords of later calls, from the same client and from others.

#### Scenario: Keyword call after a fatal failure

- **WHEN** a keyword fails fatally
- **AND** a client then calls a keyword of the server
- **THEN** the server runs that keyword and returns its result

### Requirement: Log messages are forwarded from the client's log level on

The server SHALL forward the log messages that a library logs while it runs a keyword for a client, if their level is at or above the log level that the client reported, DEBUG and TRACE included, and SHALL NOT forward messages below it. A client that has reported no log level gets the messages from INFO on.

#### Scenario: Client at DEBUG

- **WHEN** a client reported the log level `DEBUG` and a keyword logs a DEBUG and a TRACE message
- **THEN** the server forwards the DEBUG message
- **AND** it does not forward the TRACE message

#### Scenario: Client changes its log level

- **WHEN** a client reported the log level `INFO` and later reports `TRACE`
- **AND** a keyword then logs a TRACE message
- **THEN** the server forwards the TRACE message

#### Scenario: Client without a log level

- **WHEN** a client reported no log level and a keyword logs a DEBUG and an INFO message
- **THEN** the server forwards only the INFO message

#### Scenario: Traceback of a failure

- **WHEN** a client reported the log level `DEBUG` and a keyword fails
- **THEN** the server reports the traceback in the error of the keyword call
- **AND** it does not forward the traceback as a log message

### Requirement: What the server prints does not depend on the log level of a client

The server SHALL print its log messages to stderr according to its own options, whatever log level a client reported.

#### Scenario: Library logs for a client at DEBUG

- **WHEN** a client reported the log level `DEBUG` and a library logs a DEBUG message with Python's `logging`
- **THEN** the server forwards the message to the client
- **AND** it does not print the message to stderr

### Requirement: A call before the handshake is answered with NOT_INITIALIZED

The server SHALL answer a request to import a library or to run a keyword that arrives before it has received both `robot/initialize` and `robot/initialized` with a JSON-RPC error with the code `NOT_INITIALIZED` (`-32000`).

#### Scenario: Keyword call before the handshake

- **WHEN** a client sends `robot/run_keyword` before `robot/initialize`
- **THEN** the response is a JSON-RPC error with the code `-32000`

#### Scenario: Library import before the end of the handshake

- **WHEN** a client sends `robot/initialize` and then `robot/import_library` without `robot/initialized`
- **THEN** the response is a JSON-RPC error with the code `-32000`

### Requirement: A call of an unknown keyword is answered with KEYWORD_NOT_FOUND

When a client calls a keyword that the imported library does not have, the server SHALL answer with a JSON-RPC error with the code `KEYWORD_NOT_FOUND` (`-32001`) and a message that names the keyword and the library by its real name, not by its import token.

#### Scenario: Keyword does not exist

- **WHEN** a client calls the keyword `Does Not Exist` of the imported library `MyLibrary`
- **THEN** the response is a JSON-RPC error with the code `-32001` and the message `Keyword 'Does Not Exist' not found in library 'MyLibrary'.`

### Requirement: A refused library import is answered with INVALID_PARAMS

When the server refuses to import a library because it does not serve it, or because the request names no library and the server has no default library, it SHALL answer with a JSON-RPC error with the code `INVALID_PARAMS` (`-32602`) and a message that says why. It SHALL NOT log this as an error.

#### Scenario: Library that the server does not serve

- **WHEN** the server serves only `MyLibrary` and a client imports `OtherLibrary`
- **THEN** the response is a JSON-RPC error with the code `-32602` and the message `Library 'OtherLibrary' is not available.`
- **AND** the server logs no error

#### Scenario: Import without a name

- **WHEN** the server was started without libraries and a client imports a library with an empty name
- **THEN** the response is a JSON-RPC error with the code `-32602` and a message that says that the name is needed
- **AND** the server logs no error

### Requirement: A library that fails to import is reported with Robot Framework's message

When a library fails to import on the server, the server SHALL answer with a JSON-RPC error whose message is the one that Robot Framework shows for a local library, with the traceback of the library's code and the module search path, and without frames of the server's own code.

#### Scenario: Library with a missing dependency

- **WHEN** a client imports a library whose module imports a module that does not exist
- **THEN** the response is a JSON-RPC error whose message names the missing module, the line of the library that imports it and the module search path
- **AND** neither the message nor the data of the response holds a frame of the server's own code

#### Scenario: Library whose initialization fails

- **WHEN** a client imports a library whose `__init__` raises `ValueError("cannot start")`
- **THEN** the response is a JSON-RPC error whose message holds `ValueError: cannot start` and the line of the library that raises it

### Requirement: A keyword error reports only a keyword that ran and failed

The server SHALL answer a keyword call with a `RunKeywordError` only if the keyword ran and failed. It SHALL answer a call that it cannot run or complete for another reason with a JSON-RPC error whose message says why.

#### Scenario: Unknown library token

- **WHEN** a client calls a keyword with a library token that the server does not know
- **THEN** the response is a JSON-RPC error whose message names the token
- **AND** no keyword runs

#### Scenario: Server is stopping

- **WHEN** a keyword call waits for the runner when the stop begins, or arrives after it began
- **THEN** the response is a JSON-RPC error with the message `server is shutting down`

#### Scenario: Return value that cannot be transferred

- **WHEN** a keyword returns a value that cannot be transferred to the client
- **THEN** the response is a JSON-RPC error whose message says why

#### Scenario: Wrong number of arguments

- **WHEN** a client calls a keyword with the wrong number of arguments
- **THEN** the response is a `RunKeywordResult` whose `RunKeywordError` has the message of Robot Framework, as for a local keyword

### Requirement: Error responses carry a traceback only with the server's option

By default, the error responses of the server SHALL carry no traceback, and the server SHALL log the traceback of an unexpected exception. With the option `--send-tracebacks`, the error response for an unexpected exception SHALL also carry its traceback in `data`.

#### Scenario: Server without the option

- **WHEN** the server runs without `--send-tracebacks` and a client calls a keyword with an unknown library token
- **THEN** the JSON-RPC error has no data
- **AND** the server logs the traceback at ERROR level

#### Scenario: Server with the option

- **WHEN** the server runs with `--send-tracebacks` and a client calls a keyword with an unknown library token
- **THEN** the data of the JSON-RPC error holds the traceback
- **AND** the server logs the traceback at ERROR level

### Requirement: JSON values from a client keep their nesting

The server SHALL accept arguments of a library import and of a keyword that hold lists and objects nested to any depth, and SHALL hand them to the library unchanged.

#### Scenario: Argument of a library import

- **WHEN** a client imports a library with the argument `[{"id": 1}]`
- **THEN** the library gets a list with the dict `{"id": 1}`

#### Scenario: Named argument of a library import

- **WHEN** a client imports a library with the named argument `value` set to `{"a": [1, 2]}`, and the library's `__init__` has the type hint `dict` for it
- **THEN** the library gets that dict for `value`

#### Scenario: Argument of a keyword

- **WHEN** a client calls a keyword with the argument `{"a": [1, 2]}` as plain JSON
- **THEN** the keyword gets that dict

#### Scenario: Boolean as an argument of a keyword

- **WHEN** a client calls a keyword with the argument `true`
- **THEN** the keyword gets the boolean `True`, not a number

### Requirement: Strings from a client reach the library unchanged

The server SHALL hand strings from a client to the library as the client sent them, in keyword calls and in library imports, and SHALL NOT resolve variables or escapes in them. The client has already resolved them. The server SHALL still let Robot Framework convert an argument by the signature of the keyword or of the library's `__init__`, as for a local library.

#### Scenario: Backslashes in an argument of a keyword

- **WHEN** a client calls a keyword with the string `C:\temp\new`, `\d+` or `end\`
- **THEN** the keyword gets exactly that string

#### Scenario: Syntax of a variable in an argument of a keyword

- **WHEN** a client calls a keyword with the string `${amount}`, `@{items}`, `&{map}`, `%{PATH}` or `${{1+1}}`
- **THEN** the keyword gets exactly that string
- **AND** the server does not look it up or evaluate it

#### Scenario: Equals sign in an argument of a keyword

- **WHEN** a client calls a keyword that has an argument `value` with the positional string `value=1`
- **THEN** the keyword gets `value=1` as the value of that positional argument

#### Scenario: Strings inside a list or a dict

- **WHEN** a client calls a keyword with a list or a dict that holds the strings `C:\temp` and `${amount}`
- **THEN** the keyword gets a list or a dict that holds exactly these strings

#### Scenario: Named value of a keyword

- **WHEN** a client calls a keyword with a named argument whose value is `C:\temp\new` or `${amount}`
- **THEN** the keyword gets exactly that string for it

#### Scenario: Name of a named argument of a keyword

- **WHEN** a client calls a keyword that takes `**kwargs` with a named argument called `a\b`, `${key}` or `a=b`
- **THEN** the keyword gets a named argument with exactly that name

#### Scenario: Argument of a library import

- **WHEN** a client imports a library with the positional string `C:\temp\new` or `${amount}`
- **THEN** the `__init__` of the library gets exactly that string

#### Scenario: Equals sign in an argument of a library import

- **WHEN** a client imports a library whose `__init__` takes `**kwargs` with the positional string `key=value`
- **THEN** the `__init__` of the library gets `key=value` as a positional value, not as a named argument

#### Scenario: Named value of a library import

- **WHEN** a client imports a library with a named argument whose value is `C:\temp\new` or `${amount}`
- **THEN** the `__init__` of the library gets exactly that string for it

#### Scenario: Name of a named argument of a library import

- **WHEN** a client imports a library whose `__init__` takes `**kwargs` with a named argument called `a\b`, `${key}` or `a=b`
- **THEN** the `__init__` of the library gets a named argument with exactly that name

#### Scenario: String for an argument with a list as its default

- **WHEN** a client calls a keyword whose argument has the default `[1, 2]`, with the string `[3, 4]`
- **THEN** the keyword gets the list `[3, 4]`

#### Scenario: String for an argument with an Enum member as its default

- **WHEN** a client calls a keyword whose argument has a member of an `Enum` as its default, with the string `RIGHT`
- **THEN** the keyword gets the member `RIGHT` of that `Enum`

### Requirement: Keywords that look for control words in their arguments still find them

The server SHALL hand the words `AND`, `ELSE`, `ELSE IF`, `AS` and `WITH NAME` from a client to a keyword as they are, so that a keyword that looks for them in its arguments behaves as in a local call.

#### Scenario: Run Keywords

- **WHEN** a client calls `Run Keywords` of the library `BuiltIn` with the arguments `Log`, `a`, `AND`, `Log` and `b`
- **THEN** the two `Log` keywords run

#### Scenario: Run Keyword If

- **WHEN** a client calls `Run Keyword If` of the library `BuiltIn` with a false condition, a keyword, `ELSE` and a second keyword
- **THEN** the second keyword runs

#### Scenario: Control word as a plain value

- **WHEN** a client calls a keyword with the string `AND` or `ELSE`
- **THEN** the keyword gets exactly that string

### Requirement: A library is imported by the name that the client sent

The server SHALL NOT resolve variables or escapes in the name of a library from a client, so that a client can import a library by a path that holds backslashes or the syntax of a variable.

#### Scenario: Path with the syntax of a variable

- **WHEN** a client imports a library from a file in a directory named `${folder}`, from a server without an allowlist
- **THEN** the import succeeds, and the client gets the definition of the library

#### Scenario: Path with a backslash

- **WHEN** a client imports a library from a path that holds a backslash, from a server without an allowlist
- **THEN** the import succeeds, and the client gets the definition of the library

### Requirement: A keyword with embedded arguments is called by the name from its definition

The server SHALL run a keyword with embedded arguments when a client calls it by the name from the library definition, with the values of the embedded arguments first in the positional arguments. A suite calls such a keyword as it calls a local one.

#### Scenario: Value of an embedded argument

- **WHEN** a library has the keyword `Add ${count} Items`, and a client calls `Add ${count} Items` with the argument `3`
- **THEN** the keyword runs with `3` for `count`

#### Scenario: Call from a suite

- **WHEN** a suite calls `Add 3 Items` of a remote library that has the keyword `Add ${count} Items`
- **THEN** the keyword runs with `3` for `count`, as for a local library

#### Scenario: Value that is not a string

- **WHEN** a client calls `Add ${count} Items` with the argument `[1, 2]`
- **THEN** the keyword gets the list `[1, 2]` for `count`

#### Scenario: Value with backslashes or the syntax of a variable

- **WHEN** a client calls `Add ${count} Items` with the argument `C:\temp` or `${amount}`
- **THEN** the keyword gets exactly that string for `count`

#### Scenario: Further arguments

- **WHEN** a library has the keyword `Copy ${name} To` with a further argument `target`, and a client calls it with the values `a` and `b`, or with `a` and the named argument `target=b`
- **THEN** the keyword runs with `a` for `name` and `b` for `target`

#### Scenario: Embedded argument with a type and its own pattern

- **WHEN** a library has the keyword `Wait ${seconds:\d+} Seconds` whose argument has the type `int`, and a client calls it by that name with the argument `5`
- **THEN** the keyword gets the integer `5`

#### Scenario: Name that also fits other keywords

- **WHEN** a library has the keywords `Do ${what}`, `${who} Now` and `Do ${what} Now`, and a client calls `Do ${what} Now`
- **THEN** the keyword `Do ${what} Now` runs

#### Scenario: Name with the values filled in

- **WHEN** a library `MyLibrary` has the keyword `Add ${count} Items`, and a client calls `Add 3 Items`
- **THEN** the response is a JSON-RPC error with the code `-32001` and the message `Keyword 'Add 3 Items' not found in library 'MyLibrary'.`

### Requirement: The server leaves the console to the client

The server SHALL leave `console` out of the `robot/log` notifications for the log messages that it forwards from Robot Framework, so that the client handles them as messages of a local library.

#### Scenario: Keyword logs a warning

- **WHEN** a keyword logs a warning on the server
- **THEN** the `robot/log` notification has no `console`

#### Scenario: Keyword logs an info message

- **WHEN** a keyword logs a message at level INFO on the server
- **THEN** the `robot/log` notification has no `console`

### Requirement: Argument defaults in a library definition are JSON scalars or text

In a library definition, the server SHALL send an argument default that is `null`, a string, a boolean or a finite number as that value, and any other default as a string with the text that Libdoc shows for it. The import SHALL succeed whatever the defaults of the library are, and a keyword called without such an argument SHALL run with its real default.

#### Scenario: Defaults that are JSON scalars

- **WHEN** a client imports a library with a keyword whose defaults are `None`, `"x"`, `True`, `5` and `1.5`
- **THEN** the definition carries the defaults `null`, `"x"`, `true`, `5` and `1.5`

#### Scenario: A list and a dict as defaults

- **WHEN** a client imports a library with a keyword whose defaults are `[1, 2]` and `{"a": 2}`
- **THEN** the definition carries the strings `"[1, 2]"` and `"{'a': 2}"`

#### Scenario: Enum members as defaults

- **WHEN** a client imports a library with a keyword whose defaults are the member `LEFT` of an `Enum` and the member `RED` of an `IntEnum`
- **THEN** the definition carries the strings `"LEFT"` and `"RED"`

#### Scenario: A default that cannot be pickled

- **WHEN** a client imports a library with a keyword whose default is a lambda
- **THEN** the import succeeds
- **AND** the definition carries a string for that default that starts with `<function`

#### Scenario: Floats that JSON cannot carry

- **WHEN** a client imports a library with a keyword whose defaults are an infinite float and NaN
- **THEN** the definition carries the strings `"inf"` and `"nan"`

#### Scenario: A keyword called without the argument

- **WHEN** a keyword has the default `lambda: 1` for its argument `f` and returns `f()`
- **AND** a client calls the keyword without `f`
- **THEN** the call returns `1`

### Requirement: The library definition carries the name of the library

The server SHALL put the name of the library into its definition, as Robot Framework names the library when it is imported without an alias, and not the token of the import.

#### Scenario: Library imported by its name

- **WHEN** a client imports the library `EndToEndLib`
- **THEN** the name in the definition is `EndToEndLib`
- **AND** the token of the import differs from it

#### Scenario: Library imported from a path

- **WHEN** a client imports a library from the file `PathLib.py` by its path
- **THEN** the name in the definition is `PathLib`

#### Scenario: Two imports of one library

- **WHEN** two clients import the same library
- **THEN** both definitions carry the same name
- **AND** the two tokens differ

### Requirement: The libraries of a client that disconnects are finalized

When a client disconnects, the server SHALL finalize every library that it imported for that client, also a library whose import was still running when the client disconnected. Such a library SHALL be finalized once its import has completed.

#### Scenario: Disconnect after the import

- **WHEN** a client imports a library and disconnects without finalizing it
- **THEN** the server finalizes the library once

#### Scenario: Disconnect while the import runs

- **WHEN** a client disconnects while the server imports a library for it
- **THEN** the server finalizes the library once the import has completed

#### Scenario: Disconnect while the import runs, with another library

- **WHEN** a client has imported one library and disconnects while the server imports a second one for it
- **THEN** the server finalizes both libraries, each once

### Requirement: Library imports leave no messages behind in the server

The server SHALL NOT keep the messages that Robot Framework logs for a library import once the import has completed, so that the memory of the server does not grow with each session.

#### Scenario: Many sessions in a row

- **WHEN** clients import and finalize a library 100 times in a row
- **THEN** the server keeps none of the messages that Robot Framework logged for these imports

### Requirement: In stdio mode only protocol messages reach the client

In stdio mode, what a library, a child process or Robot Framework writes to the server's stdout SHALL appear on the server's stderr and SHALL NOT reach the client as part of the connection. The connection SHALL keep working afterwards.

#### Scenario: Child process that writes to stdout

- **WHEN** a keyword starts a child process that inherits stdout and writes to it, with `subprocess` or `os.system()`
- **THEN** the keyword call returns its result, and the next keyword call works
- **AND** the text appears on the server's stderr

#### Scenario: Direct write to file descriptor 1

- **WHEN** a keyword calls `os.write(1, ...)`
- **THEN** the keyword call returns its result, and the next keyword call works
- **AND** the text appears on the server's stderr

#### Scenario: Console output of a library

- **WHEN** a keyword calls `logger.console()`
- **THEN** the keyword call returns its result, and the next keyword call works
- **AND** the text appears on the server's stderr

#### Scenario: Output after a keyword returned

- **WHEN** a thread that a keyword started prints after the keyword returned
- **THEN** the next keyword call works
- **AND** the text appears on the server's stderr

#### Scenario: print in a keyword

- **WHEN** a keyword calls `print()`
- **THEN** Robot Framework captures the text and logs it as usual, as it does over TCP

### Requirement: In stdio mode a child process sees an empty stdin

In stdio mode, a child process that a keyword starts and that reads the stdin it inherited SHALL see the end of its input at once, and SHALL NOT receive any part of the connection's data.

#### Scenario: A child process reads stdin

- **WHEN** a keyword starts a child process that inherits stdin and reads it
- **THEN** the child process sees the end of its input, and the next keyword call works

### Requirement: In stdio mode a child process does not hide the end of the server

If the server process ends while a child process that a keyword started still runs, the client SHALL see the end of the connection when the server process ends, and not when the child process ends.

#### Scenario: Server exits while a child process runs

- **WHEN** a keyword starts a child process that keeps running for 15 seconds, and the next keyword ends the server process with exit code 3
- **THEN** that call fails in less than 10 seconds with the lost-connection error that names the exit code

### Requirement: stdio mode works on Windows

On Windows, the server SHALL serve one client over its stdin and stdout in stdio mode with the pipes of any parent: overlapped pipes, as `create_stdio_subprocess()` creates them, and synchronous pipes, as `subprocess.PIPE` and Node's default create them. The requirements for stdio mode SHALL hold there as on other platforms.

#### Scenario: Keywords and the moved streams

- **WHEN** a client on Windows starts the server in stdio mode, and a keyword starts a child process that writes to stdout and reads stdin
- **THEN** the keyword call returns its result, the next keyword call works, and the text appears on the server's stderr

#### Scenario: Started with synchronous pipes

- **WHEN** the server is started in stdio mode with `subprocess.PIPE` for stdin and stdout, and a client talks to it over these pipes
- **THEN** the client imports a library, and its keywords run and return their results

#### Scenario: End of the input

- **WHEN** the client closes the server's stdin
- **THEN** the server stops and exits with exit code 0

### Requirement: On Windows stdio mode needs pipes

On Windows, the server in stdio mode SHALL treat a stdin that is not a pipe as a failed start, with the error stating that stdio mode needs a stdin that can be watched, as on other platforms.

#### Scenario: Null device on stdin

- **WHEN** the server is started in stdio mode with the null device as stdin
- **THEN** the start fails with that error, and the process exits with exit code 1

#### Scenario: Regular file on stdin

- **WHEN** the server is started in stdio mode with a regular file as stdin
- **THEN** the start fails with that error, and the process exits with exit code 1

### Requirement: In pipe mode the server serves the client whose pipe it connects to

With `--pipe <name>`, `--pipe=<name>`, or `--mode pipe` and `--pipe-name <name>`, the server SHALL connect to the pipe of that name, serve the client that listens there, and exit with exit code 0 when the connection ends. On Windows, a bare name SHALL mean `\\.\pipe\<name>`, elsewhere the path of a Unix domain socket. If nobody listens there, the start SHALL fail as a failed start, with an error that names the pipe.

#### Scenario: A client that listens on a pipe

- **WHEN** a client listens on a pipe and starts the server with `--pipe=<address>` as its last argument
- **THEN** the client imports a library, and its keywords run and return their results

#### Scenario: The end of the connection

- **WHEN** the client closes the connection
- **THEN** the server stops and exits with exit code 0

#### Scenario: Nobody listens on the pipe

- **WHEN** the server is started with `--pipe` and a name that nobody listens on
- **THEN** the start fails with an error that names the pipe
- **AND** the process exits with exit code 1 without stating that it is up and running

#### Scenario: The name as the next argument

- **WHEN** the server is started with `--pipe <name>` instead of `--pipe=<name>`
- **THEN** it connects to the same pipe

### Requirement: In pipe-server mode the server listens on a pipe for any number of clients

With `--pipe-server <name>`, or `--mode pipe-server` and `--pipe-name <name>`, the server SHALL listen on the pipe of that name, with the names of pipe mode, and serve any number of clients until it is stopped, as in TCP mode. If the name is in use, the start SHALL fail as a failed start, with an error that names the pipe. When it stops on Linux or macOS, it SHALL remove its socket file.

#### Scenario: Two clients at once

- **WHEN** two clients connect to the server at the same time and import a library
- **THEN** the keywords of both run and return their results

#### Scenario: The log names the pipe

- **WHEN** the server is started with `--pipe-server robot`
- **THEN** its log names the pipe it listens on: `\\.\pipe\robot` on Windows, `robot` elsewhere

#### Scenario: The name is in use

- **WHEN** the server is started with `--pipe-server` and the name of a pipe that another server listens on
- **THEN** the start fails with an error that names the pipe
- **AND** the process exits with exit code 1 without stating that it is up and running
- **AND** the other server still accepts clients

#### Scenario: Stopping

- **WHEN** the server on Linux or macOS gets SIGINT or SIGTERM while a client is connected
- **THEN** it closes the connection and exits with exit code 0
- **AND** its socket file is gone

### Requirement: A value from the environment that its option does not take is a usage error

When an environment variable that sets the default of an option holds a value that the option does not take, the server SHALL end with a usage error that names the option and the value, as for that value on the command line, and exit with exit code 2 before it starts, without a traceback. A value on the command line SHALL take precedence over the environment variable, also over an invalid value.

#### Scenario: The port from the environment is not a number

- **WHEN** the server is started with `ROBOT_JSONRPC_PORT=abc` and without `--port`
- **THEN** it ends with a usage error that names `--port` and `abc`
- **AND** it exits with exit code 2, without a traceback and without stating that it is up and running

#### Scenario: A valid port from the environment is used

- **WHEN** the server is started with `ROBOT_JSONRPC_PORT=9001` and without `--port`
- **THEN** it takes the port 9001 as a number, as for `--port 9001`

#### Scenario: The mode from the environment is unknown

- **WHEN** the server is started with `ROBOT_JSONRPC_MODE=tpc` and without a mode option
- **THEN** it ends with a usage error that names `--mode` and `tpc` and lists the modes, as for `--mode tpc`
- **AND** it exits with exit code 2, without a traceback

#### Scenario: A pipe mode from the environment

- **WHEN** the server is started with `ROBOT_JSONRPC_MODE=pipe-server` and `ROBOT_JSONRPC_PIPE_NAME=<name>`, and without a mode option
- **THEN** it listens on that pipe, as for `--pipe-server <name>`

#### Scenario: The command line takes precedence over an invalid value

- **WHEN** the server is started with `ROBOT_JSONRPC_PORT=abc` and `ROBOT_JSONRPC_MODE=tpc`, and with `--port 9000` and `--stdio`
- **THEN** it takes the port 9000 and the mode `stdio`, without an error about the environment

### Requirement: In one shared execution a GLOBAL library is shared by all clients

With `--no-session-processes`, a library with the scope `GLOBAL` SHALL have one instance per set of import arguments for the lifetime of the server process. Every import of it with the same arguments, by any client and in any session, SHALL use that instance. A library with the scope `SUITE` or `TEST` SHALL get a new instance for every import.

#### Scenario: Counter in a GLOBAL library over several sessions

- **WHEN** the server runs with `--no-session-processes`
- **AND** two sessions one after the other import the same `GLOBAL` library and each calls a keyword that counts the calls of its instance
- **THEN** the calls return 1 and 2

#### Scenario: Counter in a SUITE or TEST library over several sessions

- **WHEN** two sessions one after the other import the same `SUITE` library and the same `TEST` library and call their counting keywords
- **THEN** every call returns 1

### Requirement: In one shared execution finalizing a GLOBAL library for one client leaves it to the others

With `--no-session-processes`, when one client's import of a `GLOBAL` library is finalized, the server SHALL keep the shared instance and the library's listeners for the other clients. The server SHALL close the library's listeners only when it stops on SIGTERM or SIGINT, calling their `close` method once.

#### Scenario: One client finalizes while another uses the library

- **WHEN** the server runs with `--no-session-processes`
- **AND** two clients import the same `GLOBAL` library, which has a listener of its own
- **AND** the session of the first client ends, which finalizes its import
- **THEN** the next call of the second client returns the next count of the same instance
- **AND** the library's listener receives the events of that call
- **AND** the listener's `close` method has not been called

#### Scenario: The server stops

- **WHEN** the server runs with `--no-session-processes` and stops on SIGTERM after clients used a `GLOBAL` library whose listener has a `close` method, while one of them is still connected
- **THEN** the listener's `close` method is called once

### Requirement: The server states the pickle protocol that it reads

In its answer to `initialize`, the server SHALL state the highest pickle protocol of its Python as `pickle_protocol`, unless pickles are turned off; then it SHALL state none. For each client, it SHALL send and unpickle pickles only as agreed with that client.

#### Scenario: By default

- **WHEN** a client initializes a session with the server started without a pickle option
- **THEN** the answer carries `pickle_protocol` with the highest pickle protocol of the server's Python

#### Scenario: Pickles turned off

- **WHEN** the server was started with `--no-pickles`
- **THEN** its answer to `initialize` carries no `pickle_protocol`

#### Scenario: A client that reads no pickles

- **WHEN** one client states no `pickle_protocol` and another states one
- **THEN** the server sends pickles only to the second client

### Requirement: `--no-pickles` and `ROBOT_JSONRPC_PICKLES` turn pickles off for the server

The server SHALL read pickles by default. `--no-pickles` SHALL turn them off and `--pickles` on. `ROBOT_JSONRPC_PICKLES` SHALL set the default with a text that Robot Framework converts to a boolean, ignoring case: `true`, `yes`, `on` or `1`, or `false`, `no`, `off`, `0`, `none` or the empty text. Any other value SHALL be a usage error, as for the other environment variables, and an option on the command line SHALL take precedence.

#### Scenario: Turned off from the environment

- **WHEN** the server is started with `ROBOT_JSONRPC_PICKLES=no` and without a pickle option
- **THEN** its answer to `initialize` carries no `pickle_protocol`

#### Scenario: The command line takes precedence

- **WHEN** the server is started with `ROBOT_JSONRPC_PICKLES=off` and `--pickles`
- **THEN** its answer to `initialize` carries `pickle_protocol`

#### Scenario: A value that is no truth value

- **WHEN** the server is started with `ROBOT_JSONRPC_PICKLES=maybe`
- **THEN** it ends with a usage error that names `ROBOT_JSONRPC_PICKLES` and `maybe`
- **AND** it exits with exit code 2, without a traceback

### Requirement: The library definition names classes with their module and states return types

In a library definition, the server SHALL write the type of an argument with the module and qualified name of each class in it, such as `mytypes.Point`, and a built-in or standard type by the name that Robot Framework gives it, such as `int` or `datetime`, if Robot Framework resolves that name back to the type, else also by module and qualified name. Each keyword definition SHALL carry its return type in the same way, or none if the keyword declares none or the server cannot resolve it.

#### Scenario: Argument and return types of classes

- **WHEN** a library has the keyword `paint(self, color: Color, at: list[Point] | None = None) -> Point`, whose classes come from the module `mytypes`
- **THEN** its definition gives the types `mytypes.Color` and `list[mytypes.Point] | None`
- **AND** the return type `mytypes.Point`

#### Scenario: A keyword without a return type

- **WHEN** a keyword declares no return type
- **THEN** its definition carries no return type

#### Scenario: A return type that the server cannot resolve

- **WHEN** a keyword declares the return type `"NoSuchType"`, which names no class that the server can import
- **THEN** its definition carries no return type

#### Scenario: A type that Robot Framework does not resolve by its name

- **WHEN** a keyword declares the return type `Iterable[str]` of `collections.abc`
- **THEN** its definition gives the return type `collections.abc.Iterable[str]`

#### Scenario: Standard types

- **WHEN** a keyword has the argument `when: datetime`
- **THEN** its definition gives the type `datetime`

### Requirement: Keyword values travel in the value format of the protocol

The server SHALL decode the arguments of a keyword call by the declared types of the keyword's signature and encode its return value by the declared return type, in the value format of the protocol, with the pickles agreed with the client and Robot Framework's `DotDict` as a further dict type. Arguments in a typed form SHALL become the types of the signature, dataclasses included, before the keyword runs.

#### Scenario: A dataclass argument

- **WHEN** a client calls a keyword with the argument `at: mytypes.Point` with `{"x": 1, "y": 2}`
- **THEN** the keyword gets `Point(x=1, y=2)` of `mytypes.Point`

#### Scenario: An enum given by name, as Robot Framework converts it

- **WHEN** a client calls a keyword with the argument `color: mytypes.Color` with `"red"`
- **THEN** the keyword gets the member `RED`, as a local library would

#### Scenario: A declared return value without pickles

- **WHEN** a keyword whose return type is `mytypes.Point` returns `Point(x=1, y=2)` to a client that reads no pickles
- **THEN** the result is `{"x": 1, "y": 2}`

#### Scenario: A return value without a declared type

- **WHEN** a keyword without a return type returns `Point(x=1, y=2)`, once to a client that reads no pickles and once to a client with pickles agreed
- **THEN** the first result is `{"__type__": "mytypes.Point", "x": 1, "y": 2}`
- **AND** the second result is a pickle

### Requirement: An argument that may not travel or does not fit is refused before the keyword runs

The server SHALL answer a keyword call with the code `-32602`, without running the keyword, when an argument holds a pickle that was not agreed, names a class that the server cannot import or a kind that is not built, or holds a typed form that does not fit its type. The message SHALL name the argument and be worded as Robot Framework words a failed conversion. Where Robot Framework converts an argument itself, a failed conversion SHALL be reported as for a local library.

#### Scenario: A pickle without the agreement

- **WHEN** the server was started with `--no-pickles`, and a client sends an argument with the key `__pickled__`
- **THEN** the response is a JSON-RPC error with the code `-32602` whose message names the argument and says that the server reads no pickles
- **AND** the keyword does not run
- **AND** the pickle is not unpickled

#### Scenario: A dataclass form that does not fit

- **WHEN** a client calls a keyword with the argument `at: mytypes.Point` with `{"x": 1}`, and `Point` needs the field `y`
- **THEN** the response is a JSON-RPC error with the code `-32602` whose message has the form `Argument 'at' got value ... that cannot be converted to mytypes.Point: ...` and names the field `y`
- **AND** the keyword does not run

#### Scenario: An enum given by a name that it does not have

- **WHEN** a client calls a keyword with the argument `color: mytypes.Color` with `"BLUE"`, which is no member
- **THEN** the call fails as for a local library, with the message of Robot Framework that `BLUE` cannot be converted to `Color`

### Requirement: The server keeps the objects of a session that travel as references

The server SHALL keep each object that it sends to a client as a reference, by a strong reference of its own, until the client has released every result that carried it or the connection of that session ends. The objects of one session SHALL NOT be reachable from another session.

#### Scenario: An object returned and passed back

- **WHEN** a keyword returns an object that stays on the server, and the client passes the remote object to a keyword that checks whether it got that same object
- **THEN** the keyword gets the same object, not a copy

#### Scenario: An object that only the server holds

- **WHEN** a keyword returns an object that the library does not keep itself, and the suite passes the remote object to another keyword later in the same test
- **THEN** the second keyword gets the object

#### Scenario: An object without weak references

- **WHEN** a keyword returns an object whose class allows no weak references, such as a class with `__slots__` and no `__weakref__`, and that pickle cannot copy
- **THEN** the client gets a reference
- **AND** passing the remote object to a keyword gives that keyword the object

#### Scenario: A GLOBAL library shared by two clients

- **WHEN** the server runs with `--no-session-processes`, and a `GLOBAL` library returns the same object to two clients
- **THEN** each client gets a reference that its own session issued, and the end of one session leaves the reference of the other usable

### Requirement: The server drops an object once every result that carried it is released

The server SHALL count, per reference, the results that carried it, once per result and only for results that hold the reference as sent, and SHALL drop the object when the client has released as many as it sent. A reference that it sent again while a release was on its way SHALL stay valid. A release of a reference that the session does not hold SHALL be ignored.

#### Scenario: Released once after one result

- **WHEN** the server sent a reference in one result, and the client releases it with the count `1`
- **THEN** the server no longer holds the object

#### Scenario: An object without weak references is released

- **WHEN** the object of a released reference allows no weak references, and nothing else holds it
- **THEN** the server no longer holds it, and Python deletes it

#### Scenario: A part that the sent result leaves out

- **WHEN** encoding a result keeps an object for a part of it, and the result as sent leaves that part out, such as a field that its class leaves out of its own pickling
- **THEN** the server does not hold the object afterwards

#### Scenario: Sent again while a release is on its way

- **WHEN** the server sent a reference in two results, and the client releases it with the count `1`
- **THEN** the server still holds the object
- **AND** a keyword call with that reference gets the object

#### Scenario: Returned again after it was dropped

- **WHEN** the server dropped an object, and a keyword returns the same object again
- **THEN** the client gets a new reference that works

#### Scenario: An unknown release

- **WHEN** the client releases a reference that the session does not hold
- **THEN** the server ignores it, without an error

### Requirement: A release takes effect after the requests that came before it

The server SHALL apply a `robot/release_references` notification only after the arguments of all keyword calls of the session that arrived before it have been decoded.

#### Scenario: A release behind a call that carries the reference

- **WHEN** a client sends a keyword call whose argument is the reference `X`, and right after it a release of `X` for every result that carried it
- **THEN** the keyword gets the object
- **AND** the server no longer holds the object afterwards

### Requirement: The server drops all objects of a session when its connection ends

When the connection of a session ends, the server SHALL drop every object that the session still holds, in the thread that runs the keywords, before it finalizes the libraries of that connection. When the client finalizes the last library of its session, the server SHALL drop them before it finalizes that library.

#### Scenario: The connection ends

- **WHEN** the connection of a session that holds objects ends
- **THEN** the server no longer holds them, before the libraries of the connection are finalized

#### Scenario: The client ends the session

- **WHEN** the client finalizes the library of a session that holds objects, as it does when the session ends
- **THEN** the server no longer holds them, before the library is finalized

### Requirement: The server uses kept objects only in the thread that runs the keywords

The server SHALL encode and decode the objects that it keeps, apply releases, and drop them only in the thread in which it runs the keywords, also after a keyword that got them failed, so that objects that work only in the thread that made them can stay on the server.

#### Scenario: A thread-bound object

- **WHEN** a keyword returns an object that fails when it is used or deleted in any thread but the one that made it, the suite passes the remote object to another keyword, the client releases it, and later the connection ends with another such object still held
- **THEN** none of these steps fails
- **AND** the object reports no use and no deletion in another thread

### Requirement: An argument that is a reference reaches the keyword as its object

The server SHALL replace each reference in the arguments of a keyword call with the object that the session keeps for it, before Robot Framework converts the arguments, so that Robot Framework and the library's own converters see the object as for a local library.

#### Scenario: A library with its own converter

- **WHEN** a library has a converter for its argument type `shop.CartRef` that takes a text or a `shop.Cart`, and the client passes a remote object for a `shop.Cart`
- **THEN** the converter gets the original cart, and the keyword gets what the converter returns

### Requirement: An argument that refers to no object of the session is refused

The server SHALL answer a keyword call with the code `-32602`, without running the keyword, when an argument holds a reference that this session does not hold, also one that it has dropped or that another session of the server issued. The message SHALL name the argument and say that the session holds no such object.

#### Scenario: An unknown reference

- **WHEN** a client sends an argument `{"__ref__": "unknown"}`
- **THEN** the response is a JSON-RPC error with the code `-32602` whose message names the argument and says that the session holds no such object
- **AND** the keyword does not run

#### Scenario: A reference from another session

- **WHEN** a client sends a reference that the server issued in another session
- **THEN** the response is a JSON-RPC error with the code `-32602`
- **AND** the keyword does not run

#### Scenario: A reference that was dropped

- **WHEN** a client sends a reference whose object the server dropped after the client released it
- **THEN** the response is a JSON-RPC error with the code `-32602`
- **AND** the keyword does not run

### Requirement: The server answers object requests in the runner thread

The server SHALL answer `robot/get_attribute`, `robot/call_method` and `robot/operation` in the thread in which it runs the keywords, in order with the keyword calls and releases of the session that arrived before them, and SHALL report an exception of the object as the `error` of the result, with its type, message and traceback.

#### Scenario: A thread-bound object

- **WHEN** a client reads an attribute of, calls a method of and iterates an object that fails when it is used in any thread but the one that made it
- **THEN** each request gets its result

#### Scenario: An exception of a method

- **WHEN** a method raises `ValueError: bad item`
- **THEN** the result holds an `error` with the type `ValueError` and the message `bad item`
- **AND** the server keeps serving the session

### Requirement: Object requests reach only public names of objects that the session holds

The server SHALL answer an object request with the code `-32602`, without touching the object, when its reference is not one that the session holds, when `robot/get_attribute` or `robot/call_method` names an attribute that starts with `_`, when `robot/operation` names an operation that the protocol does not list, or when it gives named arguments to another operation than `call`.

#### Scenario: A private name

- **WHEN** a client sends `robot/get_attribute` with the name `__class__`
- **THEN** the response is a JSON-RPC error with the code `-32602` whose message names `__class__`

#### Scenario: A reference that the session does not hold

- **WHEN** a client sends `robot/call_method` with a reference that the session does not hold
- **THEN** the response is a JSON-RPC error with the code `-32602` that says that the session holds no such object

#### Scenario: An operation that the protocol does not list

- **WHEN** a client sends `robot/operation` with the operation `add`
- **THEN** the response is a JSON-RPC error with the code `-32602` whose message names `add`

#### Scenario: Named arguments of another operation than call

- **WHEN** a client sends `robot/operation` with `eq` and named arguments
- **THEN** the response is a JSON-RPC error with the code `-32602`

### Requirement: `--no-object-access` and `ROBOT_JSONRPC_OBJECT_ACCESS` turn object requests off

The server SHALL answer object requests by default. `--no-object-access` SHALL turn them off and `--object-access` on. `ROBOT_JSONRPC_OBJECT_ACCESS` SHALL set the default with the truth values of `ROBOT_JSONRPC_PICKLES`, the command line taking precedence. When turned off, the server SHALL answer each object request with a JSON-RPC error whose message says in words that object access is turned off, names `--no-object-access`, and names the request only in parentheses.

#### Scenario: Turned off on the command line

- **WHEN** the server was started with `--no-object-access`, and a client sends `robot/get_attribute`
- **THEN** the response is a JSON-RPC error with the message `Object access is turned off: the server was started with --no-object-access (robot/get_attribute).`
- **AND** the object is not touched

#### Scenario: Turned off from the environment

- **WHEN** the server is started with `ROBOT_JSONRPC_OBJECT_ACCESS=no` and without the option
- **THEN** it answers each object request with that error

#### Scenario: References stay usable

- **WHEN** the server was started with `--no-object-access`
- **THEN** keywords still return references, and remote objects passed back to keywords still reach them

#### Scenario: A value that is no truth value

- **WHEN** the server is started with `ROBOT_JSONRPC_OBJECT_ACCESS=maybe`
- **THEN** it ends with a usage error that names `ROBOT_JSONRPC_OBJECT_ACCESS` and `maybe`
- **AND** it exits with exit code 2, without a traceback

### Requirement: Each session runs in a process of its own

In `tcp` and `pipe-server` mode, the server SHALL by default run the session of each client connection in a process of its own, with a Robot Framework execution of its own. Sessions SHALL run at the same time and SHALL share no library instance, module state or variable. In `stdio` and `pipe` mode, the server SHALL serve its one session in its own process, as before.

#### Scenario: Two clients at once

- **WHEN** two clients have each imported a library of the server
- **AND** the first client calls a keyword that sleeps for 3 seconds
- **AND** while it sleeps, the second client calls a keyword
- **THEN** the second call returns its result before the first one
- **AND** the first call returns its result

#### Scenario: A GLOBAL library per session

- **WHEN** two sessions one after the other import the same `GLOBAL` library and each calls a keyword that counts the calls of its instance
- **THEN** both calls return 1

#### Scenario: State of a library module

- **WHEN** a keyword of one session sets a variable of its library's module, and a keyword of another session of the same server reads it
- **THEN** the second keyword reads the value that the module starts with

#### Scenario: pipe-server mode

- **WHEN** the server listens with `--pipe-server` and two sessions one after the other import the same `GLOBAL` library and call its counting keyword
- **THEN** both calls return 1

### Requirement: A session process ends with its connection

When the connection of a session that runs in a process of its own ends, that process SHALL finalize the libraries of the session, as the server does for a client that disconnects, and exit. The server SHALL go on accepting clients.

#### Scenario: The client ends its session

- **WHEN** a client ends its session with `robot/shutdown` and `robot/exit`
- **THEN** the session's process exits within 10 seconds
- **AND** a new client can connect and run keywords

#### Scenario: The client disconnects

- **WHEN** a client closes its connection without ending its session
- **THEN** the session's process finalizes the libraries of the session and exits within 10 seconds

### Requirement: The listener of a GLOBAL library of a session is closed with the session

When a session that runs in a process of its own ends, the server SHALL call the `close` method of the listeners of the session's libraries once, also of a `GLOBAL` library.

#### Scenario: A GLOBAL library with a listener

- **WHEN** a client imports a `GLOBAL` library that has a listener with a `close` method, calls a keyword, and ends its session
- **THEN** the listener's `close` method is called once
- **AND** the server keeps running

### Requirement: Session processes end with the server

When the server process ends, also when it is killed without a chance to stop, every session process SHALL end within 10 seconds once no keyword runs in it, so that no session process is left behind.

#### Scenario: The server is killed

- **WHEN** two clients are connected, each with a session in a process of its own, and no keyword runs
- **AND** the server process is killed without a chance to stop
- **THEN** both session processes exit within 10 seconds

### Requirement: `--no-session-processes` and `ROBOT_JSONRPC_SESSION_PROCESSES` run all sessions in one execution

The server SHALL run sessions in processes of their own by default. `--no-session-processes` SHALL run the sessions of all clients in one Robot Framework execution in the server process, and `--session-processes` SHALL turn session processes on. `ROBOT_JSONRPC_SESSION_PROCESSES` SHALL set the default with the truth values of `ROBOT_JSONRPC_PICKLES`; any other value SHALL be a usage error, and an option on the command line SHALL take precedence.

#### Scenario: Turned off with the option

- **WHEN** the server is started with `--no-session-processes`
- **AND** two sessions one after the other import the same `GLOBAL` library and call its counting keyword
- **THEN** the calls return 1 and 2

#### Scenario: Turned off from the environment

- **WHEN** the server is started with `ROBOT_JSONRPC_SESSION_PROCESSES=no` and without a session process option
- **THEN** it runs all sessions in one execution, as with `--no-session-processes`

#### Scenario: The command line takes precedence

- **WHEN** the server is started with `ROBOT_JSONRPC_SESSION_PROCESSES=off` and `--session-processes`
- **THEN** it runs each session in a process of its own

#### Scenario: A value that is no truth value

- **WHEN** the server is started with `ROBOT_JSONRPC_SESSION_PROCESSES=maybe`
- **THEN** it ends with a usage error that names `ROBOT_JSONRPC_SESSION_PROCESSES` and `maybe`
- **AND** it exits with exit code 2, without a traceback

### Requirement: The server states whether its sessions share one execution

In its answer to `initialize`, the server SHALL state `shared_execution` as `true` exactly when it runs the sessions of several clients in one Robot Framework execution, that is in `tcp` and `pipe-server` mode with `--no-session-processes`. Otherwise it SHALL leave `shared_execution` out.

#### Scenario: Sessions in processes of their own

- **WHEN** a client initializes a session with a server in `tcp` mode started without a session process option
- **THEN** the answer carries no `shared_execution`

#### Scenario: One execution for all sessions

- **WHEN** a client initializes a session with a server in `tcp` or `pipe-server` mode started with `--no-session-processes`
- **THEN** the answer carries `shared_execution` as `true`

#### Scenario: A server for one session

- **WHEN** a client initializes a session with a server in `stdio` mode started with `--no-session-processes`
- **THEN** the answer carries no `shared_execution`

### Requirement: The server's variable scopes follow the client's scopes

When it gets `robot/start_scope`, the server SHALL start a Robot Framework variable scope of that kind; `robot/end_scope` SHALL end it, and any scope inside it, innermost first, and empty them, so that variables last as long as the client's scope that they were set in. An end of a scope that the session does not know SHALL change nothing.

#### Scenario: A test variable

- **WHEN** a remote keyword sets a test variable in the client's test `First`, and another remote keyword reads it in the same test and in the next test `Second`
- **THEN** the read in `First` gives the value, and the read in `Second` finds no such variable

#### Scenario: A local variable of a user keyword

- **WHEN** a remote keyword sets a variable with the scope `LOCAL` while the client runs the user keyword `Prepare`, and a remote keyword reads it after `Prepare` has ended, in the same test
- **THEN** the read finds no such variable

#### Scenario: A suite variable

- **WHEN** a remote keyword sets a suite variable in a test of the suite `A`, and a remote keyword reads it in another test of `A` and in a test of its sibling suite `B`, in the same session
- **THEN** the read in `A` gives the value, and the read in `B` finds no such variable

#### Scenario: The names of the test and the suite

- **WHEN** a remote keyword reads `${TEST NAME}` and `${SUITE NAME}` in the client's test `Valid Login` of the suite `Shop`
- **THEN** it gets `Valid Login` and the full name of the suite as Robot Framework gives it

#### Scenario: Objects in an ended scope

- **WHEN** a library keeps an object in a test variable on the server, and the client reports the end of the test
- **THEN** the server no longer holds the object when it answers that report, and it was dropped in the thread that runs the keywords

### Requirement: The listeners of the session's libraries hear the client's scopes

For each `robot/start_scope` and `robot/end_scope`, the server SHALL call the listeners of the libraries that the session imported, as Robot Framework calls them for a local start or end of a suite, test or user keyword, with model objects that carry what the client reported, before it answers the request.

#### Scenario: The end of a failed test

- **WHEN** a library has a listener with `end_test`, and the client reports the end of the test `Valid Login` with the status `FAIL` and the message `boom`
- **THEN** the listener's `end_test` gets a test named `Valid Login` whose result has the status `FAIL` and the message `boom`

#### Scenario: A user keyword

- **WHEN** a library has a listener with `start_user_keyword`, and the client reports the start of the user keyword `Login` with the argument `admin`
- **THEN** the listener gets a keyword named `Login` with the argument `admin`

#### Scenario: Cleaning up before the next test

- **WHEN** a library's listener closes in `end_test` what the test opened, and the next test starts
- **THEN** it has closed it before the first keyword of the next test runs

#### Scenario: Nested suites

- **WHEN** the client reports the starts of the suites `Root` and `Child` and then their ends
- **THEN** a library's listener hears `start_suite` for `Root` before `Child`, and `end_suite` for `Child` before `Root`

#### Scenario: A listener that fails

- **WHEN** a library's listener raises an exception in `end_test`
- **THEN** the server answers the report without an error, and the next report and keyword call work

#### Scenario: A listener of API version 2

- **WHEN** a library has a listener of API version 2 with `end_test`, and the client reports the end of a test with the status `PASS`
- **THEN** the listener's `end_test` gets the name of the test and attributes with the status `PASS`

### Requirement: A failing listener reaches the client as an execution error

The server SHALL send the warnings and errors that Robot Framework logs while the server handles `robot/start_scope` or `robot/end_scope`, such as the failure of a library's listener, to the client that sent the report, with `robot/log`, before it answers the report.

#### Scenario: A listener raises in end_test

- **WHEN** a library's listener raises `RuntimeError("cleanup failed")` in `end_test`, and the client reports the end of a test
- **THEN** the execution errors of the client's run hold an error that names the listener's `end_test` and `cleanup failed`

### Requirement: The server's scopes start and end with the session

Each session SHALL start with no scopes of the client on the server and SHALL end all of them when its connection ends, in the thread that runs the keywords, before the libraries of the session are finalized, so that no variable set by a library outlives its session.

#### Scenario: A global variable and rpc_scope=TEST

- **WHEN** a remote keyword sets a global variable in a test, the client uses `rpc_scope=TEST`, and a remote keyword reads it in the next test
- **THEN** the read finds no such variable

#### Scenario: The connection ends in a test

- **WHEN** the connection of a session ends while the client's test runs, whose library has a listener with `end_test`
- **THEN** the server ends the test's scope, and the listener's `end_test` is called before the library is finalized

### Requirement: The server offers to follow the client's scopes only with an execution per session

The server SHALL state `client_scopes` as `true` in its answer to `initialize` when the session has a Robot Framework execution of its own, as a session process or a server in `stdio` or `pipe` mode does, and SHALL leave it out with `--no-session-processes` in `tcp` and `pipe-server` mode and with `--no-client-scopes`. A server that does not offer it SHALL answer the requests without following them.

#### Scenario: Sessions in processes of their own

- **WHEN** a client initializes a session with a server in `tcp` mode started without options
- **THEN** the answer carries `client_scopes` as `true`

#### Scenario: One execution for all sessions

- **WHEN** a client initializes a session with a server in `tcp` mode started with `--no-session-processes`
- **THEN** the answer carries no `client_scopes`

#### Scenario: A report to a server that does not offer it

- **WHEN** the server runs with `--no-session-processes`, a client reports the start of a test, and a remote keyword then sets a test variable
- **THEN** the report is answered without an error, and the variable lasts until the server stops, as without this change

### Requirement: `--no-client-scopes` and `ROBOT_JSONRPC_CLIENT_SCOPES` turn the offer off

The server SHALL offer to follow the client's scopes by default where it can. `--no-client-scopes` SHALL turn the offer off and `--client-scopes` on. `ROBOT_JSONRPC_CLIENT_SCOPES` SHALL set the default with the truth values of `ROBOT_JSONRPC_PICKLES`; any other value SHALL be a usage error, and an option on the command line SHALL take precedence.

#### Scenario: Turned off with the option

- **WHEN** the server is started with `--no-client-scopes`
- **THEN** its answer to `initialize` carries no `client_scopes`

#### Scenario: Turned off from the environment

- **WHEN** the server is started with `ROBOT_JSONRPC_CLIENT_SCOPES=no` and without a client scopes option
- **THEN** its answer to `initialize` carries no `client_scopes`

#### Scenario: A value that is no truth value

- **WHEN** the server is started with `ROBOT_JSONRPC_CLIENT_SCOPES=maybe`
- **THEN** it ends with a usage error that names `ROBOT_JSONRPC_CLIENT_SCOPES` and `maybe`
- **AND** it exits with exit code 2, without a traceback

### Requirement: Warnings and errors of a library import reach the importing client

While the server imports a library for a client, it SHALL send the warnings and errors that Robot Framework logs, those of the library and those of Robot Framework about the library, to that client with `robot/log` before it answers the import, also when the import fails, and to no other client. It SHALL NOT send the messages of an import below `WARN`.

#### Scenario: A warning in the constructor

- **WHEN** a library logs the warning `no configuration found` in its constructor, and a client imports it
- **THEN** the client gets `robot/log` with the level `WARN` and the message `no configuration found` before the answer to the import

#### Scenario: A warning at the import of the module

- **WHEN** the module of a library logs a warning when Python imports it, and a client imports the library
- **THEN** the client gets the warning before the answer to the import

#### Scenario: A keyword that Robot Framework cannot create

- **WHEN** a library `BrokenKeywordLib` has a keyword that gives a type to an argument that it does not have, and a client imports it
- **THEN** the client gets `robot/log` with the level `ERROR` and a message that starts with `Error in library 'BrokenKeywordLib': Adding keyword`, before the answer to the import

#### Scenario: Messages below WARN

- **WHEN** a client that reported the log level `DEBUG` imports a library that logs an INFO and a DEBUG message in its constructor
- **THEN** the client gets neither of them, nor Robot Framework's own messages about the import, such as `Imported library`

#### Scenario: An import that fails

- **WHEN** the constructor of a library logs a warning and then raises an exception, and a client imports the library
- **THEN** the client gets the warning before the error that answers the import

#### Scenario: Only the importing client

- **WHEN** two clients use a server started with `--no-session-processes`, and one of them imports a library that logs a warning in its constructor
- **THEN** only that client gets the warning

### Requirement: A library import creates no more instances than a local import does

The server SHALL import a library under the token of the session without creating an instance of the library for that token or for a test scope of the import, so that one import creates the instances that an import in the settings of a local suite creates: those with which Robot Framework finds the keywords and the listeners, and the one that the keywords of the session use.

#### Scenario: A library with the scope TEST

- **WHEN** a client imports a library with the scope `TEST` whose constructor counts its calls, and calls a keyword of it twice
- **THEN** the constructor has run twice, and both calls run in the same instance

#### Scenario: A library with the scope SUITE

- **WHEN** a client imports a library with the scope `SUITE` whose constructor counts its calls
- **THEN** the constructor has run twice

#### Scenario: A library with the scope GLOBAL

- **WHEN** a client imports a library with the scope `GLOBAL` whose constructor counts its calls
- **THEN** the constructor has run once

#### Scenario: The listener of a library with the scope TEST

- **WHEN** a client imports a library with the scope `TEST` that has a listener with `end_test` and whose constructor counts its calls, and reports the end of a test
- **THEN** the constructor has run three times, and the listener hears the end of the test

#### Scenario: A GLOBAL library in one execution

- **WHEN** two clients import a library with the scope `GLOBAL` with the same arguments from a server started with `--no-session-processes`
- **THEN** the constructor has run once, and both clients use that instance
