## ADDED Requirements

### Requirement: The server keeps the objects of a session that travel as references

The server SHALL keep each object that it sends to a client as a reference, by a strong reference of its own, until the client has released every result that carried it or the connection of that session ends. The objects of one session SHALL NOT be reachable from another session.

#### Scenario: An object returned and passed back

- **WHEN** a keyword returns an object that stays on the server, and the client passes the remote object to a keyword that checks whether it got that same object
- **THEN** the keyword gets the same object, not a copy

#### Scenario: An object that only the server holds

- **WHEN** a keyword returns an object that the library does not keep itself, and the suite passes the remote object to another keyword later in the same test
- **THEN** the second keyword gets the object

#### Scenario: An object without weak references

- **WHEN** a keyword returns an object whose class allows no weak references, such as a class with `__slots__` and no `__weakref__`, and that pickle cannot copy
- **THEN** the client gets a reference
- **AND** passing the remote object to a keyword gives that keyword the object

#### Scenario: A GLOBAL library shared by two clients

- **WHEN** a `GLOBAL` library returns the same object to two clients
- **THEN** each client gets a reference that its own session issued, and the end of one session leaves the reference of the other usable

### Requirement: The server drops an object once every result that carried it is released

The server SHALL count, per reference, the results that carried it, once per result, and SHALL drop the object when the client has released as many as it sent. A reference that it sent again while a release was on its way SHALL stay valid. A release of a reference that the session does not hold SHALL be ignored.

#### Scenario: Released once after one result

- **WHEN** the server sent a reference in one result, and the client releases it with the count `1`
- **THEN** the server no longer holds the object

#### Scenario: An object without weak references is released

- **WHEN** the object of a released reference allows no weak references, and nothing else holds it
- **THEN** the server no longer holds it, and Python deletes it

#### Scenario: Sent again while a release is on its way

- **WHEN** the server sent a reference in two results, and the client releases it with the count `1`
- **THEN** the server still holds the object
- **AND** a keyword call with that reference gets the object

#### Scenario: Returned again after it was dropped

- **WHEN** the server dropped an object, and a keyword returns the same object again
- **THEN** the client gets a new reference that works

#### Scenario: An unknown release

- **WHEN** the client releases a reference that the session does not hold
- **THEN** the server ignores it, without an error

### Requirement: A release takes effect after the requests that came before it

The server SHALL apply a `robot/release_references` notification only after the arguments of all keyword calls of the session that arrived before it have been decoded.

#### Scenario: A release behind a call that carries the reference

- **WHEN** a client sends a keyword call whose argument is the reference `X`, and right after it a release of `X` for every result that carried it
- **THEN** the keyword gets the object
- **AND** the server no longer holds the object afterwards

### Requirement: The server drops all objects of a session when its connection ends

When the connection of a session ends, the server SHALL drop every object that the session still holds, in the thread that runs the keywords, before it finalizes the libraries of that connection.

#### Scenario: The connection ends

- **WHEN** the connection of a session that holds objects ends
- **THEN** the server no longer holds them, before the libraries of the connection are finalized

### Requirement: The server uses kept objects only in the thread that runs the keywords

The server SHALL encode and decode the objects that it keeps, apply releases, and drop them only in the thread in which it runs the keywords, so that objects that work only in the thread that made them can stay on the server.

#### Scenario: A thread-bound object

- **WHEN** a keyword returns an object that fails when it is used or deleted in any thread but the one that made it, the suite passes the remote object to another keyword, the client releases it, and later the connection ends with another such object still held
- **THEN** none of these steps fails
- **AND** the object reports no use and no deletion in another thread

### Requirement: `--by-reference` and `ROBOT_JSONRPC_BY_REFERENCE` name classes kept by reference

`--by-reference CLASS` SHALL name a class, by its module and qualified name, whose objects and those of its subclasses the server keeps by reference. It SHALL be repeatable. `ROBOT_JSONRPC_BY_REFERENCE` SHALL set the default, with names separated by commas; the option on the command line SHALL take precedence. A name without a module SHALL be a usage error.

#### Scenario: A class named on the command line

- **WHEN** the server is started with `--by-reference shop.Notebook`, and a keyword returns an object of `shop.Notebook`, which pickle can copy
- **THEN** the client gets a reference, not a pickle

#### Scenario: Several classes

- **WHEN** the server is started with `--by-reference shop.Notebook --by-reference shop.Session`
- **THEN** objects of both classes travel as references

#### Scenario: From the environment

- **WHEN** the server is started with `ROBOT_JSONRPC_BY_REFERENCE=shop.Notebook,shop.Session` and without the option
- **THEN** objects of both classes travel as references

#### Scenario: The command line takes precedence

- **WHEN** the server is started with `ROBOT_JSONRPC_BY_REFERENCE=shop.Notebook` and `--by-reference shop.Session`
- **THEN** objects of `shop.Session` travel as references, and objects of `shop.Notebook` as before

#### Scenario: A name without a module

- **WHEN** the server is started with `--by-reference Notebook`
- **THEN** it ends with a usage error that names `Notebook`
- **AND** it exits with exit code 2, without a traceback

### Requirement: An argument that is a reference reaches the keyword as its object

The server SHALL replace each reference in the arguments of a keyword call with the object that the session keeps for it, before Robot Framework converts the arguments, so that Robot Framework and the library's own converters see the object as for a local library.

#### Scenario: A library with its own converter

- **WHEN** a library has a converter for its argument type `shop.CartRef` that takes a text or a `shop.Cart`, and the client passes a remote object for a `shop.Cart`
- **THEN** the converter gets the original cart, and the keyword gets what the converter returns

### Requirement: An argument that refers to no object of the session is refused

The server SHALL answer a keyword call with the code `-32602`, without running the keyword, when an argument holds a reference that this session does not hold, also one that it has dropped or that another session of the server issued. The message SHALL name the argument and say that the session holds no such object.

#### Scenario: An unknown reference

- **WHEN** a client sends an argument `{"__ref__": "unknown"}`
- **THEN** the response is a JSON-RPC error with the code `-32602` whose message names the argument and says that the session holds no such object
- **AND** the keyword does not run

#### Scenario: A reference from another session

- **WHEN** a client sends a reference that the server issued in another session
- **THEN** the response is a JSON-RPC error with the code `-32602`
- **AND** the keyword does not run

#### Scenario: A reference that was dropped

- **WHEN** a client sends a reference whose object the server dropped after the client released it
- **THEN** the response is a JSON-RPC error with the code `-32602`
- **AND** the keyword does not run

## MODIFIED Requirements

### Requirement: A return value that may not travel fails the call with its reason

When a keyword returns a value that cannot travel to the client under the agreement, the server SHALL answer the call with a JSON-RPC error whose message is a `TypeError` text that names the return value, its type, and that the client reads no pickles or that `--no-pickles` turned them off.

#### Scenario: An object for a client without pickles

- **WHEN** a keyword without a return type returns an object of a class that is no dataclass, enum or named tuple, and that pickle can copy, to a client that reads no pickles
- **THEN** the response is a JSON-RPC error whose message names the return value, the class and that the client reads no pickles

#### Scenario: An object from a server without pickles

- **WHEN** the server was started with `--no-pickles`, and such a keyword returns such an object to a client that reads pickles
- **THEN** the response is a JSON-RPC error whose message names the return value, the class and `--no-pickles`
