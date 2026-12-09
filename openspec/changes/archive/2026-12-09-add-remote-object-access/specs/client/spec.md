## ADDED Requirements

### Requirement: Reading an attribute of a remote object asks the server

Reading an attribute of a remote object whose name does not start with `_` and is not one of its methods SHALL send `robot/get_attribute` and give the value in the result, a remote object for a reference included. Each read SHALL ask the server again.

#### Scenario: Extended variable syntax

- **WHEN** a suite uses `${el.name}` with a remote object for a UI element named `OK`
- **THEN** the variable resolves to `OK`

#### Scenario: An attribute that holds an object

- **WHEN** a suite uses `${attr.value}` where the value is an object that stays on the server
- **THEN** the variable resolves to a remote object for it

#### Scenario: Two reads

- **WHEN** an attribute changes on the server between two reads
- **THEN** the second read gives the new value

### Requirement: Calling a method of a remote object asks the server once

For each name in the `methods` of its reference, a remote object SHALL have a method that sends `robot/call_method` with the arguments, encoded as keyword arguments, and gives the value in the result. Getting the method SHALL send no request.

#### Scenario: A method that returns an object

- **WHEN** a suite uses `${el.parent()}`
- **THEN** one request reaches the server, and the variable resolves to a remote object for the parent

#### Scenario: A method with a remote object as its argument

- **WHEN** a suite uses `${cart.merge($other)}`, where `$other` is a remote object of the same session
- **THEN** the method gets the object that `$other` stands for

#### Scenario: A method as an argument

- **WHEN** a suite passes `${cart.add_item}` to a keyword
- **THEN** the call fails before anything is sent, with a `TypeError` that says that the method of a remote object does not travel

### Requirement: Comparisons and the truth value of a remote object are the server's

`==`, `!=`, `<`, `<=`, `>` and `>=` with a remote object, and `bool()` of it, SHALL send `robot/operation` and give its result. Two remote objects for the same reference of the same session SHALL be equal without a request, and a remote object SHALL NOT be equal to one of another session, without a request. `==` and `!=` with a value that cannot be sent SHALL compare by identity, without a request, as Python does for a comparison that does not apply.

#### Scenario: An attribute compared with its value

- **WHEN** a suite runs `Should Be Equal    ${attr}    OK` with a remote object whose object compares equal to `OK`
- **THEN** the keyword passes

#### Scenario: The truth value

- **WHEN** a suite runs `IF    ${el}` with a remote object whose object is false
- **THEN** the branch does not run

#### Scenario: The same reference

- **WHEN** a suite compares a remote object with itself
- **THEN** they are equal, and no request is sent

### Requirement: A remote object has the operations of its object

A remote object SHALL support `len()`, `in`, `[]`, iteration and calling exactly when the `operations` of its reference name them, each with a `robot/operation` request, calling also with named arguments. A key that is a slice SHALL travel also without pickles.

#### Scenario: A FOR loop over the children of an element

- **WHEN** a suite runs `FOR    ${child}    IN    @{el.children()}`, and the element has four children
- **THEN** the loop runs four times, with a remote object for each child

#### Scenario: An object without operations

- **WHEN** a remote object's reference names no operations
- **THEN** `isinstance(obj, collections.abc.Iterable)` is false, and `len(obj)` raises `TypeError` without a request

#### Scenario: A sequence without `__iter__`

- **WHEN** the object has `__getitem__` and `__len__`, but no `__iter__`, and a suite evaluates `list($shelf)`
- **THEN** it gets the items, as Python's iteration by index ends at the `IndexError` of the server

#### Scenario: A slice without pickles

- **WHEN** a suite with `rpc_pickles=False` uses `${cart}[1:]`
- **THEN** the server gets the slice, and the variable resolves to what `[]` gave there

### Requirement: A remote iterator gives one item per request

`iter()` of a remote object SHALL give the iterator that the server returns, as any result travels, or the remote object itself when its object is an iterator. Each `next()` of a remote iterator SHALL ask for exactly one item, and the end SHALL raise `StopIteration`.

#### Scenario: One item per request

- **WHEN** a suite takes two items from a remote iterator of a generator with ten items
- **THEN** the generator on the server has produced exactly two items

### Requirement: An exception on the server keeps its type where Python relies on it

When a request about a remote object gives an `error`, the client SHALL raise `AttributeError`, `IndexError`, `KeyError`, `StopIteration` or `TypeError` for those types, with the traceback of the server as a note, and otherwise an error whose message names the type and the message from the server.

#### Scenario: hasattr

- **WHEN** a suite evaluates `hasattr($el, 'nonexistent')`
- **THEN** it is false

#### Scenario: Another exception

- **WHEN** a method of the object raises `ValueError: bad item`
- **THEN** the call fails with a message that names `ValueError` and `bad item`

#### Scenario: An index beyond the end

- **WHEN** a suite uses `${shelf}[9]`, and the object has fewer items
- **THEN** the variable fails to resolve with the message of Robot Framework for an index that a sequence does not have

### Requirement: Requests about remote objects of an ended session fail

Reading an attribute, getting or calling a method or applying an operation to a remote object of a session that has ended SHALL fail with a `TypeError` that says that the object belongs to a session that has ended, without a request.

#### Scenario: After the session ended

- **WHEN** a suite with `rpc_scope=TEST` keeps a remote object in a suite variable and uses `${obj.name}` in the next test
- **THEN** the variable fails to resolve with a `TypeError` that says that the object belongs to a session that has ended

### Requirement: The references of a result that the client does not decode are released

When the client does not decode a result in full, because a part of it fails, or not at all, because it no longer waits for it, it SHALL release each reference in the result once, also one inside a pickle, without making a remote object for it, so that the server does not keep its object until the session ends.

#### Scenario: A part that fails

- **WHEN** a keyword returns a value of a class that the client cannot import, and a reference after it
- **THEN** the keyword fails, and the client releases the reference once

#### Scenario: A result that nobody waits for

- **WHEN** a timeout of Robot Framework interrupts a method call of a remote object, and its result with a reference arrives later
- **THEN** the client releases the reference once

## MODIFIED Requirements

### Requirement: Remote objects for the same object are equal

Two remote objects of the same session SHALL be equal when they stand for the same reference, without a request, or when the server finds their objects equal. Remote objects of different sessions SHALL NOT be equal. The hash of a remote object SHALL be the `hash` that its reference carries; a remote object whose reference carries none SHALL raise `TypeError` for `hash()`. A copy or deep copy of a remote object SHALL be the remote object itself.

#### Scenario: The same object returned twice

- **WHEN** a keyword returns the same object in two calls of a session
- **THEN** `Should Be Equal` passes for the two remote objects

#### Scenario: Two objects that the server finds equal

- **WHEN** two calls return two different objects that compare equal on the server and have the same hash
- **THEN** the two remote objects are equal and have the same hash

#### Scenario: Two different objects

- **WHEN** two calls return two different objects that do not compare equal on the server
- **THEN** the two remote objects are not equal

#### Scenario: A copy

- **WHEN** a dictionary that holds a remote object is copied with `Copy Dictionary` and `deepcopy=True`
- **THEN** the copy holds the same remote object

## REMOVED Requirements

### Requirement: Reading an attribute of a remote object fails with a clear message

**Reason**: Reading an attribute now asks the server (see "Reading an attribute of a remote object asks the server"). Only a name that starts with `_` still fails without a request.

**Migration**: None: a suite that read an attribute got an error before and gets the value now.
