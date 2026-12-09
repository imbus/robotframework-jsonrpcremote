# Design

## Context

See proposal.md for the motivation and the specs for the requirements; this document only explains how.

Today, `run()` in `__main__.py` starts the transport in a thread of its own (`RobotJsonRpcRemoteServerThread`, an asyncio loop with one `RobotServerEndpoint` and one `JsonRpcPeer` per connection) and runs Robot Framework in the main thread: `RobotRemoteContext.run()` runs an internal suite whose one keyword is the hook loop that takes the commands of all connections from one queue, one after another. Robot Framework keeps its state in process-wide singletons (`EXECUTION_CONTEXTS`, `LOGGER`, the namespace with its keyword store), so a second execution in the same process is not possible.

The modes `stdio` and `pipe` already serve exactly one session per process: the server stops when that connection ends (`_serve_single_client()`). In `pipe` mode the server connects to the address that it gets with `--pipe=<address>`, which `create_pipe_subprocess()` of jsonrpcpeer uses to start a process with a private pipe: a socket file in a new directory with mode 0700 elsewhere than on Windows, a pipe with a random name on Windows.

When a single-client server stops, `RobotRemoteContext.stop()` ends the hook loop after the running command, fails the queued ones with `SHUTTING_DOWN`, and `close_clients()` waits up to 5 seconds for the running requests to send their responses before it closes the connection. When the input of a connection ends instead, the peer closes its writer at once (`JsonRpcPeer._finish()`), so the result of a keyword that is still running cannot reach the client.

A spike (session process started as the server in `pipe` mode, and a relay process that accepts TCP and copies the bytes to it), Python 3.12, keyword `Convert To Upper Case` of `String`:

| | Linux (host) | Windows 11 (VM, Insider build) |
|---|---|---|
| New session process until the first keyword returns | 130–145 ms | 950–990 ms (4.4 s cold) |
| of it, `import robot` | ~110 ms | ~900 ms |
| Keyword round trip, server in `tcp` mode | 200–260 µs | 1070–1100 µs |
| Keyword round trip, relayed to a session process | 215–260 µs | 1440–1470 µs |
| Session process over its pipe, without relay | 176–226 µs | 934–966 µs |
| `Get Length` of a 5 MiB string, direct / relayed | 30–36 / 30–33 ms | 42–51 / 49–73 ms |

Subinterpreters were tried with Python 3.14's `concurrent.interpreters`: `TestSuite.run()` of Robot Framework 7.5 fails there with `ValueError: signal only works in main thread of the main interpreter`, raised by `STOP_SIGNAL_MONITOR.__exit__`; its timeouts on POSIX need `signal(SIGALRM)` as well; extension modules without support for several interpreters do not import (`_tkinter`, `readline` and `_curses` refused); PyO3, and with it BareMetal, does not support them yet; the public API needs Python 3.14.

## Goals / Non-Goals

**Goals:**

- One code path for the session: a session process is the server for one client, as in `pipe` mode, so everything that holds for a client of that mode holds for a session process.
- The transport of the client does not reach the session process; later transports, such as WebSockets and TLS, end in the main process.
- No session process outlives the server, also when the server is killed.
- `--no-session-processes` keeps today's code path unchanged.

**Non-Goals:**

- A fast start of a session process; the maintainer decided that the time until the first keyword does not matter.
- Ending a hanging keyword by ending its process; that belongs to keyword timeouts and cancellation.
- A limit on the number of session processes.

## Decisions

### 1. A process per connection, in `tcp` and `pipe-server` mode only

The unit is the connection, which is one session of the client today. A client cannot be told apart from another by anything but its connection, so a process per client would need an identity that the protocol does not have. Two libraries that one Robot Framework run imports over the same server are two sessions and therefore two processes; grouping them needs several libraries over one connection, which the roadmap plans.

`stdio` and `pipe` mode stay as they are: their server process already serves one session. `--no-session-processes` has no effect there.

Alternatives: subinterpreters, rejected for the reasons in Context. A Robot Framework execution per session in threads of one process, rejected: Robot Framework's state is process-wide.

### 2. The main process relays the bytes

The main process accepts connections as today. For each, it starts a session process, connects it over a private pipe, and copies what it reads from either side to the other, with back-pressure (`drain()`), without reading the messages. When the client's side ends, it closes the session's side, and the session process finalizes and exits as a server in `pipe` mode does. When the session's side ends, it closes the client's connection.

The maintainer's reason: how the server was started must not matter for how the main process and its session processes talk. The relay costs about 10–40 µs per keyword call on Linux and about 400 µs on the Windows VM (Context), little against keywords that take milliseconds.

Alternative: handing the accepted socket or pipe to the session process (descriptor passing on POSIX, `socket.share()` and duplicated pipe handles on Windows). No cost per call, but code per platform, a new mode of the server for an inherited connection, and a control channel anyway. Rejected by the maintainer.

### 3. `multiprocessing` with `spawn` on every platform

The main process starts a session process with `multiprocessing.get_context("spawn").Process`, whose target gets the server's settings as Python objects, the address of the private pipe and the reading end of a stop channel (decision 5). No setting goes back through a command line.

`spawn` everywhere was the maintainer's choice. Alternatives: `forkserver` on Linux, with `robot` preloaded, which would make the start almost free there; `fork`, which Python 3.12 warns about in a process with threads and no longer uses as a default from 3.14 on; starting the server's command line with `create_pipe_subprocess()`, which would need every setting turned back into arguments.

Session processes are not daemonic: `multiprocessing` terminates daemonic children at exit, which would skip the graceful stop, and a daemonic process may not start processes of its own, which a library keyword may need. `Process.start()` blocks while it spawns, so the main process calls it in a worker thread and keeps relaying for the other sessions meanwhile.

`spawn` imports the main module of the parent in the child as `__mp_main__`. With `python -m robot_jsonrpcremote_server`, that is `robot_jsonrpcremote_server.__main__`, whose `run()` is guarded by `if __name__ == "__main__"`. The console script `robot-jsonrpcremote-server` is checked on Linux and Windows in task 2.1.

### 4. The session process is the server in `pipe` mode

`run()` is split into parsing the command line and serving with the settings it gives (a picklable dataclass of the mode, the pipe name, the libraries, `--pythonpath`, `--variable`, `--variablefile`, `--outputdir`, `--pickles`, `--object-access`, `--send-tracebacks` and `--verbose`; every later option of the server belongs there too). The CLI calls the second part; the target of a session process calls it with the settings of the main process and the mode `pipe` with its private address. Robot Framework therefore runs in the main thread of the session process, as today, so its signal handling and, later, its timeouts work there.

The main process makes the private pipe as `create_pipe_subprocess()` does: a new address, `start_pipe_server()` of jsonrpcpeer, one accepted connection, then it stops listening and removes the address. It waits for the connection or for the end of the process, whichever comes first; a process that ends before it connects is a failed session start (decision 7).

Alternative: a public helper in jsonrpcpeer that starts a `multiprocessing.Process` with a private pipe, next to `create_pipe_subprocess()`. Rejected for now: the server is its only user, and jsonrpcpeer's API stays as it is.

### 5. A stop channel per session process

On SIGTERM or SIGINT, the main process stops accepting connections and sends `stop` to each session process over a `multiprocessing.Pipe(duplex=False)` of its own. A daemon thread in the session process waits on its end and calls `RobotRemoteContext.stop()` on `stop` or on the end of the pipe. From there the session process stops as a single-client server does today: the running keyword completes, its result goes through the relay to the client, queued and later requests get `SHUTTING_DOWN`, and the connection closes after at most 5 seconds of waiting for running requests. The main process relays until each session's side ends, closes the client connections, waits for the session processes to exit, and exits with exit code 0.

Why not ending the session's input: the peer closes its writer at the end of its input, so a running keyword's result would be lost. Why not signals: on Windows, `Process.terminate()` ends the process at once, and a console control event for one child needs a process group of its own, which `spawn` cannot give it.

Ctrl+C in a terminal reaches the main process and the session processes alike, on POSIX through the process group and on Windows through the console. A session process ignores SIGINT from its first statement on, until Robot Framework installs its handler, which the server's patch turns into `RobotRemoteContext.stop()`. Both ways lead to the same stop.

If the main process is killed, both pipes of each session process end: the data pipe ends the session as a disconnect does, and the stop channel asks for the stop as well. A session process whose keyword never returns ends once the keyword returns, as the server does today.

### 6. The main process runs no Robot Framework

With session processes, the main process runs only the event loop, in its main thread, and handles SIGINT and SIGTERM itself: with `loop.add_signal_handler()` on POSIX, with `signal.signal()` and `call_soon_threadsafe()` on Windows. A failed start, such as a port in use, is reported as today. With `--no-session-processes`, and in `stdio` and `pipe` mode, `run()` keeps today's structure: transport thread, Robot Framework in the main thread.

### 7. Logs name the session

The main process numbers its sessions from 1 and logs at INFO when a session starts, with the client's address and the process ID, and when it ends, with the exit code. A session process prefixes its log lines with `[session N]` and logs the messages that a server logs at its start and stop, such as `Server is up and running`, at DEBUG. Session processes write to the stderr of the main process, which they inherit.

A session process that ends before it connects to its pipe is logged as an error with its exit code, and the main process closes the client's connection; the client reports it as a session start that failed.

### 8. `shared_execution` and the client's warning

`ServerCapabilities` gets the optional `shared_execution: bool | None`. `RobotServerEndpoint` states `True` only in `tcp` and `pipe-server` mode with `--no-session-processes`; everywhere else it leaves the field out. The client's `_state_after_reimport()` takes the capabilities of the new session: a `GLOBAL` library keeps its state, unless the server restarted, only when they state `shared_execution`. The check of `started_server` goes, since a server that the client started serves one session and never states it.

### 9. The option

`--session-processes` / `--no-session-processes` is built like `--pickles`: a `BooleanOptionalAction` whose default comes from `ROBOT_JSONRPC_SESSION_PROCESSES`, read with the same truth values, and a usage error for any other value. The help names the modes it applies to.

## Risks / Trade-offs

- [Each session process imports Robot Framework and the library anew; about 0.9 s per session on the Windows VM, so `rpc_scope=TEST` costs that per test] → Accepted by the maintainer. A pre-started session process could hide it later without changing the specs.
- [Variable files of the server run once per session process instead of once per server] → A variable file with side effects runs them per session; the reference Server says so.
- [A `GLOBAL` library no longer keeps its state across the sessions of a shared server] → `rpc_scope=GLOBAL` keeps one session for the run, and `--no-session-processes` keeps the old behavior. The warning after a reconnect says which applies.
- [`spawn` with the console script on Windows is not tried yet] → Task 2.1 checks both ways to start the server on Linux and Windows before the rest builds on it.
- [Many clients at once mean many processes] → One process per connected client, as long as it is connected. No limit, as for connections today.
- [The relay copies every byte once more] → Measured: 10–40 µs per call on Linux, about 400 µs on the Windows VM, and no visible difference for 5 MiB on Linux.

## Migration Plan

None beyond the docs: the remote library has not been released as 1.0. Users who rely on a `GLOBAL` library shared by several sessions of a server start it with `--no-session-processes`.
