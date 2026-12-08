# Design

## Context

See proposal.md for the motivation and the specs for the requirements; this document only explains how. It builds on the design of `add-remote-object-references`, whose decisions it refers to as "references, decision N".

After `add-remote-object-references`:

- A reference is `{"__ref__", "type", "repr"}`, and the client makes a `RemoteObject` from it, whose `str()` and `repr()` give the `repr` text. Its `__getattr__` refuses every name; equality and hash go by the session and the reference text.
- The server keeps the objects of a connection on its `RobotServerEndpoint` and touches them only in the runner thread, through `RobotRemoteContext._command_queue` (references, decision 5). Results count once per reference, and releases come with `robot/release_references`.
- The client's session sends requests from Robot Framework's thread through its own event loop: `run_keyword` submits a coroutine with `asyncio.run_coroutine_threadsafe` and flushes pending releases before the request.

A prototype of both changes ran against BareMetal with its mock under Robot Framework 7.3, 7.5 and 7.5.1:

- `${el.name}`, `${el.parent()}`, `${attr.value}`, `${attr.owner().name}`, `Should Be Equal ${attr} OK`, `IF ${el}` and `FOR ... IN @{el.children()}` all worked with the requests of this design.
- In 23 tests, Robot Framework called `str()` on returned values about 200 times, and `hash()`, `len()` or `iter()` never on its own.
- `FOR ... IN @{gen}` expands the whole iterable before the loop, also with `BREAK`; locally it is the same.
- In the prototype, a method call cost two requests, one to read the bound method and one to call it.

Other Python RPC libraries take these approaches:

- RPyC forwards every attribute and special method, `str`, `repr` and `hash` included, and builds the class of its proxies from the methods of the remote class.
- Pyro5 offers only methods and properties that the server marked as exposed.
- Both, and `multiprocessing.managers`, iterate one `next()` per request.

## Goals / Non-Goals

**Goals:**

- A suite uses the attributes, methods and operations of a remote object as it would those of the local object, with the same results and the same exceptions where Python relies on them.
- What Robot Framework does on its own with a value, mostly `str()`, costs no request.
- Libraries need no change: what a suite can reach is what Python can reach on the object, minus private names.
- A server can turn it all off.

**Non-Goals:**

- Setting and deleting attributes, arithmetic, context managers, `dir()`, `await`.
- Caching values of attributes: objects such as UI elements change.
- Callbacks from the server to objects of the client.

## Decisions

### 1. Three requests, with the result of a keyword call

`robot/get_attribute`, `robot/call_method` and `robot/operation` are requests of the server's definition, with their own params, and each answers with a `RunKeywordResult`: `result`, or `error` with a `RunKeywordError` that carries the message and the type of the exception.

Why three and not one: each has a clear shape that a server in another language can implement, and the error of an unknown operation stays within `robot/operation`.

Why the result of a keyword call: an exception of the object is no error of the protocol but a result that the suite sees, like a failing keyword, and the client already reads that form.

### 2. A reference names its methods and operations, and its hash

The server adds three fields to each reference (references, decision 4), computed once per class and memoized:

- `methods`: the names in `dir(type(obj))` that do not start with `_` and for which `inspect.isroutine()` holds. Properties and PyO3 getters are no routines, so they are read as attributes.
- `operations`: `len`, `contains`, `getitem`, `iter`, `next` and `call`, for each of `__len__`, `__contains__`, `__getitem__`, `__iter__`, `__next__` and `__call__` that the class has. Python looks up special methods on the class, so the class decides.
- `hash`: `hash(obj)`, or `null` when it raises `TypeError`.

On the client, for each set of `operations`, one subclass of `RemoteObject` defines exactly those special methods; the classes are cached. Methods are not special: `__getattr__` checks `methods` and returns a bound `RemoteMethod`, without a request. Its call sends `robot/call_method`, so a method costs one request, not two as in the prototype.

Alternatives:

- **Forward every attribute and special method, as RPyC does.** Robot Framework's own `str()` calls would each cost a request, and `hasattr()` probes for special names would too. Rejected.
- **Only names that the library exposes, as Pyro5 does.** Libraries would need changes, against the server's promise to run them as they are. Rejected.
- **One `RemoteObject` class with all special methods.** Every remote object would look iterable and sized to Robot Framework and `isinstance()`, and `len()` on a UI element would cost a request before it fails. Rejected.

### 3. What travels and what stays local

| On the client | How |
|---|---|
| attribute, `${el.name}` | `robot/get_attribute` |
| method, `${el.parent()}` | `robot/call_method` |
| `==`, `!=`, `<`, `<=`, `>`, `>=` | `robot/operation`; the same reference of the same session is equal without a request; another session's remote object is not equal, without a request |
| `bool()` | `robot/operation` |
| `len()`, `in`, `[]`, calling | `robot/operation`, when the reference names the operation |
| `iter()` | the remote object itself when its object is an iterator (`next` in `operations`), else `robot/operation` `iter` |
| `next()` | `robot/operation` `next`, one item each |
| `str()`, `repr()` | the texts that came with the reference |
| `hash()` | the `hash` that came with the reference |
| a name that starts with `_` | `AttributeError` without a request |

Why the hash comes with the reference: equality now asks the server, so two remote objects for different references can be equal, and Python requires equal objects to have equal hashes. The server's hash satisfies that, since the server's objects satisfy it, and it needs no request. Python also requires the hash of a hashable object to stay the same, so a hash taken when the reference was made stays valid.

Why `str()` stays a snapshot: Robot Framework calls it on every value it logs. An object whose text changes shows the text of when it was sent; keywords and attributes give the current state.

### 4. Iteration asks for one item at a time

Each `next()` is one `robot/operation` with `next`, and the end is an error with the type `StopIteration`, which the client raises as `StopIteration`. Fetching several items ahead would run a generator further than the suite asked: its side effects would happen early, the items would show the state of when they were fetched, and every fetched object would become a reference that the server keeps. Pyro5 and `multiprocessing.managers` decide the same.

Robot Framework's `@{...}` expands an iterable completely before a `FOR` loop, so such a loop costs one request per item. A library that hands out many items at once can return a list, which travels in one result.

### 5. The client asks synchronously from Robot Framework's thread

Attribute reads and operations happen while Robot Framework resolves variables or evaluates expressions, which are not asynchronous. The client submits the request to the session's event loop with `asyncio.run_coroutine_threadsafe` and waits for it, as `run_keyword` does with its own coroutine. Before the request, it flushes pending releases, so the request comes after them on the wire.

- If the call comes from the session's own event loop thread, it would wait for itself. It raises `RuntimeError` instead.
- If the session has ended, it raises the `TypeError` of an ended session without a request.
- If the connection is lost while it waits, it raises the lost-connection error, as a keyword call does.

The request has no timeout of its own, as a keyword call has none; a lost connection ends the wait.

### 6. Exceptions keep their type where Python relies on it

`AttributeError` makes `hasattr()` and `getattr()` with a default work. `StopIteration` ends iteration. `TypeError` tells Robot Framework's conversion and Python's operators that an operation does not apply. These three are raised as their own types, with the server's message. Every other exception becomes a `RemoteError` whose message is `<type>: <message>`, as a failing remote keyword reports it.

### 7. The server answers in the runner thread and checks before it touches anything

The handlers of the three requests submit their work to `_command_queue` before their first `await`, like `run_keyword`, so it runs in the runner thread and in order with the session's keyword calls and releases (references, decision 5). Before it touches the object, the runner refuses with `-32602`:

- a reference that the session does not hold;
- a name that starts with `_`;
- an operation that the protocol does not list.

The client already refuses names with `_`. The server checks again because the protocol is open to other clients, and `__class__` or `__dict__` would reach far beyond the library's objects.

### 8. `--no-object-access` turns the requests off, like `--no-pickles`

The option and `ROBOT_JSONRPC_OBJECT_ACCESS` follow `--pickles` and `ROBOT_JSONRPC_PICKLES`, truth values included. Turned off, the server answers the three requests with `-32601` and a message that names `--no-object-access`, before it resolves the reference.

Why on by default: references alone serve suites that only pass objects back. But libraries document the attributes of their objects, and suites expect them to work, as they expect pickles to work. A server that must offer only keywords turns both off.

What it guards against: with object access, a client can call any public method of every object that the library handed out in the session, not only the library's keywords. It reaches no other objects, and no private names.

## Risks / Trade-offs

- [Each attribute read and operation is a round trip; over a slow network, a loop that reads many attributes is slow] → Keywords that return lists or values in one result; the guide says that each read asks the server.
- [Methods with side effects run outside Robot Framework's keyword log] → The client logs each `robot/call_method` at `DEBUG` with the class and the method name, without the arguments, which may hold secrets.
- [A comparison with a remote object of an ended session raises instead of returning false, for example in `x in some_list`] → The same reference still compares without a request; other comparisons say clearly that the session has ended.
- [A hash taken when the reference was made does not follow an object whose hash changes] → Python already requires hashable objects to keep their hash.
- [A request from the session's event loop thread would wait for itself] → It raises `RuntimeError`; nothing in the client calls attributes of remote objects on that thread.

## Migration Plan

None. The remote library has not been released as 1.0. This change is applied and archived after `add-remote-object-references`, whose requirements it modifies.
