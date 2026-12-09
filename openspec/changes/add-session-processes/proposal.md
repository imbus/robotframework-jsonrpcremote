# Proposal

## Why

The server runs the sessions of all its clients in one Robot Framework execution, and Robot Framework runs one keyword at a time. Clients therefore wait for each other: while one keyword waits for an application, the keywords of every other client wait too, and the processes of pabot that share a server run one after another. The sessions also share everything that lives in that execution: a `GLOBAL` library is one instance for all clients and outlives every session, a module's state is shared, and a keyword that never returns blocks every client until the server is killed.

The change `mirror-client-scopes` depends on this change: one Robot Framework context cannot follow the scope paths of two clients at once. The roadmap lists "A Robot Framework process per session" as planned.

## What Changes

- **A process per session:** in `tcp` and `pipe-server` mode, the server runs each client connection in a process of its own, with a Robot Framework execution of its own. Sessions run at the same time and see nothing of each other: libraries, their instances, module state and variables. The modes `stdio` and `pipe` already serve one session per process and stay as they are.
- **The main process relays:** it accepts the connections as today, starts a session process for each, and copies the bytes between the client and the session process over a local pipe. How the client connected does not matter to the session process, which serves its client as the server in `pipe` mode does. Protocol messages are unchanged.
- **`GLOBAL` libraries belong to their session** by default: each session gets its own instance, and the listener of such a library gets `close` when the session ends. **BREAKING** for suites that rely on a `GLOBAL` library keeping its state from one session to the next on a shared server.
- **The shared execution stays available:** the option `--no-session-processes`, or `ROBOT_JSONRPC_SESSION_PROCESSES`, runs all sessions in one Robot Framework execution, as today. `--session-processes` turns them on, which is the default.
- **The server says whether sessions share one execution:** its answer to `initialize` carries `shared_execution: true` exactly when it runs several sessions in one Robot Framework execution. The client words its warning after a reconnect by it: the state of a `GLOBAL` library is kept only on such a server.
- **Stopping:** on SIGTERM or SIGINT, the main process accepts no more connections and asks each session process to stop. A session process stops as the server does today: a running keyword completes and its result reaches the client, waiting requests are rejected, the connection closes. A session process also ends when the main process is gone, so no session process is left behind.
- **Tests:** unit tests of the main process, the session processes, the option, the capability and the client's warning; Robot tests of two clients that no longer wait for each other, of `GLOBAL` libraries per session and with the option, of stopping with sessions running, and of the warning after a reconnect.
- **Docs:** the guides Several libraries on one server, Sessions and rpc_scope and Lost connections and connect retry, the references Server and Protocol, and the roadmap.

Assumptions recorded for review:

- Starting a session process takes about 0.13 s until the first keyword returns on Linux and about 0.9 s on a Windows 11 VM, almost all of it `import robot`; relaying costs about 10–40 µs per keyword call on Linux and about 400 µs on that VM. Measured with a spike, see design.md. The maintainer decided that the time until the first keyword does not matter.
- Python's `multiprocessing` with the start method `spawn` works with the server started as `python -m robot_jsonrpcremote_server` and as the console script `robot-jsonrpcremote-server`, also on Windows. Not yet tried with the console script; task 2.1 checks it.

Out of scope: pre-started session processes; a limit on the number of session processes; ending a hanging keyword by ending its session process (keyword timeouts and cancellation, planned separately); several libraries over one connection; servers in other languages.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `server`: adds the session processes in `tcp` and `pipe-server` mode, their end with the connection and with the server, the option `--no-session-processes` with `ROBOT_JSONRPC_SESSION_PROCESSES`, and `shared_execution` in the answer to `initialize`; limits sharing `GLOBAL` libraries among clients to the shared execution; stopping and the result of a running keyword cover session processes.
- `protocol`: adds the optional field `shared_execution` of `ServerCapabilities`.
- `client`: the warning after a reconnect says that the state of a `GLOBAL` library is kept only when the server states `shared_execution`.

## Impact

- **Code:** the server's `__main__.py` (the option, the main process that accepts, starts and relays, and stopping) and a new module for the session processes in `packages/server/src/robot_jsonrpcremote_server/`; `_endpoint.py` for `shared_execution`; `ServerCapabilities` in the protocol package's `__init__.py`; the warning after a reconnect in `src/JsonRpcRemote/__init__.py`.
- **Wire format:** one optional field of `ServerCapabilities`. A server without it counts as running each session apart.
- **Dependencies:** none new; `multiprocessing` is part of Python.
- **Docs:** `docs/src/content/docs/guides/several-libraries.mdx`, `guides/sessions.mdx`, `guides/lost-connections.mdx`, `reference/server.mdx`, `reference/protocol.mdx` and `roadmap.mdx`.
- **Users:** clients of one server no longer wait for each other. A suite that needs a `GLOBAL` library to keep its state across sessions on a shared server uses `rpc_scope=GLOBAL`, so that the session lasts the run, or starts the server with `--no-session-processes`.
- **Follow-up:** `mirror-client-scopes` states what happens with `--no-session-processes`.
