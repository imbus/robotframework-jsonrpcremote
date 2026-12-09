## ADDED Requirements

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

## MODIFIED Requirements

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
