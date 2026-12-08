## ADDED Requirements

### Requirement: The client sends its scope path with each request that runs library code

The client SHALL follow the start and end of suites, tests and user keywords as a listener and send its current path as `scope` with each request that runs library code. The path SHALL hold every suite from the outermost one, also suites that started before the library was imported, the running test if there is one, and every running user keyword, each with the id of its result.

#### Scenario: Nested user keywords

- **WHEN** a test calls the user keyword `Outer`, which calls `Inner`, which calls a remote keyword
- **THEN** the path ends with the frames of `Outer` and `Inner`, in that order

#### Scenario: Calls in a loop

- **WHEN** a user keyword calls a remote keyword in each round of a `FOR` loop
- **THEN** each round's call of the user keyword has a frame with another id

#### Scenario: A library imported in an inner suite

- **WHEN** `JsonRpcRemote` is imported in the suite `Inner`, which lies in the suites `Root` and `Middle`
- **THEN** the path of a remote keyword in a test of `Inner` starts with the frames of `Root`, `Middle` and `Inner`

#### Scenario: No message when a scope ends

- **WHEN** a test ends whose keywords called the remote library
- **THEN** the client sends nothing for it
