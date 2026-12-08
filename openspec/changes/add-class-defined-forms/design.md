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

### 3. What the server builds

The server builds a class from client data only through `__from_json_form__` of a class that defines it, as it builds dataclasses only through their constructors today. A class that offers the method accepts any JSON there and is responsible for checking it; the guide says so.

## Risks / Trade-offs

- [A class's form can change between versions on client and server] → The contract that both sides have the same classes already covers it.
- [A form whose parts need pickles while pickles are agreed makes the whole value a pickle] → As for a dataclass with such a field.

## Migration Plan

None. Additive: classes without the two methods behave as before.
