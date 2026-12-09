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

Why the result of a keyword call: an exception of the object is no error of the protocol but a result that the suite sees, like a failing keyword, and the client already reads that form. The error carries the traceback of the exception, as that of a failed keyword does.

Unlike the other requests of `ServerEndpoint`, the three are not abstract: by default, they answer `-32601`. A server in Python that sends no references, such as the example server, needs no change, and a client gets the same answer as from a server in another language that leaves them out.

### 2. A reference names its methods and operations, and its hash

The server adds three fields to each reference (references, decision 4), computed once per class and memoized:

- `methods`: the names in `dir(type(obj))` that do not start with `_`, for which `inspect.isroutine()` holds, and that can be called or are class methods. `isroutine()` takes any descriptor without `__set__` for a method, also a cached property of `functools`, Django or another library, which is no callable; such a descriptor is read as an attribute. Properties and PyO3 getters are no routines, so they are read as attributes, too.
- `operations`: `call`, `contains`, `getitem`, `iter`, `len` and `next`, for each of `__call__`, `__contains__`, `__getitem__`, `__iter__`, `__len__` and `__next__` that the class has. Python looks up special methods on the class, so the class decides. The lookup goes through the `__dict__` of each class of the MRO, as Python's does: `getattr()` and `inspect.getattr_static()` on a class also find the metaclass, and with it the `__call__` of `type` for every class.
- `hash`: `hash(obj)`, or `null` when it raises, usually a `TypeError`.

Both lists are sorted. The methods and operations of a class are found once and memoized in a dict per class.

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
| `==`, `!=`, `<`, `<=`, `>`, `>=` | `robot/operation`; the same reference of the same session is equal without a request; another session's remote object is not equal, without a request; `==` and `!=` with a value that cannot be sent give `NotImplemented`, so Python compares by identity |
| `bool()` | `robot/operation` |
| `len()`, `in`, `[]`, calling | `robot/operation`, when the reference names the operation; calling with named arguments in `kwargs`, which only `call` takes; a slice as key travels as the typed value `slice` |
| `iter()` | the remote object itself when its object is an iterator (`next` in `operations`), else `robot/operation` `iter` |
| `next()` | `robot/operation` `next`, one item each |
| `str()`, `repr()` | the texts that came with the reference |
| `hash()` | the `hash` that came with the reference |
| a name that starts with `_` | `AttributeError` without a request |

Why the hash comes with the reference: equality now asks the server, so two remote objects for different references can be equal, and Python requires equal objects to have equal hashes. The server's hash satisfies that, since the server's objects satisfy it, and it needs no request. Python also requires the hash of a hashable object to stay the same, so a hash taken when the reference was made stays valid.

Why `str()` stays a snapshot: Robot Framework calls it on every value it logs. An object whose text changes shows the text of when it was sent; keywords and attributes give the current state.

### 4. Iteration asks for one item at a time

Each `next()` is one `robot/operation` with `next`, and the end is an error with the type `StopIteration`, which the client raises as `StopIteration`. Fetching several items ahead would run a generator further than the suite asked: its side effects would happen early, the items would show the state of when they were fetched, and every fetched object would become a reference that the server keeps. Pyro5 and `multiprocessing.managers` decide the same.

The result of `iter` travels as any result does. A generator, and any other iterator that pickle cannot copy, comes as a reference, and so one item per request. With pickles, an iterator that pickle copies, such as that of a list, comes as one pickle with its items, which then iterate on the client: such an iterator has no side effects to keep in order, and its items that pickle cannot copy still come as references. Found in review; the first wording of this change said that every iterator came as a reference.

Robot Framework's `@{...}` expands an iterable completely before a `FOR` loop, so such a loop costs one request per item. A library that hands out many items at once can return a list, which travels in one result.

### 5. The client asks synchronously from Robot Framework's thread

Attribute reads and operations happen while Robot Framework resolves variables or evaluates expressions, which are not asynchronous. The client submits the request to the session's event loop with `asyncio.run_coroutine_threadsafe` and waits for it, as `run_keyword` does with its own coroutine. Before the request, it flushes pending releases, so the request comes after them on the wire.

- If the call comes from the session's own event loop thread, it would wait for itself. It raises `RuntimeError` instead.
- If the session has ended, it raises the `TypeError` of an ended session without a request.
- If the connection is lost while it waits, it raises the lost-connection error, as a keyword call does.

The request has no timeout of its own, as a keyword call has none; a lost connection ends the wait.

### 6. Exceptions keep their type where Python relies on it

`AttributeError` makes `hasattr()` and `getattr()` with a default work. `StopIteration` ends iteration. `IndexError` ends Python's iteration by index of an object that has `__getitem__` but no `__iter__`, as many extension types do, and Robot Framework reports it for `${seq}[9]`. `KeyError` is what item access raises for a missing key. `TypeError` tells Robot Framework's conversion and Python's operators that an operation does not apply. These five, `OBJECT_ERRORS` of the protocol package, are raised as their own types, with the server's message and the server's traceback as a note, which Robot Framework logs with the traceback. Every other exception becomes a `RemoteError` whose message is `<type>: <message>`, as a failing remote keyword reports it, with the traceback as its details.

The client knows only the name of a type, not its classes. So for an exception of a subclass of one of the five, the server sends the built-in type in `type` and puts the name of the subclass in front of the message, such as `MissingItemError: the shelf has no missing`.

A `RemoteMethod` does not travel: its `__reduce_ex__` raises a `TypeError`, as that of a `RemoteObject` outside its session does, since the server could not call it. Getting a method of a remote object of a session that has ended fails as any other use does.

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

### 9. A result that the client does not decode releases its references

The server counts a reference for each result that carried it; the client counts what decoding reaches. A result that the client does not decode in full, because a part fails, such as a value of a class that only the server has, or not at all, because its caller stopped waiting, would keep its other objects on the server until the session ends. A timeout of Robot Framework interrupts the synchronous wait of an object request; it does not cancel a keyword call of JsonRpcRemote yet, which the roadmap plans as keyword timeouts and cancellation, but a keyword call that asyncio cancels is handled the same way. So:

- When decoding fails, the value format hands the references of the value that it did not reach to `References.unread`, and the client releases each once, without making a remote object for it.
- `ValueFormat.references_in` finds the references of a value without decoding it, also inside a pickle: an unpickler that makes a stand-in of every class reads the persistent IDs, without importing a module or running code of a class.
- The client sends each request through `asyncio.shield`; when its caller is cancelled, the request goes on, and its result releases its references when it arrives. An object request whose synchronous wait is interrupted cancels its call, which then does the same. On Windows, Robot Framework raises the timeout in the waiting thread only when the wait ends, so the result may already be there: then the client releases its references at once.

Found in the second review, with these fixes of the same review:

- `_declared_form` gives a form only when the declared class is itself a kind with a form; a declared subclass, such as a subclass of `float`, `Counter` or `pandas.Timedelta`, travels as without a declared type. The typing of `add-class-defined-forms` had replaced the checks of the exact classes by `isinstance`.
- The check of `decode` applies the rule of `tuple[A, B]` only to tuple types, so a tuple passes for `Sequence[int]`.
- The client drains the server's log messages after an object request only in the threads whose messages Robot Framework takes, `LOGGING_THREADS`; other threads leave them for the next drain.
- The caches by class, of the methods and operations, of own pickling and of the hints of fields, hold their classes weakly, so that classes made at run time, such as those of `unittest.mock`, do not pile up on a long-running server.

### 10. A path in a pickle is a path of the receiver's system

Found in the tests between machines: with pickles, a `pathlib.Path` without a declared type travelled as a pickle of `PosixPath` or `WindowsPath`, and the call failed on the other operating system with "cannot instantiate 'PosixPath' on your system". Without pickles, the typed form with `/` already worked.

Every pickle of the protocol package now comes from `_PathPickler`, whose `dispatch_table` reduces these two classes to `pathlib.Path` of their form with `/`, as typed JSON writes them, and falls back to `copyreg.dispatch_table` through a `ChainMap`, so that reducers registered later still count. `_Pickler`, the pickler with references, derives from it. A subclass of a path keeps its own pickling, and `PurePosixPath` and `PureWindowsPath` exist on every system.

## Risks / Trade-offs

- [Each attribute read and operation is a round trip; over a slow network, a loop that reads many attributes is slow] → Keywords that return lists or values in one result; the guide says that each read asks the server.
- [Methods with side effects run outside Robot Framework's keyword log] → The client logs each `robot/call_method` at `DEBUG` with the class and the method name, without the arguments, which may hold secrets.
- [A comparison with a remote object of an ended session raises instead of returning false, for example in `x in some_list`] → The same reference still compares without a request; other comparisons say clearly that the session has ended.
- [A hash taken when the reference was made does not follow an object whose hash changes] → Python already requires hashable objects to keep their hash.
- [The hash of the server agrees with equality only among remote objects of one session: a remote object that the server finds equal to a local value, such as a label equal to the text `OK`, has the server's hash, and Python randomizes the hashes of texts per process, so a set or dict that mixes the two does not find the one by the other] → Rare in suites; lists, `in` and `Should Be Equal` compare without hashes.
- [A request from the session's event loop thread would wait for itself] → It raises `RuntimeError`; nothing in the client calls attributes of remote objects on that thread.

## Migration Plan

None. The remote library has not been released as 1.0. This change is applied and archived after `add-remote-object-references`, whose requirements it modifies.
