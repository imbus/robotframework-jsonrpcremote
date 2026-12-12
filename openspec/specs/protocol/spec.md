# protocol Specification

## Purpose

Defines how the package `robotframework-jsonrpcremote-protocol` states both sides of the Robot protocol, so that clients and servers in Python share one definition of the name and the types of each method.

## Requirements

### Requirement: The protocol package defines the methods of a server

The module `robot_jsonrpcremote_protocol` SHALL export a definition `ServerEndpoint` with one method for each message that a client sends. Each method SHALL carry the name of the message on the wire and the types of its params and its result.

#### Scenario: Requests to the server

- **WHEN** a client calls `initialize`, `import_library`, `run_keyword`, `finalize_library` or `shutdown` through `ServerEndpoint`
- **THEN** the server gets the request `robot/initialize`, `robot/import_library`, `robot/run_keyword`, `robot/finalize_library` or `robot/shutdown`
- **AND** the call returns an `InitializeResult`, `ImportLibraryResult`, `RunKeywordResult`, `FinalizeLibraryResult` or `ShutdownResult`

#### Scenario: Notifications to the server

- **WHEN** a client calls `initialized`, `set_log_level` or `exit` through `ServerEndpoint`
- **THEN** the server gets the notification `robot/initialized`, `robot/set_log_level` or `robot/exit`

### Requirement: The protocol package defines the methods of a client

The module `robot_jsonrpcremote_protocol` SHALL export a definition `ClientEndpoint` with one method for each message that a server sends. Each method SHALL carry the name of the message on the wire and the type of its params.

#### Scenario: Log message to the client

- **WHEN** a server calls `log` through `ClientEndpoint` with a `LogParams`
- **THEN** the client gets the notification `robot/log` with these params

### Requirement: A server in Python can implement the server definition

A server in Python SHALL be able to implement the protocol by deriving from `ServerEndpoint` and attaching an object of that class to its peer. The package SHALL declare its dependency on `jsonrpcpeer`, which provides the definitions' base class.

#### Scenario: The example server implements it

- **WHEN** a client runs a whole session against the example server, from `robot/initialize` to `robot/exit`
- **THEN** the example server answers it through its implementation of `ServerEndpoint`

#### Scenario: The server package implements it

- **WHEN** a client connects to `robot-jsonrpcremote-server`
- **THEN** the object that answers the connection is a `ServerEndpoint`

#### Scenario: A method is missing

- **WHEN** a class derives from `ServerEndpoint` and leaves out `run_keyword`
- **THEN** creating an object of that class raises a `TypeError` that names `run_keyword`

#### Scenario: Installing the package

- **WHEN** `robotframework-jsonrpcremote-protocol` is installed
- **THEN** `jsonrpcpeer` is installed with it

### Requirement: The capabilities state the pickle protocol that a side reads

`ClientCapabilities` and `ServerCapabilities` SHALL have an optional field `pickle_protocol`, the highest pickle protocol that the side reads. A side without it SHALL count as reading no pickles. Pickles SHALL be agreed when both sides state a protocol, with the lower of the two; otherwise no pickles SHALL be agreed.

#### Scenario: Both sides read pickles

- **WHEN** the client states `pickle_protocol` 5 and the server states 4
- **THEN** pickles are agreed with protocol 4

#### Scenario: One side reads no pickles

- **WHEN** the client states `pickle_protocol` 5 and the server states none
- **THEN** no pickles are agreed

### Requirement: Values that JSON holds travel as plain JSON

The protocol package SHALL encode `None`, strings, integers, finite floats and booleans, and lists and dicts with string keys whose items are such values, recursively, as plain JSON, whether or not pickles are agreed. Only values of exactly these types SHALL count. Dicts of further types that the caller names, such as Robot Framework's `DotDict`, SHALL count as dicts. Decoding SHALL give plain JSON back unchanged, and `null` SHALL always be `None`.

#### Scenario: Nested lists and dicts

- **WHEN** `[1, 2.5, {"a": [True, None, "x"]}]` is encoded, with or without pickles
- **THEN** it is the same plain JSON
- **AND** decoding it gives `[1, 2.5, {"a": [True, None, "x"]}]`

#### Scenario: A further dict type

- **WHEN** a `DotDict` with the item `a` set to `1` is encoded, with `DotDict` named as a further dict type
- **THEN** it is the plain JSON object `{"a": 1}`
- **AND** decoding it gives a plain dict

#### Scenario: None for a declared type

- **WHEN** `null` is decoded for the declared type `datetime`
- **THEN** decoding gives `None`

### Requirement: Values of a declared supported type travel in their form

The protocol package SHALL encode an instance of a dataclass, an enum or a named tuple, a value of `datetime`, `date`, `time`, `timedelta`, `Decimal`, `bytes`, `bytearray`, `UUID` or `Path`, and a tuple, set, frozenset, dict with keys other than strings, `OrderedDict`, slice or non-finite float in the form of the protocol when its place declares its type, whether or not pickles are agreed. Decoding by the declared type SHALL build the same value back, also inside lists and dicts.

#### Scenario: A dataclass

- **WHEN** `Point(x=1, y=2)` of the dataclass `mytypes.Point` is encoded for the declared type `mytypes.Point`
- **THEN** it is `{"x": 1, "y": 2}`
- **AND** decoding it by that type gives `Point(x=1, y=2)`

#### Scenario: A named tuple and an enum

- **WHEN** `Pair(1, 2)` of a named tuple and the member `RED` of an enum whose value is `"red"` are encoded for their declared types
- **THEN** they are `[1, 2]` and `"RED"`
- **AND** decoding them by these types gives `Pair(1, 2)` and the member `RED`

#### Scenario: Built-in values without a JSON form

- **WHEN** `(1, 2)`, `{1, 2}`, `frozenset({1})`, `{1: "a"}`, an `OrderedDict` with the item `a` set to `1`, `slice(1, None, 2)`, `float("nan")`, `float("inf")` and `float("-inf")` are encoded for their declared types
- **THEN** they are `[1, 2]`, an array of `1` and `2`, `[1]`, `[[1, "a"]]`, `{"a": 1}`, `[1, null, 2]`, `"NaN"`, `"Infinity"` and `"-Infinity"`
- **AND** decoding them by these types gives the same values, of the same types

#### Scenario: Standard types

- **WHEN** a `datetime` of 2025-12-18 14:30 UTC, a `datetime` of the same time without a time zone, `date(2025, 12, 18)`, `time(14, 30)`, `timedelta(minutes=1, seconds=30.5)`, `Decimal("123.45")`, a `UUID`, `b"\x00\x01"`, `bytearray(b"\x00\x01")` and the Windows path `C:\tmp\x` are encoded for their declared types
- **THEN** they are `"2025-12-18T14:30:00+00:00"`, `"2025-12-18T14:30:00"`, `"2025-12-18"`, `"14:30:00"`, `90.5`, `"123.45"`, the UUID as a string, `"AAE="`, `"AAE="` and `"C:/tmp/x"`
- **AND** decoding them by these types gives the same values, of the same types

#### Scenario: Inside lists and dicts

- **WHEN** `[Point(x=1, y=2)]` is encoded for the declared type `list[mytypes.Point]`
- **THEN** it is `[{"x": 1, "y": 2}]`
- **AND** decoding it by that type gives `[Point(x=1, y=2)]`

#### Scenario: With pickles agreed

- **WHEN** the member `RED` of the enum `mytypes.Color` is encoded for the declared type `mytypes.Color` while pickles are agreed
- **THEN** it is `"RED"`, not a pickle

#### Scenario: A subclass of a supported kind

- **WHEN** a value of a subclass of `float` is encoded for its declared type, the subclass, while pickles are agreed
- **THEN** it is a pickle of the value, as for a value without a declared type

### Requirement: A value that is not of its declared type travels as without one

When a value is not of the type that its place declares, the protocol package SHALL encode it as if its place declared no type. Decoding by a declared type SHALL fail as a typed value that does not fit when the form does not fit that type.

#### Scenario: A text for a declared datetime

- **WHEN** the text `"abc"` is encoded for the declared type `datetime`
- **THEN** it is the plain JSON text `"abc"`

#### Scenario: Decoding it by the declared type

- **WHEN** `"abc"` is decoded for the declared type `datetime`
- **THEN** decoding fails with a `ValueError` whose text names `datetime`

#### Scenario: A list for a declared TypedDict

- **WHEN** `[1, 2]` is encoded for the declared type `mytypes.Plan`, a `TypedDict`
- **THEN** it is the plain JSON array `[1, 2]`, without an error

### Requirement: With pickles, values without a declared type are pickled as a whole

When pickles are agreed, the protocol package SHALL encode a value that is not plain JSON and is not itself a reference, at a place that does not fix its type, as an object with the single key `__pickled__`, whose value is the pickle of the value in hexadecimal, written with the agreed protocol. A value with any such part SHALL be pickled as a whole, with the references among its parts inside the pickle. Decoding SHALL unpickle it, only at the top level of a value.

#### Scenario: A tuple

- **WHEN** `(1, 2)` is encoded without a declared type, with pickles agreed with protocol 4
- **THEN** it is an object with only the key `__pickled__`, holding a pickle of protocol 4
- **AND** decoding it gives `(1, 2)`

#### Scenario: A list that holds a tuple

- **WHEN** `[1, (2, 3)]` is encoded without a declared type, with pickles agreed
- **THEN** the whole list is one pickle

#### Scenario: Subclasses of the JSON types keep their type

- **WHEN** a member of an `IntEnum`, an `OrderedDict` and a subclass of `str` are encoded without a declared type, with pickles agreed, and decoded
- **THEN** each is a pickle
- **AND** decoding gives a value of its own type

#### Scenario: Floats that JSON does not allow

- **WHEN** `float("nan")` is encoded without a declared type, with pickles agreed
- **THEN** it is a pickle, not the text `NaN`

#### Scenario: A value that cannot be pickled

- **WHEN** a lambda is encoded with pickles agreed and without keeping references
- **THEN** encoding fails with an error whose text names the lambda

### Requirement: Without pickles, a typed value without a declared type names it

When no pickles are agreed and the place of a supported value does not fix its type, because no type is declared, the type is `Any`, or it is a union with more than one member other than `None`, the value SHALL name its type in the key `__type__`. A dataclass SHALL carry its fields next to that key; every other value SHALL carry its form in the key `value`. Decoding SHALL build the value by that name, also inside lists and dicts, whether or not pickles are agreed.

#### Scenario: A dataclass without a declared type

- **WHEN** `Point(x=1, y=2)` of `mytypes.Point` is encoded without a declared type and without pickles
- **THEN** it is `{"__type__": "mytypes.Point", "x": 1, "y": 2}`
- **AND** decoding it gives `Point(x=1, y=2)`

#### Scenario: Built-in and standard types without a declared type

- **WHEN** `(1, 2)` is encoded for `Any`, and a `datetime` for `int | datetime`, without pickles
- **THEN** they are `{"__type__": "tuple", "value": [1, 2]}` and `{"__type__": "datetime", "value": "..."}` with the ISO 8601 text of the datetime
- **AND** decoding them gives the tuple and the datetime

#### Scenario: A union with None declares the type

- **WHEN** `Point(x=1, y=2)` is encoded for the declared type `mytypes.Point | None`
- **THEN** it is `{"x": 1, "y": 2}`, without `__type__`

#### Scenario: Inside a list

- **WHEN** `[Point(x=1, y=2), (3, 4)]` is encoded without a declared type and without pickles
- **THEN** it is `[{"__type__": "mytypes.Point", "x": 1, "y": 2}, {"__type__": "tuple", "value": [3, 4]}]`
- **AND** decoding it gives `[Point(x=1, y=2), (3, 4)]`

### Requirement: Typed values are named as in the library definition

The name of a type in `__type__` SHALL be the name that the library definition uses for it: for a class, its module and qualified name, such as `mytypes.Point`; for the built-in and standard types, `tuple`, `set`, `frozenset`, `dict`, `OrderedDict`, `float`, `datetime`, `date`, `time`, `timedelta`, `Decimal`, `bytes`, `bytearray`, `UUID` and `Path`.

#### Scenario: A nested class

- **WHEN** an instance of the dataclass `Inner`, defined inside the class `Outer` of the module `mytypes`, is encoded without a declared type and without pickles
- **THEN** its `__type__` is `mytypes.Outer.Inner`

#### Scenario: A standard type

- **WHEN** a `Decimal` is encoded without a declared type and without pickles
- **THEN** its `__type__` is `Decimal`

### Requirement: Decoding builds only the supported kinds of values

Decoding SHALL import the class that a declared type or `__type__` names and SHALL build from typed JSON only dataclasses, enums, named tuples, the built-in and standard types of the protocol, and classes that define their own form, the kinds that have a form.

#### Scenario: A name of something else

- **WHEN** `{"__type__": "os.path.join", "value": ["a", "b"]}` is decoded
- **THEN** decoding fails with a `ValueError` whose text names `os.path.join`

#### Scenario: A class that is not supported

- **WHEN** `{"__type__": "collections.defaultdict", "value": {}}` is decoded
- **THEN** decoding fails with a `ValueError`

#### Scenario: A class with a form of its own

- **WHEN** `{"__type__": "shapes.Vector", "value": {"dx": 1, "dy": 2}}` is decoded, and `shapes.Vector` defines both methods of the form protocol
- **THEN** decoding gives what `shapes.Vector.__from_json_form__` builds from `{"dx": 1, "dy": 2}`

### Requirement: The markers are unambiguous

A dict that holds the key `__pickled__`, `__type__` or `__ref__` SHALL NOT travel as plain JSON: with pickles agreed, it SHALL be pickled; without, it SHALL travel as a reference where the encoder keeps references, and otherwise encoding SHALL fail as for any other value that may not travel. So an object with one of these keys on the wire SHALL always be a pickle, a typed value or a reference.

#### Scenario: A dict with the key of a typed value

- **WHEN** `{"__type__": "x"}` is encoded with pickles agreed, and decoded
- **THEN** it is a pickle
- **AND** decoding gives `{"__type__": "x"}`

#### Scenario: A dict with the key of a reference

- **WHEN** `{"__ref__": "x"}` is encoded with pickles agreed, and decoded
- **THEN** it is a pickle
- **AND** decoding gives `{"__ref__": "x"}`

#### Scenario: Without pickles

- **WHEN** `{"__pickled__": "x"}` is encoded without pickles and without keeping references
- **THEN** encoding fails with a `TypeError`

#### Scenario: Without pickles, on the server

- **WHEN** `{"__pickled__": "x"}` is encoded without pickles and with references kept
- **THEN** it is a reference

### Requirement: A value that may not travel fails with a TypeError

When no pickles are agreed, encoding a value that is neither plain JSON nor typed JSON, and that does not travel as a reference, SHALL fail with a `TypeError` that names the type of the value. Decoding an object with the key `__pickled__` SHALL fail with a `TypeError` and SHALL NOT unpickle it.

#### Scenario: An object of an unsupported class

- **WHEN** an object of a class that is no dataclass, enum or named tuple is encoded without pickles and without keeping references
- **THEN** encoding fails with a `TypeError` that names the class

#### Scenario: Other subclasses of the JSON types

- **WHEN** a value of a subclass of `str` or a `defaultdict` is encoded without a declared type, without pickles and without keeping references
- **THEN** encoding fails with a `TypeError` that names its type

#### Scenario: An object that pickle cannot copy, without keeping references

- **WHEN** an object that holds a `threading.Lock` is encoded without pickles and without keeping references
- **THEN** encoding fails with a `TypeError` that names its class

#### Scenario: A pickle without the agreement

- **WHEN** an object with the key `__pickled__` is decoded without pickles
- **THEN** decoding fails with a `TypeError`
- **AND** the pickle is not unpickled

### Requirement: A typed value that does not fit fails with a ValueError

Decoding a typed value SHALL fail with a `ValueError` when its form does not fit its type, when its class cannot be imported, or when its name is none of the supported kinds. The text SHALL name the type and give the reason, so that client and server can word it as Robot Framework words a failed conversion.

#### Scenario: A missing field

- **WHEN** `{"x": 1}` is decoded for the declared type `mytypes.Point`, whose field `y` has no default
- **THEN** decoding fails with a `ValueError` whose text names `mytypes.Point` and the field `y`

#### Scenario: A class that is not installed

- **WHEN** `{"__type__": "notinstalled.Point", "x": 1}` is decoded and no module `notinstalled` is installed
- **THEN** decoding fails with a `ValueError` whose text names `notinstalled.Point` and that the module cannot be imported

### Requirement: A server in Node.js can serve the protocol with a JSON-RPC library

The repository SHALL contain an example server in Node.js, in TypeScript that Node.js runs directly, built on the JSON-RPC library `vscode-jsonrpc`. It SHALL serve a whole session over TCP, over stdio and over a pipe, SHALL read no pickles, and SHALL answer a call before the handshake and an unknown keyword with the error codes of the reference server.

#### Scenario: A whole session over TCP

- **WHEN** the example server listens on `127.0.0.1:8271`, and a suite imports its library with `tcp://127.0.0.1:8271`
- **THEN** the keywords run and return their results, and the session ends with `robot/shutdown` and `robot/exit`

#### Scenario: Started by the client over a pipe

- **WHEN** a suite imports the library with a `pipe:` URI whose command starts the example server with `node`
- **THEN** the server connects to the address of its `--pipe=` argument, and the keywords run

#### Scenario: Started by the client over stdio

- **WHEN** a suite imports the library with a `stdio:` URI whose command starts the example server with `--stdio`
- **THEN** the keywords run over the stdin and stdout of the server

#### Scenario: A log message while a keyword runs

- **WHEN** a keyword of the example server sends a log message before it returns
- **THEN** the message is in the Robot Framework log of that keyword call

#### Scenario: A list as an argument

- **WHEN** a keyword whose argument the example declares as `list[int]` is called with the list `[1, 2, 39]`
- **THEN** the server gets the list as plain JSON, and the keyword returns `42`

#### Scenario: A keyword that fails

- **WHEN** a keyword of the example server fails
- **THEN** the call fails with the message of the server, and the next keyword call works

#### Scenario: No pickles

- **WHEN** a client sends `robot/initialize` to the example server
- **THEN** the capabilities in the answer state no `pickle_protocol`

#### Scenario: A call before the handshake

- **WHEN** a client imports a library or calls a keyword before `robot/initialized`
- **THEN** the server answers with the error code `-32000`

#### Scenario: A keyword that the library does not have

- **WHEN** a client calls a keyword that the library of the example server does not have
- **THEN** the server answers with the error code `-32001`

### Requirement: A reference is an object with the key `__ref__`

A reference SHALL be a JSON object with the key `__ref__`, whose value is the text that the server issued for one object. A reference that the server sends SHALL also carry `type`, the name of the object's class as the library definition names classes, and `repr`, a text that describes the object, the text of its `repr()` where that works. A reference that a client sends SHALL need only `__ref__`; the server SHALL ignore other keys.

#### Scenario: A reference from the server

- **WHEN** the server sends a reference to an object of the class `shop.Cart`, whose `repr()` is `<Cart with 2 items>`
- **THEN** it is `{"__ref__": "<text>", "type": "shop.Cart", "repr": "<Cart with 2 items>"}`, with the text that the server issued for the object

#### Scenario: A reference to the server

- **WHEN** a client sends `{"__ref__": "<text>"}` with a text that the server issued in the session
- **THEN** the server reads it as the reference to that object

#### Scenario: A repr that fails

- **WHEN** the server sends a reference to an object of `shop.Cart` whose `repr()` raises an exception
- **THEN** its `repr` is a text that names `shop.Cart`, and the reference is sent

### Requirement: Without pickles, objects without a form travel as references

When the encoder keeps references, as the server's does, and no pickles are agreed, an object that is no plain JSON value and of no kind that has a form SHALL travel as a reference instead of failing.

#### Scenario: An object that pickle could copy

- **WHEN** an object of a plain class whose attributes pickle can copy is encoded without a declared type, without pickles and with references kept
- **THEN** it is a reference, not a `TypeError`

#### Scenario: An object that holds a lock

- **WHEN** an object of a class that holds a `threading.Lock` is encoded without pickles and with references kept
- **THEN** it is a reference

#### Scenario: Without keeping references

- **WHEN** an object of a plain class is encoded without pickles and without keeping references, as the client encodes its arguments
- **THEN** encoding fails with a `TypeError` that names the class, as before

### Requirement: With pickles, objects that pickle cannot copy travel as references

When the encoder keeps references and pickles are agreed, an object of no kind that has a form SHALL travel as a reference when its reduction for pickling raises an error, or when its class does not define its own pickling and pickle cannot copy it on its own. Every other such object SHALL travel inside a pickle.

#### Scenario: An object that holds a lock

- **WHEN** an object of a plain class that holds a `threading.Lock` is encoded without a declared type, with pickles agreed and references kept
- **THEN** it is a reference, not a pickle, and the lock is not taken out of it

#### Scenario: An object of an extension type without pickle support

- **WHEN** an object whose class comes from an extension module and supports no pickling is encoded for its declared class, with pickles agreed and references kept
- **THEN** it is a reference

#### Scenario: A lambda

- **WHEN** a lambda is encoded with pickles agreed and references kept
- **THEN** it is a reference

#### Scenario: An object that pickle can copy

- **WHEN** an object of a plain class whose attributes pickle can copy is encoded without a declared type, with pickles agreed and references kept
- **THEN** it is a pickle

#### Scenario: Without keeping references

- **WHEN** an object that holds a `threading.Lock` is encoded with pickles agreed and without keeping references
- **THEN** encoding fails with an error from pickle, as before

### Requirement: An object whose class defines its own pickling is taken apart

When the encoder keeps references and pickles are agreed, an object whose class defines its own pickling — `__reduce__`, `__reduce_ex__`, `__getstate__`, `__getnewargs__` or `__getnewargs_ex__` other than those of `object`, or an entry in `copyreg.dispatch_table` — and whose reduction does not raise SHALL be pickled as its class defines it, with each of its parts that pickle cannot copy as a reference.

#### Scenario: A value that holds a handle

- **WHEN** an object of a class whose `__reduce__` gives its name and a `Cart` that holds a lock is encoded with pickles agreed and references kept, and decoded on the client
- **THEN** it is one pickle, in which the `Cart` is a persistent ID
- **AND** decoding gives an object of the class with its name and a remote object for the `Cart`

#### Scenario: A class whose own pickling refuses

- **WHEN** an object whose class defines `__getstate__` that raises `TypeError` is encoded with pickles agreed and references kept
- **THEN** it is a reference

### Requirement: A reference takes the place of a part of a value

A reference SHALL take the place of the object it stands for in any value: as an item of a list, dict, tuple, set or frozenset, as a value of a dict with keys other than strings, as a field of a dataclass or named tuple, and inside a pickle. The value around it SHALL travel as it would without references.

#### Scenario: In a list without pickles

- **WHEN** `[cart, 1]` is encoded, where `cart` is an object that pickle cannot copy, without pickles and with references kept
- **THEN** it is the JSON array of the reference to `cart` and `1`

#### Scenario: In a list with pickles

- **WHEN** `[cart, 1]` is encoded with pickles agreed and references kept, and decoded on the client
- **THEN** decoding gives a list of a remote object for `cart` and `1`

#### Scenario: In a tuple without pickles

- **WHEN** `(cart, 1)` is encoded without a declared type, without pickles and with references kept
- **THEN** it is `{"__type__": "tuple", "value": [<reference to cart>, 1]}`

#### Scenario: In a field of a dataclass

- **WHEN** `Holder(item=cart)` of the dataclass `shop.Holder` is encoded for its declared type, with references kept
- **THEN** it is `{"item": <reference to cart>}`

### Requirement: Inside a pickle, a reference travels as a persistent ID

When a value that holds an object that travels as a reference is pickled, the object SHALL be written as a persistent ID of pickle, whose value is the reference object as a Python dict. Unpickling SHALL turn each such persistent ID into what the reference stands for on that side.

#### Scenario: A tuple with pickles

- **WHEN** `(cart, Point(x=1, y=2))` is encoded without a declared type, with pickles agreed and references kept
- **THEN** it is one pickle, in which `cart` is a persistent ID with the reference to it
- **AND** decoding it on the server gives a tuple of the same `cart` and `Point(x=1, y=2)`

### Requirement: The same object gets the same reference while it is kept

The encoder SHALL send the same reference for the same object, by identity, each time it encodes it while it keeps the object, and SHALL never issue that text for another object in that session, also after it has released the object.

#### Scenario: The same object twice

- **WHEN** a value `[cart, cart]` is encoded with references kept, with or without pickles
- **THEN** both items carry the same reference text

#### Scenario: Two equal objects

- **WHEN** two different objects of a class that pickle cannot copy are encoded, which compare as equal
- **THEN** they get different references

#### Scenario: The same object after it was released

- **WHEN** the server released `cart`, and a later result holds `cart` again
- **THEN** it carries a text that the session has not issued before

### Requirement: Decoding a reference gives what it stands for

Decoding SHALL turn a reference into what it stands for on the decoding side, before any declared type applies, also inside lists, dicts, typed values and pickles: on the server, the object it was issued for; on the client, a remote object. A reference that the decoding side cannot resolve SHALL fail decoding with a `ValueError` whose text says that the session holds no such object.

#### Scenario: A reference for a declared type

- **WHEN** a reference is decoded on the server for the declared type `shop.Cart | None`
- **THEN** decoding gives the object it was issued for, unchanged

#### Scenario: A reference that the session did not issue

- **WHEN** `{"__ref__": "unknown"}` is decoded on the server, and the session issued no such text
- **THEN** decoding fails with a `ValueError` whose text says that the session holds no such object

### Requirement: The client releases references with `robot/release_references`

The protocol SHALL have the notification `robot/release_references` from the client to the server. Its params SHALL hold `references`, a list of objects with `ref`, the text of a reference, and `count`, the number of results in which the client got that reference since it last released it. A result SHALL count once for a reference, however often the reference occurs in it. A server that sends references SHALL accept the notification.

#### Scenario: A reference that two results carried

- **WHEN** the client got the reference `X` in the results of two keyword calls, and releases it
- **THEN** it sends `robot/release_references` with `{"references": [{"ref": "X", "count": 2}]}`

#### Scenario: A reference that occurs twice in one result

- **WHEN** one result holds the reference `X` twice, and the client releases it
- **THEN** the count for `X` is `1`

### Requirement: A class can define its own form

A class that defines `__json_form__(self)` and the class method `__from_json_form__(cls, form)` SHALL count among the kinds that have a form. Its value SHALL travel as the form that `__json_form__` gives where its place declares its type; where it declares none, as `{"__type__": <name>, "value": <form>}` without pickles and inside a pickle with pickles. Decoding SHALL build it with `__from_json_form__`.

#### Scenario: A declared type

- **WHEN** an object of `shapes.Vector`, whose `__json_form__` gives `{"dx": 1, "dy": 2}`, is encoded for the declared type `shapes.Vector`
- **THEN** it is `{"dx": 1, "dy": 2}`
- **AND** decoding it by that type gives `shapes.Vector.__from_json_form__({"dx": 1, "dy": 2})`

#### Scenario: No declared type, without pickles

- **WHEN** that object is encoded without a declared type and without pickles
- **THEN** it is `{"__type__": "shapes.Vector", "value": {"dx": 1, "dy": 2}}`
- **AND** decoding it gives an equal `shapes.Vector`

#### Scenario: No declared type, with pickles

- **WHEN** that object is encoded without a declared type, with pickles agreed
- **THEN** it is a pickle, as other typed values are

#### Scenario: A form that is a scalar

- **WHEN** an object whose `__json_form__` gives the text `"control"` is encoded without a declared type and without pickles
- **THEN** it is `{"__type__": "<its class>", "value": "control"}`

### Requirement: A form that the receiver would misread names its class

A form that is `null`, a typed value or a reference SHALL travel as `{"__type__": <name>, "value": <form>}` also where the place declares the type, since the receiver reads `null`, `__type__` and `__ref__` before a declared type.

#### Scenario: A form that is a typed value, for a declared type

- **WHEN** an object of `shapes.Span`, whose `__json_form__` gives the tuple `(1, 2)`, is encoded for the declared type `shapes.Span` without pickles
- **THEN** it is `{"__type__": "shapes.Span", "value": {"__type__": "tuple", "value": [1, 2]}}`
- **AND** decoding it by that type gives what `shapes.Span.__from_json_form__` builds from `(1, 2)`

#### Scenario: A form that is null, for a declared type

- **WHEN** an object whose `__json_form__` gives `None` is encoded for its declared type
- **THEN** it is `{"__type__": <its class>, "value": null}`, and decoding it gives an object of the class, not `None`

### Requirement: An object that pickle cannot copy travels in its form

When pickles are agreed, an object of a class with a form of its own that pickle cannot copy SHALL travel in its form: as `{"__type__": <name>, "value": <form>}` where it is a value of its own, and inside a pickle as a call of `__from_json_form__` with its form.

#### Scenario: Alone and inside a tuple

- **WHEN** an object of a class with both methods, whose own pickling raises an error, is encoded without a declared type with pickles agreed, alone and inside a tuple
- **THEN** alone it is `{"__type__": <its class>, "value": <form>}`
- **AND** the tuple is a pickle, which unpickles to a tuple with the object built by `__from_json_form__`

### Requirement: The parts of a form travel as values

The value format SHALL encode the parts of a form, the items of its arrays and the values of its objects, like the fields of a dataclass without declared types, and SHALL decode them the same way before it passes the form to `__from_json_form__`.

#### Scenario: A typed value as a part

- **WHEN** an object whose form is `{"at": <a value of shapes.Vector>, "label": "a"}` is encoded without pickles
- **THEN** the part `at` is the typed value of the `shapes.Vector`
- **AND** `__from_json_form__` gets a `shapes.Vector` for `at`

#### Scenario: A reference as a part

- **WHEN** the server encodes, without pickles, an object whose form holds an object that stays on the server
- **THEN** that part is a reference
- **AND** on the client, `__from_json_form__` gets a remote object for it

### Requirement: A class needs both methods to have a form

A class that defines only one of `__json_form__` and `__from_json_form__` SHALL have no form of its own and SHALL travel as before.

#### Scenario: Only a form, no way back

- **WHEN** an object whose class defines `__json_form__` but not `__from_json_form__` is encoded without pickles and without keeping references
- **THEN** encoding fails with a `TypeError` that names its class, as for any class without a form

### Requirement: A form that cannot be made fails with a TypeError that names the class

When `__json_form__` raises an exception, encoding SHALL fail with a `TypeError` whose text names the class and the exception.

#### Scenario: A form that cannot be made

- **WHEN** a value whose `__json_form__` raises `RuntimeError("the vector is broken")` is encoded
- **THEN** encoding fails with a `TypeError` that names the class and `RuntimeError: the vector is broken`

### Requirement: A form that the class refuses does not fit

When `__from_json_form__` raises an exception, decoding SHALL fail with a `ValueError` whose text names the type and gives the exception's message as the reason, so that client and server word it as Robot Framework words a failed conversion.

#### Scenario: A form with a missing part

- **WHEN** `{"dx": 1}` is decoded for the declared type `shapes.Vector`, whose `__from_json_form__` raises `KeyError: 'dy'`
- **THEN** decoding fails with a `ValueError` whose text names `shapes.Vector` and `dy`

### Requirement: Decoding in Python gives the declared type, checked

`ValueFormat.decode` of the protocol package SHALL give a value of the declared type: to type checkers through its signature, and at run time by checking the decoded value against the declared type. A value of another type SHALL fail decoding with a `ValueError` whose text names the declared type and the type of the value.

#### Scenario: A value of another type

- **WHEN** `"x"` is decoded for the declared type `int`
- **THEN** decoding fails with a `ValueError` whose text names `int` and `str`

#### Scenario: A reference to an object of another type

- **WHEN** a reference to a `shop.Cart` is decoded on the server for the declared type `shop.Holder`
- **THEN** decoding fails with a `ValueError` whose text names `shop.Holder` and `shop.Cart`

#### Scenario: What a type checker sees

- **WHEN** a type checker reads `decode(data, list[Point] | None)`
- **THEN** it takes the result to be of the type `list[Point] | None`

### Requirement: Client and server decode unchecked

With `check=False`, `ValueFormat.decode` SHALL give the value as it built it, and type checkers SHALL take it to be an `object`. Client and server SHALL decode so, since Robot Framework converts what decoding leaves.

#### Scenario: Unchecked

- **WHEN** `"x"` is decoded for the declared type `int` with `check=False`
- **THEN** decoding gives `"x"`

#### Scenario: A reference, unchecked

- **WHEN** a reference to a `shop.Cart` is decoded on the server for the declared type `shop.Holder` with `check=False`
- **THEN** decoding gives the cart

### Requirement: A type that cannot be checked at run time takes any value

A part of the declared type that cannot be checked at run time, such as a type variable, a `TypedDict` or a protocol that is not `runtime_checkable`, SHALL take any value in the check of `decode`.

#### Scenario: A TypedDict

- **WHEN** `{"title": "x"}` is decoded for a `TypedDict` with the key `title`
- **THEN** decoding gives `{"title": "x"}`

### Requirement: A reference names the hash, the operations and the methods of its object

A reference that the server sends SHALL also carry `hash`, the hash of the object or `null` if it has none, `operations`, the ones of `len`, `contains`, `getitem`, `iter`, `next` and `call` that the object's class supports, and `methods`, the names of the public methods of the class, those that do not start with `_`. A reference without one of these fields, or with one of another type, SHALL count as one with `null` or an empty list.

#### Scenario: A cart

- **WHEN** the server sends a reference to an object of `shop.Cart`, whose class defines `__len__`, `__iter__` and the methods `add_item` and `_check`, and whose hash is `42`
- **THEN** the reference carries `"hash": 42`, `"operations": ["iter", "len"]` and `"methods": ["add_item"]`

#### Scenario: An object without a hash

- **WHEN** the server sends a reference to an object whose class sets `__hash__` to `None`
- **THEN** the reference carries `"hash": null`

#### Scenario: An iterator

- **WHEN** the server sends a reference to a generator
- **THEN** its `operations` hold `iter` and `next`

### Requirement: The methods of a reference are what can be called on the class

The `methods` of a reference SHALL name the routines of the class that can be called, and its class methods. A property, a getter of an extension type and any other descriptor without `__set__` that cannot be called, such as a cached property, SHALL NOT be among them, so that the client reads its value as an attribute.

#### Scenario: A cached property

- **WHEN** the class of the object has a cached property `size`, a descriptor without `__set__`
- **THEN** `size` is not among its `methods`

### Requirement: `robot/get_attribute` reads an attribute of an object

The protocol SHALL have the request `robot/get_attribute` with the params `ref`, a reference text, and `name`. Its result SHALL have the form of the result of `robot/run_keyword`: `result` with the value of the attribute, or `error` with the message and the type of the exception that reading it raised.

#### Scenario: An attribute

- **WHEN** a client sends `robot/get_attribute` with the reference of a cart and the name `name`
- **THEN** the result holds the value of the cart's attribute `name`

#### Scenario: An attribute that the object does not have

- **WHEN** a client sends `robot/get_attribute` with a name that the object does not have
- **THEN** the result holds an `error` with the type `AttributeError`

### Requirement: `robot/call_method` calls a method of an object

The protocol SHALL have the request `robot/call_method` with the params `ref`, `name`, `args` and `kwargs`, whose values are encoded as the arguments of a keyword call. Its result SHALL have the form of the result of `robot/run_keyword`, with the return value of the method or the exception that it raised.

#### Scenario: A method with an argument

- **WHEN** a client sends `robot/call_method` with the reference of a cart, the name `add_item` and the argument `"apple"`
- **THEN** the server calls the cart's method `add_item` with `"apple"`, and the result holds what it returned

### Requirement: `robot/operation` applies an operation to an object

The protocol SHALL have the request `robot/operation` with the params `ref`, `operation`, `args` and `kwargs`. `operation` SHALL be one of `eq`, `ne`, `lt`, `le`, `gt`, `ge`, `bool`, `len`, `contains`, `getitem`, `iter`, `next` and `call`; `args` holds the other operands and `kwargs` the named arguments of `call`, encoded as keyword arguments. Its result SHALL have the form of the result of `robot/run_keyword`. The end of an iterator SHALL be an `error` with the type `StopIteration`.

#### Scenario: A comparison

- **WHEN** a client sends `robot/operation` with the reference of an attribute, `eq` and the argument `"OK"`
- **THEN** the result holds what `==` on the server gave

#### Scenario: The next item

- **WHEN** a client sends `robot/operation` with the reference of an iterator and `next`
- **THEN** the result holds exactly one item, as a value or a reference

#### Scenario: The end of an iterator

- **WHEN** a client sends `next` for an iterator that has no items left
- **THEN** the result holds an `error` with the type `StopIteration`

#### Scenario: A call with a named argument

- **WHEN** a client sends `robot/operation` with the reference of a callable object, `call`, the argument `"Ada"` and the named argument `greeting` set to `"Hi"`
- **THEN** the server calls the object with them, and the result holds what it returned

### Requirement: The error of an object request names a built-in type that Python relies on

The `error` of the result of an object request SHALL carry the name of the class of the exception in `type`, its text in `message` and its traceback in `traceback`. For an exception of a subclass of one of `AttributeError`, `IndexError`, `KeyError`, `StopIteration` and `TypeError`, `type` SHALL be that built-in type, and `message` SHALL start with the name of the subclass.

#### Scenario: A subclass of AttributeError

- **WHEN** reading an attribute raises `MissingItemError("the shelf has no missing")`, a subclass of `AttributeError`
- **THEN** the result holds an `error` with the type `AttributeError` and the message `MissingItemError: the shelf has no missing`

### Requirement: Results of object requests travel as keyword results

The value in the result of `robot/get_attribute`, `robot/call_method` and `robot/operation` SHALL be encoded as the return value of a keyword without a declared type, references included. Each such result SHALL count once for each reference in it, as a keyword's result does.

#### Scenario: An object as the result

- **WHEN** reading an attribute gives an object that pickle cannot copy
- **THEN** the result holds a reference to it, which the client releases as any other

#### Scenario: An iterator that pickle copies

- **WHEN** pickles are agreed, and `iter` gives the iterator of a list
- **THEN** the result holds the iterator as a pickle, with its items

### Requirement: A path in a pickle is a path of the receiver's system

In a pickle of the protocol package, a value of `pathlib.PosixPath` or `pathlib.WindowsPath` SHALL be `pathlib.Path` of its form with `/`, so that the receiver builds the path of its own system, since each of these classes exists only on its own operating system.

#### Scenario: From Windows to Linux

- **WHEN** a client on Windows sends `Path("tmp/x")` to a server on Linux, as a pickle
- **THEN** the server gets `PosixPath("tmp/x")`, and the call does not fail

### Requirement: A TypedDict declares the type of the value of each of its keys

When a place declares a `TypedDict` and the value is a dict, the protocol package SHALL encode it as a JSON object, and the value of each key as for the type that the `TypedDict` declares for that key, whether or not pickles are agreed. Decoding by the `TypedDict` SHALL build the value of each key by its declared type and give a dict. The type of a key SHALL count without `Required`, `NotRequired`, `ReadOnly` and `Annotated`.

#### Scenario: A datetime and a dataclass in a TypedDict

- **WHEN** `{"when": datetime(2025, 12, 18, 14, 30, tzinfo=UTC), "point": Point(x=1, y=2)}` is encoded for the declared type `mytypes.Plan`, a `TypedDict` with the key `when` of the type `datetime` and the key `point` of the type `mytypes.Point`, with or without pickles
- **THEN** it is `{"when": "2025-12-18T14:30:00+00:00", "point": {"x": 1, "y": 2}}`
- **AND** decoding it by that type gives a dict whose `when` is that `datetime` and whose `point` is `Point(x=1, y=2)`

#### Scenario: Inside a union with None and inside a list

- **WHEN** that value is encoded for the declared types `mytypes.Plan | None` and, as the item of a list, `list[mytypes.Plan]`
- **THEN** it has the same form, alone and as the item of the array
- **AND** decoding by these types builds it back

#### Scenario: A key with markers

- **WHEN** `{"limit": Decimal("1.5")}` is encoded for a `TypedDict` of `typing_extensions` whose key `limit` has the type `NotRequired[ReadOnly[Decimal]]`
- **THEN** it is `{"limit": "1.5"}`
- **AND** decoding it by that type gives `{"limit": Decimal("1.5")}`

### Requirement: A key that a TypedDict does not name travels as without a declared type

The value of a key that the declared `TypedDict` does not name, and the value of each key of a `TypedDict` whose types cannot be resolved, SHALL travel as if its place declared no type.

#### Scenario: A further key

- **WHEN** `{"point": Point(x=1, y=2), "extra": (1, 2)}` is encoded for the declared type `mytypes.Plan` without pickles
- **THEN** `point` is `{"x": 1, "y": 2}` and `extra` is `{"__type__": "tuple", "value": [1, 2]}`

#### Scenario: Types that cannot be resolved

- **WHEN** `{"when": datetime(2025, 12, 18)}` is encoded without pickles for a `TypedDict` whose key `when` refers to a name that does not exist
- **THEN** `when` names its type in the key `__type__`, as without a declared type

### Requirement: An abstract container declares the type of its items

When a place declares an abstract container that `list` belongs to, such as `Sequence[X]`, `Iterable[X]` or `Collection[X]`, a list SHALL travel with its items in the form of `X`, and decoding SHALL build a list of them. For one that `dict` belongs to, such as `Mapping[str, X]`, a dict with text keys SHALL travel with its values in the form of `X`, and decoding SHALL build a dict. Any other value SHALL travel as without a declared type.

#### Scenario: A sequence of points

- **WHEN** `[Point(x=1, y=2)]` is encoded for the declared type `Sequence[mytypes.Point]`, with or without pickles
- **THEN** it is `[{"x": 1, "y": 2}]`
- **AND** decoding it by that type gives the list `[Point(x=1, y=2)]`

#### Scenario: A mapping of members

- **WHEN** `{"a": Color.RED}` is encoded for the declared type `Mapping[str, mytypes.Color] | None`
- **THEN** it is `{"a": "RED"}`
- **AND** decoding it by that type gives the dict `{"a": Color.RED}`

#### Scenario: A tuple for a sequence

- **WHEN** `(Point(x=1, y=2),)` is encoded for the declared type `Sequence[mytypes.Point]` without pickles
- **THEN** it is `{"__type__": "tuple", "value": [{"__type__": "mytypes.Point", "x": 1, "y": 2}]}`
- **AND** decoding it by that type gives the tuple

### Requirement: A protocol declares no type of a value

When a place declares a protocol class, the protocol package SHALL encode and decode the value as if its place declared no type, also a dict or a list, and also when the protocol names `__json_form__` and `__from_json_form__`.

#### Scenario: A dict for a protocol

- **WHEN** `{"a": 1}` and `[1]` are encoded for a protocol that is not `runtime_checkable`, and for one that is `runtime_checkable` with a data member
- **THEN** they are `{"a": 1}` and `[1]`, without an error

#### Scenario: A protocol that names the methods of a form

- **WHEN** `[3, 4]` is decoded for a protocol that names `__json_form__` and `__from_json_form__`
- **THEN** decoding gives `[3, 4]`

### Requirement: A flag travels as the names of its members

A value of an `enum.Flag` SHALL travel as the name of its member where it is a member, and otherwise as the names of the members that it holds joined by `|`, followed by the bits that no member names as one decimal number, or as `""` where it holds no bits. Decoding SHALL build the value back from such a text, with a declared type and in the key `value` with `__type__`.

#### Scenario: Members joined

- **WHEN** `Perm.R | Perm.X` of a flag with the members `R = 4`, `W = 2`, `X = 1` and `RW = 6` is encoded for its declared type
- **THEN** it is `"R|X"`
- **AND** decoding it by that type gives `Perm.R | Perm.X`

#### Scenario: A named combination

- **WHEN** `Perm.R | Perm.W` is encoded for its declared type
- **THEN** it is `"RW"`, the name of the member that it is

#### Scenario: Unknown bits

- **WHEN** `IPerm(9)` of an `IntFlag` with the members `R = 4`, `W = 2` and `X = 1` is encoded for its declared type
- **THEN** it is `"X|8"`
- **AND** decoding it by that type gives `IPerm(9)`

#### Scenario: The empty flag

- **WHEN** `Perm(0)` is encoded for its declared type, and without a declared type and without pickles
- **THEN** it is `""` and `{"__type__": "mytypes.Perm", "value": ""}`
- **AND** decoding them gives `Perm(0)`

#### Scenario: A name that is no member

- **WHEN** `"R|Q"` is decoded for the declared type `mytypes.Perm`
- **THEN** decoding fails with a `ValueError` whose text names `mytypes.Perm` and `Q`

### Requirement: Pure paths travel as a text with slashes

The protocol package SHALL encode a value whose class is `PurePosixPath` or `PureWindowsPath` as a text with `/` as the separator where its place declares its class or `PurePath`, and, without a declared type and without pickles, that text in the key `value` with its class in `__type__`. Decoding SHALL build the class that the type names, for `PurePath` the pure path of the receiver's system.

#### Scenario: A declared pure path

- **WHEN** `PurePosixPath("tmp/x")` is encoded for the declared type `PurePath`, with or without pickles
- **THEN** it is `"tmp/x"`
- **AND** decoding it by that type gives `PurePath("tmp/x")` of the receiver's system

#### Scenario: A Windows path

- **WHEN** `PureWindowsPath(r"C:\tmp\x")` is encoded for the declared type `PureWindowsPath`
- **THEN** it is `"C:/tmp/x"`
- **AND** decoding it by that type gives `PureWindowsPath(r"C:\tmp\x")`, also on Linux

#### Scenario: Without a declared type

- **WHEN** `PurePosixPath("tmp/x")` is encoded without a declared type and without pickles
- **THEN** it is `{"__type__": "pathlib.PurePosixPath", "value": "tmp/x"}`
- **AND** decoding it gives `PurePosixPath("tmp/x")`

### Requirement: A datetime with a ZoneInfo names its time zone

A `datetime` whose time zone is a `zoneinfo.ZoneInfo` SHALL travel as its ISO 8601 text with the offset, followed by the key of the zone in brackets, as RFC 9557 writes it. Decoding SHALL build a `datetime` at the same instant in that zone, with its `fold`. Where the receiver has no zone of that key, it SHALL keep the fixed offset. A `datetime` with any other time zone SHALL keep its form.

#### Scenario: A time zone that the receiver knows

- **WHEN** `datetime(2025, 1, 1, 12, tzinfo=ZoneInfo("Europe/Berlin"))` is encoded for its declared type, and without a declared type and without pickles
- **THEN** it is `"2025-01-01T12:00:00+01:00[Europe/Berlin]"`, and `{"__type__": "datetime", "value": "2025-01-01T12:00:00+01:00[Europe/Berlin]"}`
- **AND** decoding them gives that `datetime`, whose time zone is `ZoneInfo("Europe/Berlin")`

#### Scenario: The repeated hour

- **WHEN** `datetime(2025, 10, 26, 2, 30, fold=1, tzinfo=ZoneInfo("Europe/Berlin"))` is encoded and decoded by its declared type
- **THEN** the decoded `datetime` has `fold=1` and the offset `+01:00`

#### Scenario: A time zone that the receiver does not know

- **WHEN** `"2025-01-01T12:00:00+01:00[Nowhere/Nothing]"` is decoded for the declared type `datetime`
- **THEN** decoding gives `datetime(2025, 1, 1, 12)` with the fixed offset `+01:00`

### Requirement: The capabilities state whether a server's sessions share one execution

`ServerCapabilities` SHALL have an optional boolean field `shared_execution`. A server states it as `true` when it runs the sessions of several clients in one Robot Framework execution, so that the instance of a `GLOBAL` library and the state of a library module outlive a session. A server without it, or with `false`, SHALL count as running each session apart.

#### Scenario: A server that shares one execution

- **WHEN** a server answers `initialize` with `shared_execution` as `true`
- **THEN** the result reads with `shared_execution` as `True`

#### Scenario: A server without the field

- **WHEN** a server answers `initialize` with capabilities that have no `shared_execution`
- **THEN** the result reads with `shared_execution` as `None`, which counts as running each session apart

### Requirement: The client reports a scope's start with `robot/start_scope`

The protocol SHALL define the request `robot/start_scope` from the client to the server, for the start of a suite, test or user keyword of the client's run. Its params SHALL have `kind`, one of `suite`, `test` and `keyword`, `id`, the id of its result in Robot Framework, and `name`, and optionally `full_name`, `doc`, `tags`, `source` and `lineno`; a keyword SHALL also have `args` and `assign`, as written, `owner`, and `type`, one of `KEYWORD`, `SETUP` and `TEARDOWN`. The result SHALL be empty.

#### Scenario: A test starts

- **WHEN** the client reports the start of the test `Valid Login` of the suite `Shop`, with the tag `smoke`
- **THEN** the request is `robot/start_scope` with `kind` `test`, `id` `s1-t1`, `name` `Valid Login`, `full_name` `Shop.Valid Login` and `tags` `["smoke"]`

#### Scenario: A user keyword starts

- **WHEN** the client reports the start of the user keyword `Login` of the resource file `common`, called as `${ok}=    Login    ${user}` in a test setup
- **THEN** the params have `kind` `keyword`, `name` `Login`, `owner` `common`, `args` `["${user}"]`, `assign` `["${ok}="]` and `type` `SETUP`

### Requirement: The client reports a scope's end with `robot/end_scope`

The protocol SHALL define the request `robot/end_scope` from the client to the server, for the end of a scope that it reported. Its params SHALL have `kind`, `id`, `status`, one of `PASS`, `FAIL`, `SKIP` and `NOT RUN`, and optionally `message`, `start_time` and `end_time` in ISO 8601. The result SHALL be empty.

#### Scenario: A test fails

- **WHEN** the client reports the end of the test `s1-t1`, which failed with the message `Login failed`
- **THEN** the request is `robot/end_scope` with `kind` `test`, `id` `s1-t1`, `status` `FAIL` and `message` `Login failed`

### Requirement: The capabilities state whether the server follows the client's scopes

`ServerCapabilities` SHALL have an optional boolean field `client_scopes`. A server states it as `true` when it handles `robot/start_scope` and `robot/end_scope`. A server without it, or with `false`, SHALL count as not wanting them.

#### Scenario: A server that follows the client's scopes

- **WHEN** a server answers `initialize` with `client_scopes` as `true`
- **THEN** the result reads with `client_scopes` as `True`

#### Scenario: A server without the field

- **WHEN** a server answers `initialize` with capabilities that have no `client_scopes`
- **THEN** the result reads with `client_scopes` as `None`, which counts as not wanting the reports
