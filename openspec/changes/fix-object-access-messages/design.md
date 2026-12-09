# Design

## Context

See proposal.md for the motivation and the specs for the requirements.

Since `add-remote-object-access`, the client sends `robot/get_attribute`, `robot/call_method` and `robot/operation` from `_RemoteObjects.get_attribute`, `call_method`, `operation` and `compare`, which all go through `_RemoteObjects._send`. A JSON-RPC error there becomes `_response_failure(error)`, a `RemoteError` with the message of the server alone. The server refuses with `-32601` and "This server does not answer `<request>`: it was started with --no-object-access." when object access is off, and with `-32602` for an unknown reference; `ServerEndpoint` answers "This server does not answer `<request>`." by default.

## Goals / Non-Goals

**Goals:**

- A refused request about a remote object says what the suite tried and with which object.
- The messages read in words; the names of the requests stay for those who read the protocol.

**Non-Goals:**

- Changing which requests are refused, the codes, or the types of the exceptions of the object (`AttributeError`, `IndexError` and the others of `OBJECT_ERRORS`).
- Messages of a lost or ended session, which already say what happened.

## Decisions

### 1. The client says what was tried

Only the client knows which operation of Python the suite used, `bool()` for `IF    ${el}` or `==` for `Should Be Equal`, and it has the description of the object from the reference. So each request of `_RemoteObjects` hands `_send` the words of its action, such as `get the truth value of UiNode(runtime_id='mock://button/ok')`, and `_send` fails a JSON-RPC error with `Cannot <action>: <message of the server>`. The words of the actions are those of the client spec; the description is the `repr` that came with the reference.

Alternative: the server builds the whole message. It knows the request and the object, but not which expression of the suite led to it, and a server in another language would have to word it the same way. Rejected.

### 2. A refusal stays a `RemoteError`

A refused attribute read says nothing about whether the object has the attribute, so it does not become an `AttributeError`: `hasattr()` fails with the refusal instead of answering false, and a refused `bool()` fails `IF` instead of taking a branch. It is a `RemoteError`, as the refusal of a keyword call is.

### 3. The server words its refusal, with the request in parentheses

With `--no-object-access`, the server answers `Object access is turned off: the server was started with --no-object-access (<request>).`; `ServerEndpoint` answers `This server offers no object access (<request>).` by default. A client of another kind, or a log of the server, still sees which request it was.

## Risks / Trade-offs

- [A long description of an object makes a long message] → The server sends the whole message, and Robot Framework cuts what the report shows, as for any failure.
- [The description is the one that came with the reference, not the current state of the object] → It names the object; for its state, the suite reads its attributes.
