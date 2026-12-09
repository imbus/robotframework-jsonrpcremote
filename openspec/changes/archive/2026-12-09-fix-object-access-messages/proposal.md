# Proposal

## Why

The PlatynUI session checked BareMetal behind a server started with `--no-object-access`. `IF ${el}` and `Should Be Equal    ${a}    ${b}` failed with no more than "This server does not answer `robot/operation`: it was started with --no-object-access.", which says neither what the suite tried nor with which object. The names of the protocol's requests, such as `robot/get_attribute`, mean little to a test author.

## What Changes

- **Client:** when the server refuses a request about a remote object with a JSON-RPC error, the error that the suite gets starts with what the suite tried, in words, and the description of the object, such as "Cannot get the truth value of UiNode(runtime_id='mock://button/ok'): …", followed by the message of the server. That holds for every refusal: object access turned off, a server that offers no object access, and a reference that the session does not hold.
- **Server:** with `--no-object-access`, its message says in words that object access is turned off and why, and names the request only in parentheses, such as "Object access is turned off: the server was started with --no-object-access (robot/operation)."
- **Protocol package:** the default answer of `ServerEndpoint` to the three requests says in words that the server offers no object access, with the request in parentheses.
- **Docs:** the library and server pages show the new message.
- **Tests:** unit tests of the message for each kind of request and each operation, on the client and on the server; the Robot test of `--no-object-access` with `IF` and `Should Be Equal`.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `client`: a refused request about a remote object says what was tried and on which object.
- `server`: the message of `--no-object-access` says in words that object access is turned off, and names the request only in parentheses.

## Impact

- **Code:** `src/JsonRpcRemote/__init__.py` (the requests of `_RemoteObjects`), `packages/server/src/robot_jsonrpcremote_server/_endpoint.py` (the refusal of `--no-object-access`) and `packages/protocol/src/robot_jsonrpcremote_protocol/__init__.py` (the default answer of `ServerEndpoint`).
- **Wire format:** unchanged; only the texts of error messages change.
- **Docs:** `docs/src/content/docs/reference/library.mdx` and `docs/src/content/docs/reference/server.mdx`.
- **Users:** a suite that fails because the server offers no object access says which expression did what with which object.
