## ADDED Requirements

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

## MODIFIED Requirements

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
