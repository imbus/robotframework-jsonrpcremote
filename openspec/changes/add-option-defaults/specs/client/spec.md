# Spec Delta

## ADDED Requirements

### Requirement: The environment sets the defaults of the client options

An option that an import does not give SHALL take the value of its environment variable, if that is set, instead of the built-in default. The variable of an option SHALL be its name in upper case with `ROBOT_JSONRPC_` in place of `rpc_`, for `rpc_timeout`, `rpc_scope`, `rpc_connect_retry_timeout`, `rpc_connect_retry_interval`, `rpc_pickles` and `rpc_client_scopes`. Its text SHALL be read as the same text in an import, except that `none` SHALL turn a truth value off, as on the server.

#### Scenario: Connect retry for all imports

- **WHEN** `ROBOT_JSONRPC_CONNECT_RETRY_TIMEOUT` is `1 minute` and `ROBOT_JSONRPC_CONNECT_RETRY_INTERVAL` is `2`, and a suite imports the library without options
- **THEN** the client waits up to 60 seconds for a connection and tries every 2 seconds

#### Scenario: The scope for all imports

- **WHEN** `ROBOT_JSONRPC_SCOPE` is `test`, and a suite imports the library without `rpc_scope`
- **THEN** its session belongs to the test, as with `rpc_scope=TEST`

#### Scenario: A truth value

- **WHEN** `ROBOT_JSONRPC_PICKLES` is `no`, `off`, `false`, `0`, `none` or empty, in any case, and a suite imports the library without `rpc_pickles`
- **THEN** the client reads and sends no pickles
- **AND** with `true`, `yes`, `on` or `1`, it does

#### Scenario: Nothing is set

- **WHEN** none of the environment variables is set, and a suite imports the library without options
- **THEN** the built-in defaults apply

### Requirement: An option in the import takes precedence over the environment

A value that an import gives for an option SHALL apply to that import whatever the environment variable of the option holds, also when that is invalid. `None` in an import, also from the text `none`, SHALL count as not given.

#### Scenario: One import differs

- **WHEN** `ROBOT_JSONRPC_SCOPE` is `TEST`, and a suite imports the library once without `rpc_scope` and once with `rpc_scope=SUITE`
- **THEN** the first import has a session for each test, and the second one for the suite

#### Scenario: None in the import

- **WHEN** `ROBOT_JSONRPC_PICKLES` is `no`, and a suite imports the library with `rpc_pickles=none`
- **THEN** the client reads and sends no pickles

#### Scenario: A number in the import

- **WHEN** a suite imports the library with `rpc_pickles=${0}`
- **THEN** the client reads and sends no pickles
- **AND** with `rpc_pickles=${1}`, it does

#### Scenario: The environment is invalid

- **WHEN** `ROBOT_JSONRPC_TIMEOUT` is `soon`, and a suite imports the library with `rpc_timeout=5`
- **THEN** the import succeeds with a timeout of 5 seconds

### Requirement: An invalid option in the environment fails the import

When the environment variable of an option that the import does not give holds a value that the option does not take, the import SHALL fail before the client connects, with an error that names the environment variable and the value.

#### Scenario: A time that is no time

- **WHEN** `ROBOT_JSONRPC_TIMEOUT` is `soon`, and a suite imports the library without `rpc_timeout`
- **THEN** the import fails with an error that names `ROBOT_JSONRPC_TIMEOUT` and `soon`

#### Scenario: A scope that does not exist

- **WHEN** `ROBOT_JSONRPC_SCOPE` is `weekly`, and a suite imports the library without `rpc_scope`
- **THEN** the import fails with an error that names `ROBOT_JSONRPC_SCOPE` and lists `GLOBAL`, `SUITE` and `TEST`

#### Scenario: A text that is no truth value

- **WHEN** `ROBOT_JSONRPC_CLIENT_SCOPES` is `maybe`, and a suite imports the library without `rpc_client_scopes`
- **THEN** the import fails with an error that names `ROBOT_JSONRPC_CLIENT_SCOPES` and `maybe`
