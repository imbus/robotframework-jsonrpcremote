## ADDED Requirements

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

## MODIFIED Requirements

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
