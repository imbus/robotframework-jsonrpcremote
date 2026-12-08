## ADDED Requirements

### Requirement: Requests that run library code carry the client's scope path

`robot/run_keyword`, and the requests that read attributes, call methods or apply operations of remote objects, SHALL have an optional param `scope`: the list of the client's current frames, from the outermost suite to the innermost running user keyword. Each frame SHALL have `kind`, one of `suite`, `test` and `keyword`, and `id`, the id of its result in Robot Framework; a suite or test frame SHALL also have `name`.

#### Scenario: A keyword called from a user keyword of a test

- **WHEN** a client calls a remote keyword from the user keyword `Login`, which the test `Valid Login` of the suite `Shop` calls
- **THEN** the request carries a `scope` with the frames `suite` `s1` named `Shop`, `test` `s1-t1` named `Valid Login`, and `keyword` with the id of the call of `Login`

#### Scenario: A keyword in a suite setup

- **WHEN** a client calls a remote keyword in the suite setup of the suite `Shop`
- **THEN** the request carries a `scope` with the suite frames only

#### Scenario: A request without a path

- **WHEN** a client sends `robot/run_keyword` without `scope`
- **THEN** the request is valid
