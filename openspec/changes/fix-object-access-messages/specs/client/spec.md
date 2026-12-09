## ADDED Requirements

### Requirement: A refused request about a remote object says what was tried and on which object

When the server answers a request about a remote object with a JSON-RPC error, the client SHALL fail with an error whose message starts with `Cannot`, says in words what was tried, names the remote object by its description, and ends with the message of the server.

#### Scenario: The truth value with object access turned off

- **WHEN** a suite runs `IF    ${el}`, and the server was started with `--no-object-access`
- **THEN** the condition fails with a message that starts with `Cannot get the truth value of UiNode(runtime_id='mock://button/ok'):` and names `--no-object-access`

#### Scenario: A comparison with object access turned off

- **WHEN** a suite runs `Should Be Equal    ${a}    ${b}` with two remote objects for different references, and the server was started with `--no-object-access`
- **THEN** the keyword fails with a message that starts with `Cannot compare` and the description of `${a}`, and names `==`

#### Scenario: An attribute with object access turned off

- **WHEN** a suite uses `${el.name}`, and the server was started with `--no-object-access`
- **THEN** the variable fails to resolve with a message that contains `Cannot read the attribute 'name' of` and the description of the element

#### Scenario: A reference that the session does not hold

- **WHEN** the server answers a method call with the code `-32602` because the session holds no object for the reference
- **THEN** the call fails with a message that starts with `Cannot call the method` and contains the message of the server

### Requirement: The client names the actions on remote objects in words

The words of an action in such a message SHALL be: `read the attribute '<name>' of <object>`, `call the method '<name>' of <object>`, `compare <object> with <operator>` for `==`, `!=`, `<`, `<=`, `>` and `>=`, `get the truth value of <object>`, `get the length of <object>`, `look for an item in <object>`, `get an item of <object>`, `iterate over <object>`, `get the next item of <object>` and `call <object>`, where `<object>` is the description of the remote object.

#### Scenario: An item

- **WHEN** a suite uses `${shelf}[0]`, and the server refuses the request
- **THEN** the message starts with `Cannot get an item of <Shelf with 2 items>:`
