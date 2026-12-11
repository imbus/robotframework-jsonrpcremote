## ADDED Requirements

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

## MODIFIED Requirements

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

## RENAMED Requirements

- FROM: `### Requirement: A GLOBAL library is shared by all clients of a server`
- TO: `### Requirement: In one shared execution a GLOBAL library is shared by all clients`
- FROM: `### Requirement: Finalizing a GLOBAL library for one client leaves it to the others`
- TO: `### Requirement: In one shared execution finalizing a GLOBAL library for one client leaves it to the others`
