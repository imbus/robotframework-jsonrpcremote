# Proposal

## Why

Each import of `JsonRpcRemote` opens a connection of its own, although the protocol gives every imported library a token and the server can hold several in one session. Two libraries of the same server therefore run in two processes there, unlike two local libraries: a remote object of one cannot go to a keyword of the other, they do not see each other's Robot Framework variables, and each import starts another process, which took about 120 ms and 40 MiB in a probe on Linux, where importing a further library in an open session took about 1 ms, its module already loaded.

## What Changes

- **Imports share a session:** imports of a run whose `uri` and `rpc_` options are all equal share the session of the suite, the test or the run to which it belongs by `rpc_scope`. The values count, wherever they come from: the import, the environment (`add-option-defaults`) or the built-in default.
- **`rpc_session=<name>`**, a new option, separates imports that would share a session otherwise, and joins those that give the same name. It does not reach the remote library.
- **The libraries of a session work together,** as local ones do: a remote object goes to the keywords of all of them, and they see the same variables and modules on the server.
- **Scopes are reported once** for all libraries of a session.
- **What goes wrong:** a refused or slow import fails only itself. A lost connection concerns every library of the session; with connect retry, the client connects once, and each library is imported again at its next call, with a warning of its own.
- **Protocol:** it states that a client can import several libraries in a session. The servers of this repository already work so.
- **Tests:** unit tests of the client against the fake server, one over the protocol against the server, and Robot tests of two libraries in one session.
- **Docs:** the guides Several libraries on one server, Sessions and rpc_scope, Lost connections, Transports, and Values and types, the references JsonRpcRemote arguments and Protocol, the roadmap, and a new runnable example.

**BREAKING** for suites that rely on two imports of one server being apart: they give one of them an `rpc_session`.

Out of scope: finding another remote library of the session with `BuiltIn.get_library_instance()`, which would need the names of the client's imports on the server; the progress messages that the roadmap names in the same bullet.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `client`: adds which imports share a session, the option `rpc_session`, how libraries of a session work together, and what a refused import and a lost connection mean for them. Modifies a changed library definition after a reconnect, the remote object of another session, and two libraries on one pipe server.
- `protocol`: adds that a session can import several libraries.

## Impact

- **Code:** `src/JsonRpcRemote/__init__.py`: `_Session` holds several libraries, and what `JsonRpcRemote` holds about its sessions moves into a class that imports share.
- **Server and wire format:** none. A server in another language that keeps only one library per connection needs `rpc_session` in the imports.
- **Users:** a library that crashes the server process ends the session for the others, too. A `pipe:` or `stdio:` command starts one server for all imports that share it, so the command must serve all their libraries.
- **Order:** after `add-option-defaults`, so that options for all imports need not be repeated in each import to share a session. `add-request-cancellation` changes `_Session`, too, in other places.
