## ADDED Requirements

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

## MODIFIED Requirements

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
