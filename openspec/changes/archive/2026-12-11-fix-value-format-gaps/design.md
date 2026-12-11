# Design

## Context

See proposal.md for the motivation and the specs for the requirements.

All of it is in `values.py`:

- `_fixed` gives the type that a hint fixes. The dict and list branches of `_encode` give the items the hint `_item_hint(fixed, dict)` or `_item_hint(fixed, list)`, which asks `issubclass(container, cls)`. A `TypedDict` and a protocol that is not `runtime_checkable`, or that has data members, answer that with a `TypeError`. `_is_a` already catches it.
- `_item_hint` gives the items of `Sequence[X]` and `Mapping[str, X]` the hint `X`, since `list` and `dict` are subclasses of these classes. `_decode_declared` builds only `list` and `dict` with item hints and gives `_NO_FORM` for an abstract container, so its items are decoded as without a declared type.
- `_has_own_form` takes any class with both methods of the form, also a protocol that names them, whose `__from_json_form__` gives `None`.
- An enum member travels as `value.name`, decoded with `cls[data]`. A flag that is no member has the name `"R|X"` or `"X|8"`, which `cls[...]` does not know, or `None` for no bits.
- `Path` has a form in `_declared_form` and `_decode_declared`; the pure classes of `pathlib` have none.
- `datetime`, `date` and `time` travel as `isoformat()` and are built with `fromisoformat`, which loses a `ZoneInfo`.

Probed on Python 3.12 to 3.14 with `typing_extensions` 4.16 and Robot Framework 7.5:

- `typing_extensions.is_typeddict` knows the `TypedDict` classes of `typing` and of `typing_extensions`; `typing.is_typeddict` misses the latter. `typing_extensions.get_type_hints` drops `ReadOnly` also on 3.12, `typing.get_type_hints` does not.
- `typing_extensions.is_protocol` is true for protocols and their generic aliases, and false for the abstract classes of `collections.abc`.
- Robot Framework converts the text of a `TypedDict | None` argument by the types of its keys, the text of `Sequence[int]` to a list and of `Mapping[str, int]` to a dict, and the text of a `PurePath` to the pure path of its system. It converts no flag that is no single member, neither from text nor from a number. Robot Framework 7.2 fails to convert a `TypedDict` argument whose key has a type without a converter, such as a dataclass, with "'NoneType' object has no attribute 'no_conversion_needed'", also for a local library; 7.5 passes such a value on. So the Robot tests give their `TypedDict` keys that 7.2 converts, and the unit tests cover a dataclass in a `TypedDict`.
- `isoformat()` with `[key]` appended and read back with `fromisoformat` and `astimezone(ZoneInfo(key))` gives the same `datetime`, with its `fold` and its `ZoneInfo`.
- `tzdata`, which `ZoneInfo` needs on Windows, comes into the dev environment only through `robotframework-robocop`.

## Goals / Non-Goals

**Goals:**

- No declared type makes encoding fail, and decoding builds what encoding wrote for a declared type.
- The new forms are plain JSON that a server in another language can read and write.

**Non-Goals:**

- Checking a `TypedDict` in `decode(..., check=True)`: it still takes any value, as the requirement "A type that cannot be checked at run time takes any value" says. Client and server decode unchecked anyway.
- Missing or further keys of a `TypedDict`: decoding builds a plain dict and checks neither. Robot Framework checks the keys of an argument when it converts it, as for a local library.
- The type arguments of a generic `TypedDict`: a key whose type is a type variable counts as without a declared type, as the field of a generic dataclass does.
- Remote objects next to `str` inside a `TypedDict`: the client adds `RemoteObject` next to each `str` of a declared type but does not look into the keys of a `TypedDict`.
- A `time` with a `ZoneInfo`, whose offset depends on a date, and the critical flag `!` and the further tags of RFC 9557: a text with them does not fit, or the zone falls back to the offset.
- `deque`, `defaultdict` and `Counter`, which stay without a form.

## Decisions

### 1. A protocol fixes no type

`_fixed` gives `NOT_DECLARED` for a protocol and for a generic alias of one, told by `typing_extensions.is_protocol`. So no branch of encoding or decoding sees it: a dict or a list travels as plain JSON, and a protocol that names the methods of a form builds nothing. `_has_own_form` takes no protocol either, so that a `__type__` that names one fails as a class without a form instead of giving `None`. The check of `decode` still uses the declared hint: a `runtime_checkable` protocol is checked with `isinstance`, any other takes any value.

Alternative: catch the `TypeError` in `_item_hint` only. That fixes the crash, but leaves the decoding by a protocol with the methods of a form. Rejected.

### 2. A subclass check that raises means "no"

`_item_hint` and the new branch for abstract containers ask a helper that gives false where `issubclass` raises, as `_is_a` does for `isinstance`. That covers a `TypedDict` at a place where a list arrives, and any other class whose metaclass refuses the check.

### 3. A `TypedDict` gives the type of each key

A `TypedDict` is told by `typing_extensions.is_typeddict`; the types of its keys come from `_hints`, which now uses `typing_extensions.get_type_hints`, resolves once per class, and gives `{}` where the names cannot be resolved. The dict branch of `_encode` encodes each value by `hints.get(key, NOT_DECLARED)`; `_decode_declared` decodes each value of a JSON object so and gives a dict, and `_NO_FORM` for other JSON. The form stays a plain JSON object without `__type__`, since the value is a dict at run time. Dataclasses and named tuples get the same hints from `_hints` as before.

Alternative: refuse a missing required key, as `_decode_dataclass` refuses a missing field. A dataclass cannot be built without it; a dict can, and Robot Framework reports missing keys of an argument in its own words. Rejected.

### 4. Decoding by an abstract container builds a list or a dict

Where `_decode_declared` has no kind for the class, it builds a list from a JSON array if `list` is a subclass of the class, and a dict from a JSON object if `dict` is, with the items by `_item_hint`, the function that encoding uses. Encoding and decoding thus agree by construction. Encoding writes item forms only for a `list` itself and for a dict with text keys; a tuple, a set or any other value travels as without a declared type and keeps its class. Robot Framework builds the same, a list for `Sequence` and a dict for `Mapping`.

Alternative: build the abstract class itself. It cannot be instantiated. Rejected.

### 5. A flag travels as its names joined by `|`

For a value of an `enum.Flag`:

- a member, also a named combination such as `RW` or a member of the value `0`, travels as its name, as before;
- any other value travels as the names of the members it holds, from iterating it, joined by `|`, followed by the bits that no member names as one decimal number, such as `"R|X"` and `"X|8"`, which is also what `.name` gives on Python 3.12 to 3.14;
- no bits travel as `""`.

Decoding takes `""` as `cls(0)`, a member name as that member, and otherwise splits at `|` and joins the parts with `|`: a member name as that member, a decimal number as `cls(number)`. Any other part, and a number that the flag refuses, does not fit, with a message that names the part. The form is computed rather than taken from `.name`, so that it does not change with the version of Python. The same text is the `value` with `__type__`.

Alternatives: an array of names, which changes the form of a single member; the number, which is not readable. Rejected with the user.

### 6. Pure paths travel in the form of `Path` and stay pure paths

`PurePath`, `PurePosixPath` and `PureWindowsPath` become kinds with a form: a value whose class is exactly `PurePosixPath` or `PureWindowsPath` travels as `as_posix()` where its place declares that class or `PurePath`. Only the form is that of `Path`; no pure path becomes a `Path`. Decoding builds `cls(text)`: a `PurePosixPath` or a `PureWindowsPath` on any system, and for `PurePath` the pure path of the receiver's system, as Robot Framework builds it from text. A `PureWindowsPath` from a Windows client at a place that declares `PurePath` thus becomes a `PurePosixPath` on a Linux server, as a `Path` becomes the path of the receiver's system. A concrete `Path` at a place that declares `PurePath` travels as without a declared type and stays a `Path`. Their names in `__type__` and in the library definition are `pathlib.PurePath` and the others: `type_name` names them by `pathlib`, since Python 3.13 defines them in `pathlib._local`, which 3.12 and 3.14 do not have.

### 7. A `ZoneInfo` travels after the offset, as RFC 9557 writes it

A `datetime` whose `tzinfo` is a `ZoneInfo` with a key travels as `isoformat()` followed by `[key]`. Decoding reads a text that ends in `[...]`: the part before it with `fromisoformat`, which must have an offset, then `astimezone(ZoneInfo(key))`, which keeps the instant and gives the right `fold`. Where `ZoneInfo` raises, because the receiver has no zone of that key or the key is no valid name, the `datetime` keeps its fixed offset. JavaScript's `Temporal.ZonedDateTime` writes and reads the same text. The dev dependencies get `tzdata` on Windows, so that the tests find the zone there.

Alternative: fail where the zone is unknown. That would fail calls on a Windows side without `tzdata` for a value whose instant is known. Rejected with the user.

## Risks / Trade-offs

- [A server in another language must write the new forms: the value of a declared key of a `TypedDict` and the items of an abstract container in their declared forms, flags with `|`, and may meet a zone after the offset] → The protocol reference gives each form; the rules are those of dataclass fields and of enum names.
- [`_hints` now uses `typing_extensions.get_type_hints` for dataclasses and named tuples too] → It gives them the same hints; their existing tests cover it.
- [An abstract container that a list and a dict both belong to, such as `Collection[X]` or `Iterable[X]`, gives a dict no value type] → `_item_hint` gives a dict's values a type only for a hint with two arguments, so encoding writes them as without one too; both sides agree.
