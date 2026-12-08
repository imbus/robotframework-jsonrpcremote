## ADDED Requirements

### Requirement: A reference from the server becomes a remote object

The client SHALL decode a reference in a return value as an instance of `JsonRpcRemote.RemoteObject` that belongs to the session, whatever return type the keyword declares, also when the declared class is not installed on the client, and also inside lists, dicts, typed values and pickles.

#### Scenario: A returned object

- **WHEN** a remote keyword returns an object that stays on the server
- **THEN** the keyword returns a `RemoteObject` in the suite

#### Scenario: A declared class that is not installed

- **WHEN** a keyword whose return type is `notinstalled.Cart` returns a reference, and no module `notinstalled` is installed on the client
- **THEN** the keyword returns a `RemoteObject`, without a failure

#### Scenario: In a list

- **WHEN** a keyword returns a list of two objects that stay on the server
- **THEN** the keyword returns a list of two `RemoteObject`s, which a `FOR` loop goes through

### Requirement: A remote object shows the description from the server

`str()` and `repr()` of a remote object SHALL give the text of `repr` that the server sent with the reference, so that the Robot Framework log shows it as for a local library.

#### Scenario: Logged

- **WHEN** a suite logs a remote object whose reference carries the `repr` `<Cart with 2 items>`
- **THEN** the log shows `<Cart with 2 items>`

### Requirement: Remote objects for the same object are equal

Two remote objects SHALL be equal, and have the same hash, when they belong to the same session and stand for the same reference; otherwise they SHALL NOT be equal. A copy or deep copy of a remote object SHALL be the remote object itself.

#### Scenario: The same object returned twice

- **WHEN** a keyword returns the same object in two calls of a session
- **THEN** `Should Be Equal` passes for the two remote objects

#### Scenario: Two different objects

- **WHEN** two calls return two different objects that stay on the server
- **THEN** the two remote objects are not equal

#### Scenario: A copy

- **WHEN** a dictionary that holds a remote object is copied with `Copy Dictionary` and `deepcopy=True`
- **THEN** the copy holds the same remote object

### Requirement: Reading an attribute of a remote object fails with a clear message

Reading an attribute of a remote object that it does not have SHALL fail with an `AttributeError` whose text names the class from the reference, the attribute, and that the object stays on the server.

#### Scenario: Extended variable syntax

- **WHEN** a suite uses `${cart.items}` with a remote object for a `shop.Cart`
- **THEN** the variable fails to resolve with a message that names `shop.Cart`, `items` and that the object stays on the server

### Requirement: A remote object travels back as its reference

A remote object that belongs to the session SHALL travel to the server as its reference, as an argument or as a part of one, to any keyword of the library of that session, whatever type the argument declares and whether or not pickles are agreed. Robot Framework SHALL get it unchanged for an argument whose declared class it has no conversion for.

#### Scenario: Back to the library

- **WHEN** `Open Cart` returns a remote object, and a suite calls `Add Item` twice with it and then `Count Items` with it
- **THEN** `Count Items` returns `2`

#### Scenario: A declared class that is installed on the client

- **WHEN** a keyword declares its argument as `shop.Cart | None`, `shop` is installed on the client, and the keyword is called with a remote object for a `shop.Cart`
- **THEN** the server gets the reference, and the keyword gets the cart

#### Scenario: In a list, with and without pickles

- **WHEN** a keyword without type hints is called with a list that holds a remote object, once with pickles agreed and once with `rpc_pickles=False`
- **THEN** the keyword gets a list that holds the original object both times

### Requirement: The client releases a reference that the suite no longer reaches

When Python collects the last remote object for a reference, the client SHALL release that reference, with the count of results that this remote object got, in a `robot/release_references` notification. It SHALL send it without waiting for another keyword call, and at the latest before the next request of the session. It SHALL send none for a session that has ended.

#### Scenario: A local variable of a keyword

- **WHEN** a user keyword assigns a remote object to a local variable and ends, Python's garbage collection runs, and the suite makes no further call of the library
- **THEN** a release of that reference reaches the server

#### Scenario: Before the next call

- **WHEN** a user keyword assigns a remote object to a local variable and ends, Python's garbage collection runs, and the test then calls a keyword of the same library
- **THEN** the release of that reference reaches the server before that call

#### Scenario: A new remote object while the old one is collected

- **WHEN** the remote object for a reference is collected in one thread while a result that carries the same reference is decoded in another
- **THEN** the release carries only the count of the collected remote object
- **AND** the new remote object keeps the reference valid on the server

#### Scenario: A return value that is not assigned

- **WHEN** a suite calls a keyword that returns an object that stays on the server, without assigning it, and then calls another keyword of the library
- **THEN** a release of that reference reaches the server before the second call

#### Scenario: A suite variable

- **WHEN** a suite keeps a remote object in a suite variable
- **THEN** the client sends no release for it while the suite runs

#### Scenario: A session that has ended

- **WHEN** Python collects a remote object of a session that has ended
- **THEN** the client sends nothing

### Requirement: `rpc_collect_garbage` collects at the end of each test and suite

The client SHALL accept `rpc_collect_garbage`, defaulting to false, as a boolean or as a text that Robot Framework converts to a boolean, and SHALL NOT forward it to the remote library. When it is true and the session holds remote objects, the client SHALL run Python's full garbage collection at the end of each test and each suite. Otherwise it SHALL run none of its own.

#### Scenario: A test variable with the option

- **WHEN** the library is imported with `rpc_collect_garbage=True`, and a test keeps a remote object only in its own variables
- **THEN** a release of that reference reaches the server by the end of the test

#### Scenario: By default

- **WHEN** the library is imported without `rpc_collect_garbage`, and a test ends
- **THEN** the client runs no garbage collection of its own

#### Scenario: A session without remote objects

- **WHEN** the library is imported with `rpc_collect_garbage=True`, and a test ends while the session holds no remote objects
- **THEN** the client runs no garbage collection

#### Scenario: The option is not forwarded

- **WHEN** the library is imported with `rpc_collect_garbage=yes` and a named init argument for the remote library
- **THEN** the remote library gets the init argument and not `rpc_collect_garbage`

### Requirement: References work without pickles

Every behavior of remote objects SHALL be the same whether pickles are agreed or not, including when the client turns them off with `rpc_pickles=False` or the server with `--no-pickles`.

#### Scenario: The client turns pickles off

- **WHEN** the library is imported with `rpc_pickles=False`, a keyword returns an object that stays on the server, and the suite passes the remote object to another keyword
- **THEN** that keyword gets the object
- **AND** no pickle travels in either direction

#### Scenario: The server turns pickles off

- **WHEN** the server was started with `--no-pickles`, and a keyword returns a tuple of two objects that stay on the server
- **THEN** the keyword returns a tuple of two remote objects
- **AND** no pickle travels in either direction

### Requirement: A remote object from another session fails the call

A keyword call that has a remote object of another session as an argument, or as a part of one, SHALL fail before anything is sent, with a `TypeError` that names the argument, the class from the reference, and that the object belongs to a session that has ended or to another import of `JsonRpcRemote`.

#### Scenario: A session that has ended

- **WHEN** a suite with `rpc_scope=TEST` keeps a remote object in a suite variable and passes it to a keyword in the next test
- **THEN** the call fails with a `TypeError` that names the argument and that the object belongs to a session that has ended
- **AND** nothing is sent to the server

#### Scenario: Another import

- **WHEN** a suite imports the same remote library twice under different names, and passes a remote object from the first import to a keyword of the second
- **THEN** the call fails with a `TypeError` that names the argument and that the object belongs to another import of `JsonRpcRemote`

#### Scenario: After a reconnect

- **WHEN** the connection was lost and the client reconnected with connect retry, and a suite passes a remote object from before the loss to a keyword
- **THEN** the call fails with a `TypeError` that says that the object belongs to a session that has ended
