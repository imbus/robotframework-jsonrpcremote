# Spec Delta

## ADDED Requirements

### Requirement: A session can import several libraries

A client can send `robot/import_library` more than once in a session. The server SHALL answer each import with a token that is unique in the session, and SHALL run a keyword in the library whose token the request names. Finalizing one library SHALL leave the others of the session usable.

#### Scenario: Two libraries in a session

- **WHEN** a client imports two libraries over one connection and calls a keyword of each with its token
- **THEN** each keyword runs in its library

#### Scenario: One library is finalized

- **WHEN** a client has imported two libraries over one connection and sends `robot/finalize_library` with the token of one
- **THEN** a keyword of the other library runs
