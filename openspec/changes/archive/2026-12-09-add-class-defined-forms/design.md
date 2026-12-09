# Design

## Context

See proposal.md for the motivation and the spec for the requirements.

In `packages/protocol/src/robot_jsonrpcremote_protocol/values.py`, `_is_built_from_typed_json` decides which classes have a form: dataclasses, named tuples, enums and the types in `_NAMES_OF_TYPES`. `_declared_form` writes the form for a declared type, `_tagged` adds `__type__` where no type is declared and no pickles are agreed, and `_decode_declared` and `_decode_tagged` build the value back. A dataclass's fields are encoded with `_encode` by their hints and decoded with `_decode`, so typed values can sit in them. The module docstring states the contract that client and server have the same classes in the same modules.

`add-remote-object-references` changes the same functions; with it, the kinds that have a form are exactly the objects that never become references by the rule for objects without a form.

## Goals / Non-Goals

**Goals:**

- A class states its own form with two methods, with no import of anything from JsonRpcRemote.
- Such a class takes part in every rule for typed values: declared types, `__type__`, pickles, the parts of values, failures.

**Non-Goals:**

- Forms for classes whose authors cannot change them.
- Validating a form beyond what `__from_json_form__` does.

## Decisions

### 1. Two methods on the class

A class defines `__json_form__(self)`, returning a JSON-like structure, and the class method `__from_json_form__(cls, form)`. Both are looked up on the class, and both have to be there; one alone is no form. The names say what they are for and do not collide with pickle's or Python's own protocols.

Alternatives:

- **Derive the form from pickling,** using the arguments of `__getnewargs__` as a JSON array. It needs no change in a library, but the server would then build every class with `__getnewargs__` from data that a client sent, and the form would follow the constructor rather than what the class wants to show. Rejected.
- **A registry of codecs, for example through entry points.** It is needed for classes that their authors cannot change, which is not the case that prompted this change. It can come later. Rejected for now.
- **Making libraries return dataclasses.** That changes their API and loses the methods of their classes. Rejected.

### 2. A form is encoded like the fields of a dataclass

`_is_built_from_typed_json` also accepts a class with both methods. `_declared_form` gives `self._encode(value.__json_form__(), NOT_DECLARED)`, so its parts are encoded without declared types, typed values and references included. `_tagged` writes `{"__type__": name, "value": form}`. A form is not flattened into the object next to `__type__` as a dataclass's fields are, because a form can be a scalar or an array.

Decoding decodes the parts with `_decode(…, NOT_DECLARED)` and passes the result to `cls.__from_json_form__`. An exception from it becomes a `ValueDoesNotFitError` with the class's name and the exception's message, which the client and the server already word as a failed conversion.

### 3. Forms that the receiver would misread, and objects that pickle cannot copy

Found in review. The decoder reads `__type__` and `__ref__` before a declared type, and `null` is always `None`. A form that is `null`, a typed value such as a tuple, or a reference would therefore arrive as that value, not as the declared class. For these forms, `_encode` writes `{"__type__": <name>, "value": <form>}` also at a declared place; `_decode_tagged` builds the class from it as from any tagged value.

A class with a form that pickle cannot copy, such as an extension type that states a form but has no pickle support, would make every call with pickles fail, since a kind with a form never stays on the server as a reference. With pickles, `_encode` writes such an object as `{"__type__", "value"}`, after the cheap check of `__reduce_ex__`; inside a pickle, the slow pass reduces it through `reducer_override` to a call of `__from_json_form__` with its form. That costs one more `__reduce_ex__` call for each object of a class with a form that is encoded with pickles.

An exception from `__json_form__` becomes a `TypeError` that names the class and the exception, since otherwise the suite would see only the exception's text.

A form must not be an object with a marker key; the guide and the protocol page say so, and the value format does not work around it.

### 4. What the server builds

The server builds a class from client data only through `__from_json_form__` of a class that defines it, as it builds dataclasses only through their constructors today. A class that offers the method accepts any JSON there and is responsible for checking it; the guide says so.

### 5. A typed API of the value format, and a checked decode

Added after review, on request. `values.py` states its types instead of `Any`, so that a developer who encodes or decodes values, or who writes a class with a form, gets the right types in mypy, pyright and the IDE:

- `JsonValue` is the recursive type of JSON, which `encode` gives and `decode` takes.
- `ReferenceForm` is a `TypedDict` of a reference, which the methods of `References` give and take. It is no part of `JsonValue`: a `TypedDict` is no `dict[str, Any]`, the type of the values in the messages of the protocol, so an encoded value could not go into a message. Encoding hands a reference on as the JSON object that it is, and decoding builds a `ReferenceForm` from the object with the key `__ref__`, leaving out a `type` or `repr` that is no text.
- `References[C]` is generic in what a side carries for a reference: the server's entries, the client's remote objects.
- `HasJsonForm[F]` is the protocol of a class with a form, `F` being its form.
- The declared type is a `TypeForm` (PEP 747, from `typing_extensions`, which the package now declares; `TypeIs` comes from there too, as it is in `typing` only from Python 3.13). So `decode(data, list[Point] | None)` gives `list[Point] | None` to a type checker.

Since its signature promises the declared type, `decode` checks the value against it by default and fails with `ValueDoesNotFitError` for a value of another type. The check follows the declared type into unions, `Optional`, `Literal`, `Annotated` and the items of lists, sets, tuples and dicts; an `int` is a `float`, as in Python's typing; what cannot be checked at run time takes any value. With `check=False`, the overload gives `object`. Client and server decode so: the decoding there is lenient on purpose, since Robot Framework converts what it leaves, and a reference stands for its object whatever the place declares.

`RemoteObject.__getattr__` is hidden from type checkers, so that they report an attribute that a remote object does not have instead of typing it as `Any`.

Alternatives:

- **`decode` gives `object`.** Every caller would need a cast. Rejected.
- **`decode` gives the declared type, unchecked.** The type would be a claim that the other side's data can break. Rejected.

## Risks / Trade-offs

- [A class's form can change between versions on client and server] → The contract that both sides have the same classes already covers it.
- [A form whose parts need pickles while pickles are agreed makes the whole value a pickle] → As for a dataclass with such a field.

## Migration Plan

None. Additive: classes without the two methods behave as before.
