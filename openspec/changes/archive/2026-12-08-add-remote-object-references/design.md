# Design

## Context

See proposal.md for the motivation and the specs for the requirements; this document only explains how.

The value format lives in `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`. `ValueFormat` is a frozen dataclass with the agreed pickle protocol and the further dict types. `_encode` walks a value as follows:

- Plain JSON stays as it is, and lists and dicts with string keys are walked item by item.
- A value whose place declares a type with a form travels in that form, and its parts are walked again.
- Anything else raises `_NeedsPickleError`, and `encode` then pickles the whole value with `pickle.dumps`. Without pickles, `_tagged` writes a typed value or raises `ValueCannotTravelError`.

Decoding unpickles `__pickled__` only at the top level and checks `__type__` before any declared type.

The server has one `RobotServerEndpoint` per connection. It builds that connection's `ValueFormat` in `initialize` and hands it to `_robot_run_keyword` in `_runner.py`, which decodes the arguments and encodes the return value in Robot Framework's runner thread. `RobotRemoteContext._submit` puts each command into one `_command_queue`, which that thread works through in order; importing, running and finalizing libraries all go through it. The request handlers of the endpoint submit their command before their first `await`, so commands enter the queue in the order in which their messages arrived. When a connection ends, `handle_client` in `__main__.py` calls `endpoint.finalize_all()` and then `endpoint.cleanup()`.

The client has one `_Session` per session. It holds the session's `value_format` and an `ended` event. `_encode_arguments` and `_decode_return_value` in `src/JsonRpcRemote/__init__.py` use that `value_format`. `get_keyword_types` gives Robot Framework the declared classes that are installed on the client. `JsonRpcRemote` is a listener of its own, with `_end_test` and `_end_suite`. Robot Framework calls the keywords of one import one at a time.

Observed before this change:

- PlatynUI's BareMetal library behind `robot-jsonrpcremote-server --stdio` fails `Wait Until Exists`, `Query` and `Get Pointer Position` with `cannot pickle 'platynui_native.UiNode' object` and similar errors. The error is the bare `TypeError` of `pickle.dumps` in `ValueFormat.encode`, with a traceback on the server's stderr, not the message `The return value of type ... cannot be sent`.
- BareMetal makes a new `UiNode` object for every query: two queries for the same element give two different Python objects, and the library keeps none of them. Neither `platynui_native.UiNode` nor `platynui_native.Point` allows a weak reference.
- Robot Framework 7.2 and 7.5 pass an object of an unrelated class unchanged to an argument whose declared class has no converter. This holds for the plain class and for a union with `None`, in static and dynamic libraries. So a remote object reaches `JsonRpcRemote.run_keyword` as it is, whatever class the definition declares.
- `Pickler.persistent_id` and `Unpickler.persistent_load` are pickle's hooks for objects that live outside the stream. `persistent_id` is called for every object before the memo. An object of an extension type without pickle support fails in `__reduce_ex__` with `TypeError: cannot pickle '...' object`, as do locks, sockets, open files and generators.

Observed in a prototype of this design, with client and server in one process but in the threads of the real ones and every message as JSON text, against BareMetal with its mock, under Robot Framework 7.3, 7.5 and 7.5.1:

- Elements, attributes, iteration, nested references in pickles and the release of local variables, test variables and return values that are not assigned all worked as designed.
- **Robot Framework frees ended variable scopes only through Python's cyclic garbage collector.** `Variables` holds a `VariableReplacer`, whose `VariableFinder` holds an `InlinePythonFinder` that points back at the `Variables` (`robot/variables/variables.py:34`, `robot/variables/finders.py:37`); this is so from 7.2 to 7.5.1. A local variable of an ended user keyword and a variable of an ended test stay alive until a collection runs.
  - A collection of generation 1 freed them in short tests; a full collection always did.
  - A return value that is not assigned goes at once.
  - In a process with Robot Framework, PlatynUI and 440,000 tracked objects, a collection of generation 0 or 1 took under 0.2 ms, a full one about 38 ms.
- **Some objects work only in the thread that made them.** PlatynUI's iterators, such as the one of `UiNode.children()`, are PyO3 classes marked `unsendable`. Used in another thread, they panic; deleted in another thread, they raise `RuntimeError` and leak. In the prototype, a recursive closure that held the server's entries formed a reference cycle. The cyclic collector then deleted such an iterator in Robot Framework's thread, with exactly that error.
- Robot Framework called `str()` on returned values about 200 times in 23 tests, but never `hash()`, `len()` or `iter()` on its own.

The remote library has not been released as 1.0, so client and server of this change need not work with older versions of each other.

## Goals / Non-Goals

**Goals:**

- Without pickles, whatever cannot travel as a value stays on the server; with pickles, pickle decides what cannot be copied, and a class that defines its own pickling decides how its objects travel.
- Values that travel today cost what they cost today: one pickling, no extra checks.
- An object stays on the server only as long as the suite can reach a remote object for it. It is released when Python's garbage collection on the client finds the remote object gone, and at the latest when the session ends.
- References need no pickles: with pickles turned off on either side, they work unchanged.
- The wire form, the rule and the pickling hooks are in the protocol package. Identity and lifetime belong to the side that owns them: the server keeps the objects, and the client keeps the remote objects and says when they are gone.

**Non-Goals:**

- Reading attributes or calling methods of a remote object from the client, and forwarding its truth value. A remote object is always true.
- Objects of the client that the server would refer to.
- A marker that a library sets on its own classes.
- References in the example servers in Python and Node.js.
- Mirroring Robot Framework's variable scopes on the server, so that a library's `Set Test Variable` or `VAR scope=TEST` on the server ends with the client's test. That is a change of its own, and releasing objects does not need it (see decision 6).
- Breaking the reference cycle of `Variables` in Robot Framework itself. That belongs to Robot Framework; once it is gone, scopes go without a collection.

## Decisions

### 1. References are part of the value format, with a references object per session

`ValueFormat` gets an optional field for the session's references, which each side supplies:

- On the server, an object that issues a reference text for an object and counts each result that carried it, finds the object for a text, applies releases, and drops everything when the session ends.
- On the client, an object that makes a remote object from a reference, counts the results that carried it, tells whether a remote object belongs to this session, and collects releases.

The protocol package does everything that both sides share: the wire form, the markers, the rule for which objects travel as references, pickling with persistent IDs, decoding references before declared types, and the params of `robot/release_references`.

Alternative: replace live objects in the runner before encoding, and remote objects in the client before sending. This would walk every value a second time and could not reach into pickles or typed forms. Rejected.

### 2. With pickles, pickle decides what cannot be copied, in a fast and a slow pass; without pickles, everything without a form stays

The walk of `_encode` stays. For an object of no kind that has a form, the steps are:

1. **Without pickles,** where the encoder keeps references, it becomes a reference, and so does any other value that would fail as one that may not travel, such as a dict with the key of a marker, a subclass of a JSON type or a `defaultdict`. The client, which keeps no objects, fails such an argument as before.
2. **With pickles:**
   - As a cheap check, if its `__reduce_ex__` raises an error for the protocol, it becomes a reference at once. That is usually a `TypeError`; a class's own pickling may refuse with another error, as ctypes does with a `ValueError` for pointers. This catches extension types such as `platynui_native.UiNode`, locks, sockets, files and generators. Functions, classes and the types of `copyreg.dispatch_table`, such as `re.Pattern`, skip the check: their `__reduce_ex__` raises, although pickle copies them by name or by their reducer.
   - Otherwise it needs a pickle. Pickle the whole value once, with a pickler whose `persistent_id` turns the references found so far into persistent IDs. This fast pass is all that values that travel today ever take. If it fails, the slow pass pickles the value again with a `persistent_id` that decides for each object of no kind with a form:
     - one that fails the cheap check stays whole;
     - one whose class defines its own pickling, with `__reduce__`, `__reduce_ex__`, `__getstate__`, `__getnewargs__` or `__getnewargs_ex__` other than those of `object` or with an entry in `copyreg.dispatch_table`, is pickled as its class defines it, and its parts go through the same `persistent_id`;
     - any other is tried on its own, with a plain `pickle.dumps` memoized by identity, and becomes a reference as a whole if that fails.

     If the top value itself stays whole, it goes out as a JSON reference, not as a pickle that holds only a persistent ID.

Why everything without a form stays on the server without pickles: such an object could not travel at all, and keeping it is the only way for the suite to use it. It needs no pickling to decide, so the server pickles nothing without pickles. The price is that an object that pickle can copy travels as a copy with pickles and as a reference without them. A suite whose library relies on the identity of such an object turns pickles off.

Why an object with pickle's default pickling is not taken apart: an object that holds a lock, a connection or a driver is usually the handle itself, such as a browser element that holds its driver. Pickling it with the lock as a reference inside would give the client a copy, and when sent back, the library would get a second copy, not its object.

Why an object whose class defines its own pickling is taken apart: the class says what its value is. PlatynUI's `EvaluatedAttribute`, for example, pickles its value and the `UiNode` that owns it; the client then gets the value, with a remote object for the owner. Dataclasses, named tuples, enums and the built-in containers are values by the protocol's own definition, so they are taken apart too, and a reference can sit in their parts.

The walk, the picklers and the references hold no reference cycles, neither recursive closures nor objects that point back at their owner (see decision 5 for why).

Alternatives:

- Any value that cannot be pickled becomes one reference as a whole. A tuple of two elements would then be one opaque reference, and `${a}    ${b}=` could not unpack it. Rejected.
- Only the `__reduce_ex__` check. It misses objects that reduce but whose state cannot be pickled, such as an object that holds a lock, and lambdas. Rejected as the only rule; kept as the cheap first check.
- Pickle decides also without pickles, by trying to pickle the object. An object that pickle can copy but that has no form would then fail without pickles, although it could stay on the server. Rejected.
- `Pickler.reducer_override`. It sees the same objects as `persistent_id` but cannot write a persistent ID. Rejected.

### 3. No option keeps the objects of a class by reference

An object that pickle can copy travels as a copy with pickles, even if the library relies on getting the same object back. Handles, the objects for which identity matters, usually hold something that pickle cannot copy, such as an extension type's handle, a lock or a connection, and stay on the server by themselves. Without pickles, every object without a form stays on the server, so a suite that needs identity for such an object turns pickles off.

Alternative: a server option `--by-reference CLASS`, with `ROBOT_JSONRPC_BY_REFERENCE`, that names classes whose objects stay on the server, matched by module and qualified name against the class and its base classes. It was implemented and dropped before release, as the maintainer decided: no library is known that needs it, and it can come back as a change of its own.

### 4. The wire form is a flat object, and the same object is the persistent ID

A reference is `{"__ref__": text, "type": name, "repr": text}`:

- It is flat, so that a server in another language writes it as easily as a typed value.
- `type` and `repr` are for the client only; the server reads `__ref__` alone.
- It uses `type`, not `__type__`, so that the decoder of typed values never takes a reference for a typed value.
- Inside a pickle, the persistent ID is the same object as a Python dict, so there is one form to read.

The server makes the texts from a random prefix per session, a full `uuid4().hex`, and a counter, and never reuses one, also not after it dropped the object. A reference from another session, or one whose object was dropped, is then unknown to the server, instead of naming some other object. The `repr` is `repr(obj)`, or `<shop.Cart object>` if `repr()` raises.

### 5. The server holds the objects strongly, and only its runner thread touches them

`RobotServerEndpoint` gets the references of its connection:

- A map from the identity of an object to its entry, and one from the text to the entry. An entry holds the object, its text and the number of results that carried it and that the client has not released yet.
- The connection's `ValueFormat` gets these references in `initialize`.

The entry holds the object by a strong reference, for three reasons:

- Once the keyword has returned, the entry is usually the only thing that holds the object. BareMetal keeps no `UiNode` that it returns. A weak reference would let the object go right after the response, and the client's reference would name nothing.
- Many of these objects do not allow a weak reference at all, among them `platynui_native.UiNode`.
- The identity of an object is a safe key only while the object lives; Python reuses it afterwards.

So no part of this design needs a weak reference to an object of a library. Objects that allow none are kept, found and dropped like any other:

- `platynui_native.UiNode` and most other extension types;
- classes with `__slots__` and no `__weakref__`;
- built-in types such as `tuple` (these never become references anyway).

The server holds them strongly and keys them by `id()`, which is valid because it holds them. The only weak references are on the client and point at remote objects, an own class that always allows them (decision 6). The tests use a class with `__slots__` and no `__weakref__` that counts its deletions in `__del__`, so that releasing is observable without a weak reference.

**Only the runner thread touches the references, and so the objects.** Libraries can return objects that work only in the thread that made them: PlatynUI's iterators, which are PyO3 `unsendable`, or COM objects of an apartment. The runner thread is the one in which every keyword runs, so it made them. Every use of the references therefore runs there:

- encoding a result;
- decoding arguments;
- applying a release;
- dropping everything at the end of the connection.

When an entry goes, the object loses its last reference there, and Python deletes it in that thread. With a single thread, the references need no lock.

When the connection ends, `handle_client` submits a command to `_command_queue` that drops all entries of the connection, before `finalize_all()` submits the finalizers of its libraries. So the objects go in the runner thread, and before a library's own cleanup runs. The client ends a session by finalizing its library first; when that is the last library of the connection, the server drops the objects before it finalizes it, and keeps the connection open for whatever follows. After that, the references refuse to issue new texts: a keyword that returns after the client has gone keeps nothing, and its response could not be sent anyway.

The cyclic garbage collector is the one way around this rule. It runs in whichever thread allocates, on the server also in the thread of the event loop, and deletes the objects of a reference cycle there. The server's own code therefore builds no cycle that reaches an entry (decision 2). Robot Framework's `result.Keyword`, which the runner makes for each call, is such a cycle with its body and keeps the arguments of the call; the runner clears them once the call is done, so that an argument goes when the session drops it. A cycle in a library's own code that holds a thread-bound object is outside what the server can control. PlatynUI is to make its iterators usable from any thread; that is a change of PlatynUI.

The count goes up once per result. The encoder collects the entries of one result and counts them only when the whole result is encoded, so a result that fails to encode counts nothing. It counts only the references that the value as sent holds: an attempt that it gave up, such as a walk that ended in a pickle that leaves a part out, may have kept others, and it drops them again.

An error of a command goes to the thread of the event loop, where it joins a reference cycle with the future that carries it. The runner clears the local variables of the frames of the error, of its cause and of its context before it hands it over, so that the arguments of a keyword that failed go when the session drops them, in the runner thread. The tracebacks keep their lines.

A reference in an argument that the session does not hold raises its own subclass of `ValueError`. `_decode_arguments` answers it with `-32602` and the message `Argument '<name>' refers to no object that this session holds.` It must not take the path for types that Robot Framework converts itself, which would hand the raw reference to the library.

### 6. The client releases a reference when Python collects its last remote object

Whether the suite still reaches a remote object is exactly what Python's garbage collection knows. One that a keyword returns to its caller, or that a suite stores in a suite variable or in a list, is not released while it is reachable. The client needs no knowledge of Robot Framework's scopes for this.

When an unreachable remote object is collected depends on Robot Framework. A return value that is not assigned goes at once. The variables of an ended keyword or test go only when Python's cyclic collector runs, because each scope of Robot Framework is a reference cycle (see Context). That is whenever Python decides to collect; decision 7 explains why the client adds no collection of its own.

The mechanics:

- The client-side references of a session keep a dict with weak values from the text to the remote object.
- Each remote object carries its own count of the results that carried its text, and decoding a result counts each text once. The count belongs to the object, not to the text: a new remote object for a text can be made in one thread while the callback of the old one runs in another, and the callback must report only the count of the object that died.
- When a remote object is made, `weakref.finalize` registers a callback, with `atexit=False`, so that nothing is sent while the interpreter exits. `RemoteObject` is a class of the client, so it always allows weak references, whatever the object on the server is.
- When Python collects the remote object, the callback moves the text and the object's count into a list of pending releases, under a lock. If no flush is scheduled yet, it schedules one on the session's event loop with `loop.call_soon_threadsafe`.
- The lock is reentrant: a callback can run in the thread that holds it, when a remote object dies while the client decodes a result.
- The callback runs in whatever thread drops the last reference: Robot Framework's thread, or any thread inside the garbage collector. So it only appends and schedules; it never sends and never blocks.
- If the session has ended or its loop is closed, the callback drops the release, since the server drops everything at the end of the connection.
- The flush sends everything pending as one `robot/release_references` notification on the session's connection. Releases are therefore sent right away, without waiting for another keyword call, and those that come together share one notification.
- Before `run_keyword` sends its request, it flushes too. A release that is pending when the suite makes its next call is then always ahead of that call on the wire, whichever runs first on the loop.
- If the same text arrives again before its release is sent, a new remote object starts a new count.
- On the server, the handler of the notification submits the release to `_command_queue` before its first `await`, like a keyword call. So the runner applies it only after every earlier call of any client has decoded its arguments. The release lowers the count of each entry and drops the entries that reach zero. It ignores texts that it does not hold.

The count settles the race in which the server sends a reference again while its release is on its way:

| Step | Server | Client |
|---|---|---|
| 1 | sends `X` (count 1) | remote object for `X` |
| 2 | sends `X` again in a new result (count 2) | the remote object is collected; release `X`, 1 is pending |
| 3 | applies `X`, 1: count 1, keeps the object | decodes the new result: a new remote object for `X` |

If the server had already dropped `X` before step 2, encoding the object again issues a new text, which is just as correct.

Alternatives:

- **Release at the end of Robot Framework's scopes,** with the client telling the server when a keyword, test or suite starts and ends. Values leave their scopes all the time: `RETURN ${element}`, `VAR ... scope=SUITE`, `Append To List ${ROWS} ${row}`. A release at the end of the scope where a reference arrived would drop objects that the suite still holds. Following where each value goes is what garbage collection already does. Rejected for releasing; the scope messages are useful for mirroring variable scopes, which is a change of its own.
- **Only at the end of the connection.** A session lasts a suite by default and the whole run with `rpc_scope=GLOBAL`, while most objects are needed for one keyword. A suite that queries thousands of elements would keep them all, and with them the application's own handles behind them. Rejected.
- **A keyword that releases objects.** Suites would have to call it, and would get it wrong. Rejected.
- **Weak references on the server.** See decision 5. Rejected.
- **A count per text.** Simpler, but the race above between a dying and a new remote object for the same text would release an object that the new one still needs. Rejected.

### 7. No option of the client collects garbage

The client runs no garbage collection of its own. A remote object that only the reference counter held goes at once, and so does a return value that is not assigned. One in the variables of an ended keyword or test goes at the next collection of Python's cyclic collector, which runs often in a Robot Framework run, since Robot Framework allocates much. A scope that reached the oldest generation can stay longer, at the latest until the session ends, when the server drops everything that is left: with the default `rpc_scope=SUITE` at the end of the suite. The objects that stay that long are few and usually small handles.

Alternatives:

- **An option that runs a full collection at the end of each test and suite.** Robot Framework 7.5 calls the listeners at the end of a test before it ends the variable scope of the test (`suiterunner.py`: `output.end_test` before `context.end_test`), so a collection there cannot free the variables of the ending test. At the end of a suite, a collection adds nothing: with `rpc_scope=SUITE` the session ends there, and with `GLOBAL` the next test follows. Rejected, as the maintainer decided.
- **An option that collects at the start of each test.** It would release what the ended test held before the next test calls its first keyword, for a full collection per test, which takes some tens of milliseconds in a large process. Rejected for the same reason: a suite that needs it can run `gc.collect()` in a test setup itself.

### 8. References need no pickles, and pickles stay optional

References are plain JSON, in results and in arguments, and inside typed values when no pickles are agreed. A server started with `--no-pickles`, or a client with `rpc_pickles=False`, keeps every part of this change:

- **The server never unpickles client data** when no pickles are agreed. That is the case today, and references add no unpickling. `persistent_load` exists only on the path that unpickles a pickle that was agreed, and it only looks up texts in the session's own map; it builds nothing.
- **The server's trial pickling reads no input.** With pickles, the rule of decision 2 calls `pickle.dumps` on objects that a library of the server returned, only to decide whether to send a reference; without pickles, the server pickles nothing. Pickling the server's own objects runs their own `__reduce__` and `__getstate__` and nothing that a client sent. A client cannot make the server unpickle or call anything through it.
- **A reference gives a client no new power.** It names an object that the server already handed out in this session, and the client can only pass it back to the same library's keywords. Reading attributes and calling methods of remote objects is a later change, which gets a switch of its own on the server.

### 9. The client's remote objects know their session

`JsonRpcRemote.RemoteObject` is a public class. A remote object holds:

- the reference text, the class name and the `repr` text;
- its count of results (decision 6);
- the client-side references of its session, which know whether the session has ended and which import of `JsonRpcRemote` it belongs to.

Its behavior:

- **Identity:** the dict with weak values of decision 6 makes the same reference decode to the same Python object while the suite holds it. Equality and hash by the session and the text cover the rest.
- **Text:** `str()` and `repr()` give the `repr` text from the server. Robot Framework calls `str()` often, and it costs no request.
- **Missing attributes:** `__getattr__` raises the `AttributeError` that names the class, the attribute and that the object stays on the server. It is only called for missing attributes, so special methods on the class are not affected.
- **Copies:** `__copy__` and `__deepcopy__` return the object itself, so a copy does not keep the reference alive on its own.
- **Pickling outside its session:** `__reduce_ex__` raises a `TypeError` saying that a remote object travels only back to its session. The client's own pickler never gets there, because its `persistent_id` takes the remote object first.

Before a call is sent, `_encode_arguments` finds remote objects of another session, also inside values. For one of an ended session, the `TypeError` says that the session has ended; for one of a session that still runs, that it belongs to another import of `JsonRpcRemote`. When both are true, the ended session is named, since that is what the suite has to change. Nothing is sent.

### 10. Robot Framework converts as for a local library

On the client, a remote object goes through Robot Framework's argument conversion unchanged (see Context), except where a type accepts `str`: Robot Framework turns any value into a string there. During a run, the client therefore gives Robot Framework `RemoteObject` next to each `str` in the declared types, also inside unions and the types of items. A `str` takes any value, so no message of a failed conversion changes. Libdoc, outside a run, still gets the types of the server. On the server, references are replaced before Robot Framework converts the arguments. Custom converters, such as PlatynUI's converter that takes a selector text or an element, therefore see the real object.

## Risks / Trade-offs

- [The variables of ended keywords and tests hold their remote objects until Python's cyclic collector runs; a scope that reached the oldest generation can stay for long] → The end of the connection drops everything that is left. The guide says when objects are released.
- [A thread-bound object in a reference cycle of a library is deleted by the cyclic collector in whatever thread runs it] → The server builds no such cycle itself, and does all its own work in the runner thread. PlatynUI makes its iterators usable from any thread. Other libraries keep this risk, as they would in any process with more than one thread.
- [The release callback runs in whatever thread drops the last reference, also inside the garbage collector, and possibly while the session ends] → It only appends under a reentrant lock and schedules a flush on the loop. A closed loop or an ended session makes it drop the release, which the end of the connection covers.
- [The slow pass pickles nested objects on their own, which costs O(n · depth)] → It runs only where pickling the value already failed, where the call fails today.
- [The cheap check calls `__reduce_ex__` once more for objects without a form that do pickle] → Only for such objects. In the standard library it has no side effects; a library with an expensive one pays once more.
- [An object that pickle can copy but whose identity matters travels as a copy with pickles] → Turning pickles off keeps it on the server; the guide says so.
- [Each reference carries a `repr` text, which costs time and size] → `repr()` is usually cheap; PlatynUI's `UiNode` asks the application for nothing in it.
- [A remote object is always true, while the local object may not be; PlatynUI's `UiNode` is false once its element is gone] → Out of scope; the guide says that attributes and state are read through keywords.
- [A reference that the client never decodes stays on the server until the session ends: when decoding a result fails before it reaches the reference, when a timeout of Robot Framework cancels a call whose result arrives later, or when the server cannot send a response that it encoded] → Rare, and the end of the session drops it. Known limitation.
- [Unpickling on the server now also looks up references] → `persistent_load` only finds objects in the session's own map and builds nothing, so pickles gain no new power (decision 8). Objects that stay on the server travel as JSON, not as pickles, which supports the later protection of pickles (SEC-1).

## Migration Plan

None. The remote library has not been released as 1.0, and client and server are used in the same version. A dict with the key `__ref__` now pickles, or fails without pickles; nothing in the repository sends one.

## Open Questions

- Whether to cut long `repr` texts to a maximum length. This can be decided later without changing the form.
