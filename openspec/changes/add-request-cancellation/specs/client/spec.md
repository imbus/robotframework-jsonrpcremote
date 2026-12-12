# Spec Delta

## ADDED Requirements

### Requirement: The client asks the server to cancel a call that it gives up

When the client stops waiting for the answer to `robot/run_keyword` or to an object request, it SHALL send `$/cancelRequest` with the `id` of that request. This happens when Robot Framework cancels a remote keyword, or interrupts a request about a remote object, for example with a timeout. The call SHALL end as it does today, and the client SHALL report nothing about the answer that follows.

#### Scenario: Remote keyword is cancelled

- **WHEN** a remote keyword waits for the answer to its `robot/run_keyword`
- **AND** the keyword is cancelled
- **THEN** the server receives `$/cancelRequest` with the `id` of that `robot/run_keyword`
- **AND** the keyword ends with the cancellation

#### Scenario: Request about a remote object is interrupted

- **WHEN** a timeout of Robot Framework interrupts a method call of a remote object while the client waits for the answer
- **THEN** the server receives `$/cancelRequest` with the `id` of that `robot/call_method`

#### Scenario: Server answers that it cancelled the call

- **WHEN** the client has given up a call
- **AND** the server answers it with the code `-32800`
- **THEN** the client logs nothing about it and fails no other call

#### Scenario: Server answers with a result after all

- **WHEN** the client has given up a call
- **AND** the server answers it with a result that holds a reference
- **THEN** the client releases the reference once

### Requirement: Giving up a keyword call does not cut the reports of the client's scopes

When a keyword call is given up while the reports of the client's scopes that go ahead of it wait for their answers, the client SHALL still send every one of these reports. It SHALL NOT send the `robot/run_keyword` of that call.

#### Scenario: Keyword is cancelled while a report waits

- **WHEN** the server follows the client's scopes, and a keyword call has to report the start of a suite and of a test first
- **AND** the keyword is cancelled while the server has not yet answered the report of the suite
- **THEN** the server receives the reports of the suite and of the test
- **AND** the server receives no `robot/run_keyword` for that call
- **AND** the next keyword call reports no scope that the server has already received
