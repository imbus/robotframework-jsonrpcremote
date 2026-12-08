# Proposal

## Why

Some libraries hand out objects that stand for something alive on the machine where the library runs, and expect to get the same object back in a later keyword call: a UI element of a desktop application, a browser element, an open connection, a session. Such an object cannot travel as a value. A copy on the client is useless, and a copy sent back is no longer the object the library holds. Today, a keyword that returns one fails the call. PlatynUI's BareMetal library is an example: `Wait Until Exists`, `Query` and `Get Element At Point` return elements of the type `platynui_native.UiNode`, which wraps a live handle into the accessibility tree. Through JsonRpcRemote, each of these calls fails with `cannot pickle 'platynui_native.UiNode' object`, and with `rpc_pickles=False` with `cannot be sent: it is not JSON`. So does any keyword that returns an object holding a lock, a socket or an open file.

The change `encode-json-values-natively` left these objects out of scope because they "would need handles that stay on the server". This change adds those handles. Robot Framework's Remote library has no equivalent, so this makes JsonRpcRemote the way to run such libraries remotely.

## What Changes

- **References:** an object that cannot travel as a value stays on the server. The server keeps it and sends a reference instead: a JSON object with the key `__ref__`, which holds a text that the server issued for that object, together with the name of the object's class and the text of its `repr()`. A reference is plain JSON, so it travels with or without pickles, and a server in another language can send one too.
- **Which objects become references:**
  - Automatically, with pickles agreed, an object that has no form in the protocol and that pickle cannot copy, such as an object of an extension type without pickle support, or an object that holds a lock, a socket or an open file. Today, such an object fails the call. Objects that pickle can copy keep travelling as pickles, so no call that works today behaves differently. An object whose class defines its own pickling is a value: it is pickled as its class defines it, and only its parts that pickle cannot copy travel as references.
  - Automatically, without pickles, every object that is neither plain JSON nor typed JSON. Today, such an object fails the call on the server.
- **References inside other values:** a reference can take the place of any part of a value: an item of a list, dict, tuple or set, or a field of a dataclass or named tuple. Inside a pickle, a reference travels as a persistent ID of pickle. The same object keeps the same reference for as long as the server keeps it.
- **The client side:** a reference becomes a `JsonRpcRemote.RemoteObject`, whatever the declared return type, also when the declared class is not installed on the client. It shows the server's `repr()` text in the log, and two remote objects for the same object are equal. Reading one of its attributes fails with a message that says that the object stays on the server. Passed to a keyword of the same session, it travels back as its reference, and the keyword gets the original object. Robot Framework's argument conversion on the server sees that object, so custom converters keep working.
- **Lifetime:** the server keeps an object as long as the suite can still reach a remote object for it.
  - When Python collects the last remote object for a reference, the client tells the server right away, with the new notification `robot/release_references`, and at the latest before the next request of the session.
  - The server holds its objects by strong references, so objects that allow no weak references, such as `platynui_native.UiNode`, work like any other.
  - The server counts how often it sent each reference, and drops the object once every sending is released. A reference that it sends again while a release is on its way therefore stays valid.
  - It applies releases in order with the keyword calls that arrived before them.
  - When the connection of a session ends, the server drops whatever is left.
  - Robot Framework frees the variables of an ended keyword or test only when Python's cyclic garbage collector runs, because each of its variable scopes is a reference cycle. So an object in a keyword's local variable or in a test variable is released at the next collection after its scope ended, and one that a suite keeps in a suite variable or a list stays as long as the suite holds it.
  - The client runs no garbage collection of its own: Python's collections release these objects soon enough, and the end of the session drops the rest.
- **Threads:** the server encodes, decodes, releases and drops kept objects only in the thread that runs the keywords, also at the end of a connection. Objects that work only in the thread that made them, such as PlatynUI's iterators, can therefore stay on the server.
- **Failures:** a remote object from a session that has ended, or from another import of JsonRpcRemote, fails the call before anything is sent, with a message that says which. The server refuses a reference that the session does not hold.
- **Pickles stay optional:** references are plain JSON and work unchanged with `--no-pickles` on the server or `rpc_pickles=False` on the client. The server never unpickles when no pickles are agreed, and then pickles nothing either. With pickles, to decide whether an object becomes a reference, it only pickles its own objects, which reads nothing that a client sent.
- **The marker:** a dict that holds the key `__ref__` no longer travels as plain JSON. Like a dict with `__pickled__` or `__type__`, it is pickled, or fails without pickles. The remote library has not been released as 1.0, so the protocol changes without a negotiation or a migration path for older clients and servers.
- **Tests:** unit tests of the value format, the client and the server, for references with and without pickles, nested references, identity, releasing with its races, and the failures. Robot tests of the whole round trip, including releasing after a keyword, `rpc_scope`, two imports, pickles turned off on either side, an object bound to its thread, and a declared class that is not installed on the client.
- **Docs:** the guide Values and types gets a section on objects that stay on the server, with a runnable example. The pages Protocol, Server and Library describe the reference form, the release notification, the objects that a session keeps, and `RemoteObject`. The README, the page Why JsonRpcRemote and the page Status and roadmap list references as available.

Assumptions recorded for review:

- With pickles agreed, pickle decides whether an object can be copied: the server is a Python process and can try. Without pickles, every object without a form stays on the server, since it could not travel otherwise. So an object that pickle can copy travels as a copy with pickles and as a reference without them; the guide says so, and a suite whose library must get such an object back turns pickles off.
- An object whose class defines its own pickling, with `__reduce__`, `__reduce_ex__`, `__getstate__`, `__getnewargs__` or `__getnewargs_ex__` other than those of `object` or with an entry in `copyreg.dispatch_table`, is a value that its class describes, such as an attribute of PlatynUI that holds its value and the element that owns it. With pickles, it is pickled as its class defines it, and the element in it travels as a reference.
- Dataclasses, named tuples, enums and the other kinds that have a form stay values. Their parts follow the same rules, so a dataclass can hold a reference in a field.
- Objects that a client creates do not become references: the server cannot reach back into the client. An argument that cannot travel as a value still fails the call.
- Whether the suite still reaches a remote object is what Python's garbage collection says on the client. Robot Framework drops the variables of a keyword or a test when it ends, but only the cyclic collector frees them, so the release follows its scopes with a delay. A value that something else still holds, such as a traceback of a failed keyword, is released when that goes, and at the latest when the session ends.
- These points were checked in a prototype with PlatynUI's BareMetal library against its mock, under Robot Framework 7.3, 7.5 and 7.5.1 (see the design's context).

Out of scope: reading attributes or calling methods of a remote object from the client; an option of the server or a marker of a library that keeps the objects of a class by reference, also where pickle could copy them; references in the example servers; mirroring Robot Framework's variable scopes on the server, which a change of its own covers; and breaking the reference cycle of Robot Framework's variable scopes, which belongs to Robot Framework.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `protocol`: adds the reference form, the rule for which objects travel as references, references inside other values and inside pickles, decoding of references, and the notification `robot/release_references`. Pickling of values without a declared type takes references into account. `__ref__` joins the markers, and a value fails as one that may not travel only when it is not a reference.
- `client`: adds the `RemoteObject` that a reference becomes, sending remote objects back, releasing a reference once the suite no longer reaches it, references without pickles, and the failure for a remote object from another or an ended session.
- `server`: adds the objects that a session keeps, counting and releasing them in the thread that runs the keywords, arguments that are references, and the refusal of a reference that the session does not hold. A return value no longer fails for lack of pickles: what cannot travel as a value stays on the server.

## Impact

- **Code:** the value format in `packages/protocol/src/robot_jsonrpcremote_protocol/values.py` (reference form, the rule, pickling with persistent IDs) and the new notification with its params in its `__init__.py`; the client in `src/JsonRpcRemote/__init__.py` (a new `RemoteObject`, the session's references and their release); the server in `packages/server/src/robot_jsonrpcremote_server/` (`_endpoint.py` for the objects of a connection and the release, `_runner.py` for encoding and decoding with them and for queueing releases).
- **Wire format:** a new marker `__ref__` with the reference object, and the notification `robot/release_references`. A server that sends no references never gets the notification.
- **Docs:** `docs/src/content/docs/guides/values-and-types.mdx` with a new example in `docs/examples/references/`, `docs/src/content/docs/reference/protocol.mdx`, `docs/src/content/docs/reference/server.mdx`, `docs/src/content/docs/reference/library.mdx`, `docs/src/content/docs/why-jsonrpcremote.mdx`, `docs/src/content/docs/roadmap.mdx` and `README.md`.
- **Users:** keywords that fail today because they return a live object start to work. PlatynUI's BareMetal library can be used remotely with elements, not only with selectors.
