# Spec Delta

## ADDED Requirements

### Requirement: A cancelled keyword call or object request that has not started does not run

When `$/cancelRequest` arrives for a `robot/run_keyword`, `robot/get_attribute`, `robot/call_method` or `robot/operation` that still waits for the thread that runs the keywords, the server SHALL NOT run it. It SHALL answer the request with the code `-32800` and the message `Request cancelled`.

#### Scenario: Keyword call waits behind a keyword of the same session

- **WHEN** a client sends `robot/run_keyword` for a keyword that blocks, and then `robot/run_keyword` for a keyword `Count Call`
- **AND** it sends `$/cancelRequest` for the call of `Count Call` while the first keyword runs
- **THEN** the call of `Count Call` is answered with the code `-32800` and the message `Request cancelled`
- **AND** `Count Call` does not run, also not after the first keyword has ended
- **AND** the first keyword's result is delivered

#### Scenario: Keyword call waits behind a keyword of another client in one shared execution

- **WHEN** the server runs all sessions in one execution, and a keyword of one client runs
- **AND** another client sends `robot/run_keyword` and then `$/cancelRequest` for it
- **THEN** that call is answered with the code `-32800`
- **AND** its keyword does not run

#### Scenario: Object request waits

- **WHEN** a client sends `robot/call_method` for a method of an object that the session holds while a keyword of the session runs
- **AND** it sends `$/cancelRequest` for the object request before the keyword has ended
- **THEN** the object request is answered with the code `-32800`
- **AND** the method is not called

### Requirement: A cancelled keyword call or object request that runs already delivers its result

When `$/cancelRequest` arrives for a keyword call or an object request that is running, the server SHALL let it run to its end, as Robot Framework does with a local keyword. It SHALL answer the request with its result, as if no cancellation had come.

#### Scenario: Running keyword is cancelled

- **WHEN** a keyword that returns `done` after a short wait runs
- **AND** the client sends `$/cancelRequest` for its call
- **THEN** the call is answered with a `RunKeywordResult` with the result `done`

#### Scenario: Running keyword fails after the cancellation

- **WHEN** a keyword that fails after a short wait runs
- **AND** the client sends `$/cancelRequest` for its call
- **THEN** the call is answered with a `RunKeywordResult` with the keyword's error

#### Scenario: Result holds a reference

- **WHEN** a running keyword that returns an object that travels as a reference is cancelled
- **THEN** the answer holds the reference
- **AND** the server keeps the object until the client releases it

### Requirement: A cancellation does not affect requests that change the state of a session

The server SHALL answer `robot/initialize`, `robot/import_library`, `robot/start_scope`, `robot/end_scope`, `robot/finalize_library` and `robot/shutdown` as if no cancellation had come, whether `$/cancelRequest` arrives while they wait or while they run.

#### Scenario: Library import is cancelled while it runs

- **WHEN** a client sends `robot/import_library` for a library whose import takes a while
- **AND** it sends `$/cancelRequest` for the import while the import runs
- **THEN** the import is answered with a token and the library definition
- **AND** a keyword call with that token runs the keyword
- **AND** the library is finalized when the connection ends

#### Scenario: Report of a scope is cancelled while it waits

- **WHEN** the server follows the client's scopes, and a keyword of the session runs
- **AND** the client sends `robot/start_scope` for a test and then `$/cancelRequest` for it
- **THEN** the report is answered with a `StartScopeResult`
- **AND** the listener of the session's library hears the start of the test once the keyword has ended

#### Scenario: Finalizing a library is cancelled while it waits

- **WHEN** a client sends `robot/finalize_library` while a keyword of the session runs
- **AND** it sends `$/cancelRequest` for it
- **THEN** the request is answered with a `FinalizeLibraryResult`
- **AND** the library is finalized once the keyword has ended

### Requirement: A cancelled command does not end the runner

The thread that runs the keywords SHALL skip a command that was cancelled while it waited, and SHALL go on running the commands that follow. A cancellation SHALL NOT make the server answer later requests with `server is shutting down`.

#### Scenario: Call after a skipped call

- **WHEN** a keyword call that waited has been cancelled and skipped
- **AND** the same client then calls a keyword
- **THEN** the keyword runs and the call is answered with its result

#### Scenario: Another client in one shared execution

- **WHEN** the server runs all sessions in one execution, and a keyword call of one client has been cancelled and skipped
- **AND** another client then calls a keyword
- **THEN** the keyword runs and the call is answered with its result
