# Proposal

## Why

The change `add-remote-object-references` lets a remote library hand out objects that stay on the server: the suite gets a `RemoteObject` and passes it back to keywords. The remote object is opaque, though. Libraries document attributes and methods of the objects that their keywords return, and suites use them through Robot Framework's extended variable syntax. PlatynUI's BareMetal library documents `${el.name}`, `${el.role}`, `${attr.value}` and `${attr.owner()}`, and an element's `children()` to iterate. Through JsonRpcRemote, each of these fails with an `AttributeError`. So does `Should Be Equal    ${attr}    OK`, which locally compares the value of the attribute, and `IF    ${el}`, which locally asks whether the element still exists.

A prototype of both changes against BareMetal with its mock showed that forwarding these operations works with Robot Framework 7.3 to 7.5.1. Robot Framework itself calls `str()` on returned values about 200 times in 23 tests, but `hash()`, `len()` or `iter()` never; so a few operations travel, and the rest stay local.

## What Changes

- **Attributes:** reading an attribute of a remote object, `${el.name}`, asks the server, which reads the attribute of the object and answers with its value. The value travels as a keyword's return value does: as a value, or as a new reference for an object that stays on the server, so `${attr.owner().name}` works at any depth.
- **Methods:** a reference names the public methods of the object's class. Calling one, `${el.parent()}` or `${cart.add_item('apple')}`, asks the server once to call it with the arguments, which travel as keyword arguments do, remote objects included.
- **Operations:** `==`, `!=`, `<`, `<=`, `>`, `>=`, `bool()`, `len()`, `in`, `[]` and calling an object are forwarded to the server. A reference names which of `len()`, `in`, `[]`, iteration and calling its object supports, and the remote object has exactly those, so that Robot Framework and `isinstance` checks see the same kind of object as locally. Two remote objects for the same reference are equal without asking.
- **Iteration:** `iter()` on a remote object asks the server for an iterator, which stays on the server, and each `next()` asks for exactly one item. `FOR ... IN @{el.children()}` works as it does locally, also with an iterator that has side effects.
- **What stays local:** `str()` and `repr()` keep the texts that came with the reference, since Robot Framework calls them often. `hash()` comes with the reference too: the server sends the hash of the object, so that remote objects that the server finds equal also have equal hashes.
- **Failures:** an exception on the server reaches the client with its type and message. An `AttributeError`, a `StopIteration` and a `TypeError` arrive as those types, so that `hasattr()`, iteration and conversions work as locally; any other exception arrives as an error that names its type. A name that starts with `_` is refused on the client without a request, and the server refuses it too.
- **Turning it off:** the server option `--no-object-access`, or `ROBOT_JSONRPC_OBJECT_ACCESS`, refuses all of these requests. A server that offers libraries only through their keywords can turn it off, as it can turn off pickles. It is on by default.
- **Threads:** every one of these requests runs in the server's runner thread, as keywords do.
- **Tests:** unit tests of each request, each operation and each failure on client and server; Robot tests of attributes, methods, operations and iteration, with BareMetal's uses as the model, and of `--no-object-access`.
- **Docs:** the guide Values and types describes what a suite can do with a remote object; the pages Protocol, Server and Library describe the requests, the new fields of a reference, the option and the client's side.

This change builds on `add-remote-object-references` and is applied after it.

Assumptions recorded for review:

- Reading an attribute always asks the server and gets the current value: a live object, such as a UI element, can change between two reads. Nothing is cached.
- A method of the class is called with one request. An attribute that holds a callable that is no method of the class, such as a function stored on the object, costs two: one to read it, one to call the remote object that it is.
- Comparing a remote object with one of another session is not equal, without a request, since the two servers cannot compare their objects.

Out of scope: setting and deleting attributes of remote objects; forwarding arithmetic, context managers, `dir()` or `str()`; awaiting remote coroutines; objects of the client that the server would call back.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `protocol`: adds the requests `robot/get_attribute`, `robot/call_method` and `robot/operation` with their results, and the fields `hash`, `operations` and `methods` of a reference.
- `client`: reading attributes, calling methods and the forwarded operations and iteration of a remote object, its hash and equality, and how failures arrive; replaces the requirement that reading an attribute of a remote object fails.
- `server`: answers the three requests in the runner thread, refuses names that start with `_` and references that the session does not hold, and adds the option `--no-object-access` with `ROBOT_JSONRPC_OBJECT_ACCESS`.

## Impact

- **Code:** the protocol package's `__init__.py` (the three requests and their params) and `values.py` (the new fields of a reference); the client's `RemoteObject` in `src/JsonRpcRemote/__init__.py`; the server's endpoint and runner in `packages/server/src/robot_jsonrpcremote_server/` (`_endpoint.py`, `_runner.py`) and the option in `__main__.py`.
- **Wire format:** three requests and three fields of a reference. A server in another language may leave them out: a client then gets an error for each request, and a reference without `operations` and `methods` gives a remote object with none of them.
- **Docs:** `docs/src/content/docs/guides/values-and-types.mdx` with the example of `add-remote-object-references` extended, `docs/src/content/docs/reference/protocol.mdx`, `docs/src/content/docs/reference/server.mdx`, `docs/src/content/docs/reference/library.mdx` and `docs/src/content/docs/roadmap.mdx`.
- **Users:** suites that use the attributes and methods of the objects that a library returns, as BareMetal's documentation shows, work remotely as locally.
