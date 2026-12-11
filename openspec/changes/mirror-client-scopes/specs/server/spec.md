## ADDED Requirements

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
