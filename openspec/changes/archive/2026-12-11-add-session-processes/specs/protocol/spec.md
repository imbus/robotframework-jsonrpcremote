## ADDED Requirements

### Requirement: The capabilities state whether a server's sessions share one execution

`ServerCapabilities` SHALL have an optional boolean field `shared_execution`. A server states it as `true` when it runs the sessions of several clients in one Robot Framework execution, so that the instance of a `GLOBAL` library and the state of a library module outlive a session. A server without it, or with `false`, SHALL count as running each session apart.

#### Scenario: A server that shares one execution

- **WHEN** a server answers `initialize` with `shared_execution` as `true`
- **THEN** the result reads with `shared_execution` as `True`

#### Scenario: A server without the field

- **WHEN** a server answers `initialize` with capabilities that have no `shared_execution`
- **THEN** the result reads with `shared_execution` as `None`, which counts as running each session apart
