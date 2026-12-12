## ADDED Requirements

### Requirement: The client reports the start and end of its scopes to a server that offers it

When the server states `client_scopes` as `true` and the import argument `rpc_client_scopes` is on, the client SHALL report the start and the end of every suite, test and user keyword of the run to the session with `robot/start_scope` and `robot/end_scope`, and SHALL wait for each answer before the run goes on. Otherwise it SHALL report nothing.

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

### Requirement: A new session learns the scopes that run already

Before its first report or request to a session that started after the run did, after the library import or a reconnect, the client SHALL report the starts of every suite and test that runs, outermost first, also those that started before `JsonRpcRemote` was imported, and of every user keyword that runs and started after the import.

#### Scenario: A library imported in an inner suite

- **WHEN** `JsonRpcRemote` is imported in the suite `Inner`, which lies in the suites `Root` and `Middle`, and a test of `Inner` starts
- **THEN** the session first gets the starts of `Root`, `Middle` and `Inner`, and then the start of the test

#### Scenario: A reconnect in a user keyword

- **WHEN** the connection is lost and a new session starts while the test `First` runs the user keyword `Prepare`
- **THEN** the new session gets the starts of the suites, of `First` and of `Prepare` before the next request
