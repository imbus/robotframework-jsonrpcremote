## ADDED Requirements

### Requirement: The server answers object requests in the runner thread

The server SHALL answer `robot/get_attribute`, `robot/call_method` and `robot/operation` in the thread in which it runs the keywords, in order with the keyword calls and releases of the session that arrived before them, and SHALL report an exception of the object as the `error` of the result, with its type, message and traceback.

#### Scenario: A thread-bound object

- **WHEN** a client reads an attribute of, calls a method of and iterates an object that fails when it is used in any thread but the one that made it
- **THEN** each request gets its result

#### Scenario: An exception of a method

- **WHEN** a method raises `ValueError: bad item`
- **THEN** the result holds an `error` with the type `ValueError` and the message `bad item`
- **AND** the server keeps serving the session

### Requirement: Object requests reach only public names of objects that the session holds

The server SHALL answer an object request with the code `-32602`, without touching the object, when its reference is not one that the session holds, when `robot/get_attribute` or `robot/call_method` names an attribute that starts with `_`, when `robot/operation` names an operation that the protocol does not list, or when it gives named arguments to another operation than `call`.

#### Scenario: A private name

- **WHEN** a client sends `robot/get_attribute` with the name `__class__`
- **THEN** the response is a JSON-RPC error with the code `-32602` whose message names `__class__`

#### Scenario: A reference that the session does not hold

- **WHEN** a client sends `robot/call_method` with a reference that the session does not hold
- **THEN** the response is a JSON-RPC error with the code `-32602` that says that the session holds no such object

#### Scenario: An operation that the protocol does not list

- **WHEN** a client sends `robot/operation` with the operation `add`
- **THEN** the response is a JSON-RPC error with the code `-32602` whose message names `add`

#### Scenario: Named arguments of another operation than call

- **WHEN** a client sends `robot/operation` with `eq` and named arguments
- **THEN** the response is a JSON-RPC error with the code `-32602`

### Requirement: `--no-object-access` and `ROBOT_JSONRPC_OBJECT_ACCESS` turn object requests off

The server SHALL answer object requests by default. `--no-object-access` SHALL turn them off and `--object-access` on. `ROBOT_JSONRPC_OBJECT_ACCESS` SHALL set the default with the truth values of `ROBOT_JSONRPC_PICKLES`, the command line taking precedence. When turned off, the server SHALL answer each object request with a JSON-RPC error whose message names `--no-object-access`.

#### Scenario: Turned off on the command line

- **WHEN** the server was started with `--no-object-access`, and a client sends `robot/get_attribute`
- **THEN** the response is a JSON-RPC error whose message names `--no-object-access`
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
