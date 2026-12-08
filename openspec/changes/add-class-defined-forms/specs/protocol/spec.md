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

### Requirement: A form that the class refuses does not fit

When `__from_json_form__` raises an exception, decoding SHALL fail with a `ValueError` whose text names the type and gives the exception's message as the reason, so that client and server word it as Robot Framework words a failed conversion.

#### Scenario: A form with a missing part

- **WHEN** `{"dx": 1}` is decoded for the declared type `shapes.Vector`, whose `__from_json_form__` raises `KeyError: 'dy'`
- **THEN** decoding fails with a `ValueError` whose text names `shapes.Vector` and `dy`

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
