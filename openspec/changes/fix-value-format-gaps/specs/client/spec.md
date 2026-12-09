## ADDED Requirements

### Requirement: Keyword values declared as a TypedDict travel by the types of their keys

The client SHALL encode an argument and decode a return value whose declared type is a `TypedDict`, also in a union with `None`, by the types of its keys, as the protocol defines, with the pickles that the session agreed or without.

#### Scenario: An argument that the suite gives as text

- **WHEN** a keyword has the argument `overrides` of the type `mytypes.Overrides | None`, a `TypedDict` with the key `timeout` of the type `float` and the key `color` of the type `mytypes.Color`
- **AND** a suite calls it with `overrides={'timeout': 1, 'color': 'red'}`
- **THEN** the call does not fail on the client
- **AND** the keyword gets a dict whose `timeout` is `1.0` and whose `color` is the member `RED`

#### Scenario: A return value

- **WHEN** a keyword whose return type is `mytypes.Plan` returns a dict whose `when` is a `datetime` and whose `point` is `Point(x=1, y=2)` of `mytypes.Point`
- **THEN** the keyword returns a dict whose `when` is that `datetime` and whose `point` is `Point(x=1, y=2)`, with pickles and without

### Requirement: Keyword values declared as an abstract container travel by the type of their items

The client SHALL encode an argument and decode a return value whose declared type is an abstract container of a list or a dict, such as `Sequence[X]` or `Mapping[str, X]`, by the type of its items, as the protocol defines, with the pickles that the session agreed or without.

#### Scenario: A sequence of points

- **WHEN** a keyword whose argument and return type are `Sequence[mytypes.Point]` gets `[Point(x=1, y=2)]` and returns it
- **THEN** the keyword gets a list of `Point`, and the suite gets the list `[Point(x=1, y=2)]` back, with pickles and without

#### Scenario: A mapping of members

- **WHEN** a keyword whose return type is `Mapping[str, mytypes.Color]` returns `{"a": Color.RED}`
- **THEN** the suite gets the dict `{"a": Color.RED}`, with pickles and without
