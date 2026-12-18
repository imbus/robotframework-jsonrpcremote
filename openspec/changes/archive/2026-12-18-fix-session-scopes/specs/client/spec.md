# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
