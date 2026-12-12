# Spec Delta

## ADDED Requirements

### Requirement: A cancellation from the other side cancels the handler of its request

When the notification `$/cancelRequest` arrives with the `id` of a request whose handler is running, the peer SHALL cancel that handler. If the handler ends because of that cancellation, the peer SHALL answer the request with the code `-32800` (`JsonRpcErrorCode.REQUEST_CANCELLED`) and the message `Request cancelled`. Stopping the peer SHALL NOT be answered that way.

#### Scenario: Running handler is cancelled

- **WHEN** the handler of a request with the `id` `"7"` waits
- **AND** the notification `$/cancelRequest` arrives with the params `{"id": "7"}`
- **THEN** the handler is cancelled
- **AND** the response carries the `id` `"7"`, the code `-32800` and the message `Request cancelled`
- **AND** the next request on the same connection gets its response

#### Scenario: Integer id

- **WHEN** the handler of a request with the `id` `7` waits
- **AND** the notification `$/cancelRequest` arrives with the params `{"id": 7}`
- **THEN** the response carries the `id` `7` and the code `-32800`

#### Scenario: Peer is stopped while a handler runs

- **WHEN** the handler of a request waits
- **AND** the peer is stopped
- **THEN** the peer sends no response with the code `-32800`

### Requirement: A handler that catches the cancellation answers as it chooses

A handler SHALL be able to catch the cancellation of its request and still answer. The peer SHALL send the result that it returns or the error that it raises, as for a handler that was not cancelled.

#### Scenario: Handler returns a result after the cancellation

- **WHEN** the handler of a request catches the cancellation that `$/cancelRequest` causes and returns `5`
- **THEN** the response carries the result `5`

#### Scenario: Handler raises an error of its choice after the cancellation

- **WHEN** the handler of a request catches the cancellation and raises a `JsonRpcResponseError` with the code `-32001`
- **THEN** the response carries the code `-32001`

### Requirement: A cancellation of a request whose handler does not run is ignored

The peer SHALL ignore a `$/cancelRequest` whose `id` belongs to no request with a running handler: a request that has been answered or that never arrived. It SHALL send nothing for it and report no problem.

#### Scenario: Request has been answered

- **WHEN** a request has been answered
- **AND** the notification `$/cancelRequest` arrives with its `id`
- **THEN** the peer sends nothing
- **AND** the peer reports no problem

#### Scenario: Unknown id

- **WHEN** the notification `$/cancelRequest` arrives with an `id` that no request had
- **THEN** the peer sends nothing
- **AND** the peer reports no problem
- **AND** the next request on the same connection gets its response

### Requirement: A cancellation ends only its own request

A cancellation SHALL end only the handler of the request that it names. Other requests SHALL get their responses as if no cancellation had come, also when they arrived in the same batch.

#### Scenario: Two requests run

- **WHEN** the handlers of the requests `"1"` and `"2"` wait
- **AND** the notification `$/cancelRequest` arrives for `"1"`
- **THEN** the response to `"1"` carries the code `-32800`
- **AND** the handler of `"2"` goes on and its response carries its result

#### Scenario: Request in a batch

- **WHEN** a batch holds the requests `"1"` and `"2"`
- **AND** the notification `$/cancelRequest` arrives for `"1"` while its handler waits
- **THEN** the answer to the batch holds a response to `"1"` with the code `-32800` and a response to `"2"` with its result

### Requirement: The peer handles `$/cancelRequest` itself

The peer SHALL handle `$/cancelRequest` without an application handler. Registering a handler for it SHALL fail with `JsonRpcMethodAlreadyRegisteredError`. If its params hold no `id` that is a string or an integer, the peer SHALL report the problem and send nothing, as for other notifications whose params cannot be converted.

#### Scenario: Application registers a handler for the method

- **WHEN** an application registers a notification handler for `$/cancelRequest`
- **THEN** registering fails with `JsonRpcMethodAlreadyRegisteredError`

#### Scenario: Params without a usable id

- **WHEN** the notification `$/cancelRequest` arrives with the params `{}` or `{"id": {"a": 1}}`
- **THEN** the peer sends nothing
- **AND** the peer reports a problem that names `$/cancelRequest`

### Requirement: A request whose caller stops waiting is cancelled on the other side

When the task that waits for a request is cancelled before the response arrives, the peer SHALL send `$/cancelRequest` with the `id` of the request, and the caller SHALL get the `CancelledError`. The peer SHALL send nothing if the response has arrived or the connection is closed. A response that arrives later SHALL be ignored.

#### Scenario: Caller is cancelled

- **WHEN** a request with the `id` `"1"` waits for its response
- **AND** the task that waits for it is cancelled
- **THEN** the peer sends the notification `$/cancelRequest` with the params `{"id": "1"}`
- **AND** the caller gets the `CancelledError`

#### Scenario: Response arrives after the cancellation

- **WHEN** the caller of a request has been cancelled
- **AND** the response to the request arrives later
- **THEN** the peer sends nothing more
- **AND** the peer reports no problem

#### Scenario: Response has arrived when the caller is cancelled

- **WHEN** the response to a request has arrived
- **AND** the task that waits for it is cancelled before it has taken the result
- **THEN** the peer sends no `$/cancelRequest`

#### Scenario: Connection is closed

- **WHEN** the connection of the peer is closed
- **AND** a task that waits for a request is cancelled
- **THEN** the peer sends nothing
- **AND** the caller gets only the `CancelledError`

#### Scenario: Two peers of this package

- **WHEN** a peer of this package calls a method of another one with `asyncio.wait_for` and a time that the handler exceeds
- **THEN** the caller gets `TimeoutError` after that time
- **AND** the handler on the other side is cancelled and answers with the code `-32800`
- **AND** neither peer reports a problem

### Requirement: `cancel_requests_of` cancels requests on the other side without ending the wait

`JsonRpcPeer.cancel_requests_of(task)` SHALL send `$/cancelRequest` for each request that `task` waits for. The task SHALL go on waiting and get the response, whatever the other side answers. A request that the task sends afterwards SHALL NOT be sent: it SHALL fail with a `JsonRpcResponseError` with the code `-32800`.

#### Scenario: Other side answers with a result

- **WHEN** a task waits for a request with the `id` `"1"`
- **AND** `cancel_requests_of` is called with that task
- **THEN** the peer sends the notification `$/cancelRequest` with the params `{"id": "1"}`
- **AND** the task is not cancelled
- **AND** when the response arrives with the result `5`, the request gives `5`

#### Scenario: Other side answers that it cancelled the request

- **WHEN** `cancel_requests_of` has been called with a task that waits for a request
- **AND** the response arrives with the code `-32800`
- **THEN** the request fails with a `JsonRpcResponseError` with the code `-32800`

#### Scenario: Task has not sent its request yet

- **WHEN** `cancel_requests_of` is called with a task that has not sent its request yet
- **AND** the task then sends the request
- **THEN** the peer sends neither the request nor a `$/cancelRequest`
- **AND** the request fails with a `JsonRpcResponseError` with the code `-32800`

#### Scenario: Task waits for no request

- **WHEN** `cancel_requests_of` is called with a task that has got the responses to all of its requests
- **THEN** the peer sends nothing

## MODIFIED Requirements

### Requirement: A request timeout ends a request that waits too long

When the peer has a request timeout configured, it SHALL fail a request that gets no response in time with `TimeoutError`, and it SHALL send `$/cancelRequest` with the `id` of the request. The connection SHALL stay usable, and a response that arrives later SHALL be ignored.

#### Scenario: No response in time

- **WHEN** the peer has a request timeout configured
- **AND** no response to a request arrives within that time
- **THEN** the request fails with `TimeoutError`
- **AND** the peer sends the notification `$/cancelRequest` with the `id` of the request
- **AND** the next request on the same connection gets its response

#### Scenario: Response arrives after the timeout

- **WHEN** a request has failed with `TimeoutError`
- **AND** its response arrives later
- **THEN** the peer sends nothing
- **AND** the peer reports no problem
