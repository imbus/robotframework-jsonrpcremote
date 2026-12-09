## MODIFIED Requirements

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
