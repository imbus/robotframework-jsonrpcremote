## ADDED Requirements

### Requirement: The client reports a scope's start with `robot/start_scope`

The protocol SHALL define the request `robot/start_scope` from the client to the server, for the start of a suite, test or user keyword of the client's run. Its params SHALL have `kind`, one of `suite`, `test` and `keyword`, `id`, the id of its result in Robot Framework, and `name`, and optionally `full_name`, `doc`, `tags`, `source` and `lineno`; a keyword SHALL also have `args` and `assign`, as written, `owner`, and `type`, one of `KEYWORD`, `SETUP` and `TEARDOWN`. The result SHALL be empty.

#### Scenario: A test starts

- **WHEN** the client reports the start of the test `Valid Login` of the suite `Shop`, with the tag `smoke`
- **THEN** the request is `robot/start_scope` with `kind` `test`, `id` `s1-t1`, `name` `Valid Login`, `full_name` `Shop.Valid Login` and `tags` `["smoke"]`

#### Scenario: A user keyword starts

- **WHEN** the client reports the start of the user keyword `Login` of the resource file `common`, called as `${ok}=    Login    ${user}` in a test setup
- **THEN** the params have `kind` `keyword`, `name` `Login`, `owner` `common`, `args` `["${user}"]`, `assign` `["${ok}="]` and `type` `SETUP`

### Requirement: The client reports a scope's end with `robot/end_scope`

The protocol SHALL define the request `robot/end_scope` from the client to the server, for the end of a scope that it reported. Its params SHALL have `kind`, `id`, `status`, one of `PASS`, `FAIL`, `SKIP` and `NOT RUN`, and optionally `message`, `start_time` and `end_time` in ISO 8601. The result SHALL be empty.

#### Scenario: A test fails

- **WHEN** the client reports the end of the test `s1-t1`, which failed with the message `Login failed`
- **THEN** the request is `robot/end_scope` with `kind` `test`, `id` `s1-t1`, `status` `FAIL` and `message` `Login failed`

### Requirement: The capabilities state whether the server follows the client's scopes

`ServerCapabilities` SHALL have an optional boolean field `client_scopes`. A server states it as `true` when it handles `robot/start_scope` and `robot/end_scope`. A server without it, or with `false`, SHALL count as not wanting them.

#### Scenario: A server that follows the client's scopes

- **WHEN** a server answers `initialize` with `client_scopes` as `true`
- **THEN** the result reads with `client_scopes` as `True`

#### Scenario: A server without the field

- **WHEN** a server answers `initialize` with capabilities that have no `client_scopes`
- **THEN** the result reads with `client_scopes` as `None`, which counts as not wanting the reports
