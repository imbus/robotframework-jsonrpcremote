## ADDED Requirements

### Requirement: A reference names the hash, the operations and the methods of its object

A reference that the server sends SHALL also carry `hash`, the hash of the object or `null` if it has none, `operations`, the ones of `len`, `contains`, `getitem`, `iter`, `next` and `call` that the object's class supports, and `methods`, the names of the public methods of the class, those that do not start with `_`. A reference without one of these fields SHALL count as one with `null` or an empty list.

#### Scenario: A cart

- **WHEN** the server sends a reference to an object of `shop.Cart`, whose class defines `__len__`, `__iter__` and the methods `add_item` and `_check`, and whose hash is `42`
- **THEN** the reference carries `"hash": 42`, `"operations": ["iter", "len"]` and `"methods": ["add_item"]`

#### Scenario: An object without a hash

- **WHEN** the server sends a reference to an object whose class sets `__hash__` to `None`
- **THEN** the reference carries `"hash": null`

#### Scenario: An iterator

- **WHEN** the server sends a reference to a generator
- **THEN** its `operations` hold `iter` and `next`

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

The protocol SHALL have the request `robot/operation` with the params `ref`, `operation` and `args`. `operation` SHALL be one of `eq`, `ne`, `lt`, `le`, `gt`, `ge`, `bool`, `len`, `contains`, `getitem`, `iter`, `next` and `call`; `args` holds the other operands, encoded as keyword arguments. Its result SHALL have the form of the result of `robot/run_keyword`. The end of an iterator SHALL be an `error` with the type `StopIteration`.

#### Scenario: A comparison

- **WHEN** a client sends `robot/operation` with the reference of an attribute, `eq` and the argument `"OK"`
- **THEN** the result holds what `==` on the server gave

#### Scenario: The next item

- **WHEN** a client sends `robot/operation` with the reference of an iterator and `next`
- **THEN** the result holds exactly one item, as a value or a reference

#### Scenario: The end of an iterator

- **WHEN** a client sends `next` for an iterator that has no items left
- **THEN** the result holds an `error` with the type `StopIteration`

### Requirement: Results of object requests travel as keyword results

The value in the result of `robot/get_attribute`, `robot/call_method` and `robot/operation` SHALL be encoded as the return value of a keyword without a declared type, references included. Each such result SHALL count once for each reference in it, as a keyword's result does.

#### Scenario: An object as the result

- **WHEN** reading an attribute gives an object that pickle cannot copy
- **THEN** the result holds a reference to it, which the client releases as any other
