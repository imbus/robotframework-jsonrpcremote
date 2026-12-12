# Spec Delta

## ADDED Requirements

### Requirement: A request is cancelled with `$/cancelRequest` from the base protocol of LSP

The protocol SHALL use the notification `$/cancelRequest` of the base protocol of LSP, whose params hold the `id` of the request to cancel. A cancelled request SHALL still be answered: with the code `-32800` if its work was not done, and otherwise with its result or error. A server MAY ignore the notification, and SHALL then answer the request as usual.

#### Scenario: Client cancels a keyword call

- **WHEN** the client gives up the `robot/run_keyword` with the `id` `"12"`
- **THEN** it sends `{"jsonrpc": "2.0", "method": "$/cancelRequest", "params": {"id": "12"}}`

#### Scenario: Keyword did not run

- **WHEN** a server cancels a keyword call before its keyword has run
- **THEN** it answers the request with an error with the code `-32800`

#### Scenario: Server in another language ignores the notification

- **WHEN** a server that does not handle `$/cancelRequest` receives it for a keyword call
- **THEN** it answers the keyword call with its result
- **AND** the client handles that answer as for any call that it has given up
