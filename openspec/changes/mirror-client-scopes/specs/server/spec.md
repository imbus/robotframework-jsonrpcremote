## ADDED Requirements

### Requirement: The server's variable scopes follow the client's scope path

In a session with a Robot Framework execution of its own, before it runs a request that carries `scope`, the server SHALL end its frames that the path no longer holds, innermost first, and start the frames that are new, with Robot Framework's variable scopes of suites, tests and keywords, so that variables last as long as the client's frame they were set in. A request without `scope` SHALL run in the frames as they are.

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

### Requirement: The server's scopes start and end with the session

Each session with a Robot Framework execution of its own SHALL start with no frames of the client on the server and SHALL end all of its frames when its connection ends, in the thread that runs the keywords, so that no variable set by a library outlives its session.

#### Scenario: A global variable and rpc_scope=TEST

- **WHEN** a remote keyword sets a global variable in a test, the client uses `rpc_scope=TEST`, and a remote keyword reads it in the next test
- **THEN** the read finds no such variable

#### Scenario: Objects in ended scopes

- **WHEN** a library keeps an object in a test variable on the server, and the client's test ends, followed by the next request of the session
- **THEN** the server no longer holds the object, and it was dropped in the thread that runs the keywords

### Requirement: A server with one execution for all sessions ignores the scope path

A server that runs the sessions of several clients in one Robot Framework execution, started with `--no-session-processes`, SHALL ignore `scope` and run every request in the frames as they are. Its variables last as long as before this change: until the server stops.

#### Scenario: A test variable with one execution for all sessions

- **WHEN** the server runs with `--no-session-processes`, a remote keyword sets a test variable in the client's test `First`, and another remote keyword reads it in the next test `Second` of the same session
- **THEN** the read in `Second` gives the value
