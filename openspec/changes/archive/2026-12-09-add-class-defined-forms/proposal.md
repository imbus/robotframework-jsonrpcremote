# Proposal

## Why

A typed value travels as JSON in a form of its own only if its class is a dataclass, a named tuple or an enum, or one of the standard types of the protocol. Classes that are values but none of these kinds have no form: they travel only as pickles, and without pickles not as values at all. Extension types are the common case. PlatynUI's `Point`, `Size` and `Rect` are classes of a Rust extension module: with `--no-pickles` or `rpc_pickles=False`, a pointer position or the bounds of an element can reach a suite only as a reference to an object on the server, and a server in another language cannot send one at all.

A class knows its own form best. This change lets a class state it, in the way a dataclass states its fields.

## What Changes

- **A form protocol:** a class has a form of its own when it defines `__json_form__(self)`, which gives its form, and the class method `__from_json_form__(cls, form)`, which builds an object from it. Such a class counts among the kinds that have a form, with every rule that holds for them:
  - with a declared type, its form;
  - without one and without pickles, `{"__type__": "<module>.<name>", "value": <form>}`;
  - without one and with pickles, inside a pickle.
- **The parts of a form are values:** the form is a JSON object, array or scalar whose parts the value format encodes like the fields of a dataclass. A part can be a typed value, or a reference to an object that stays on the server, once `add-remote-object-references` is in.
- **Decoding builds only classes that offer it:** decoding builds an object through `__from_json_form__` only for a class that defines both methods, by the name that the declared type or `__type__` gives. If that method raises, the value does not fit, and the call fails with a message worded as Robot Framework words a failed conversion.
- **The same classes on both sides:** as for dataclasses, client and server have the class installed in the same module. A return value of a class that the client cannot import fails with the message that names it (guide Values and types, "Without the classes on the client").
- **Tests:** unit tests of the value format for a class with a form, with and without a declared type and pickles, with typed values and references among its parts, and for the failures; Robot tests with a library whose return value and argument are of such a class.
- **Docs:** the guide Values and types gets a section on classes with a form of their own, with a runnable example; the protocol page lists the protocol among the forms.

Out of scope: forms for classes that their authors cannot change (a registry of codecs); deriving a form from a class's pickling.

## Capabilities

### New Capabilities

_None._

### Modified Capabilities

- `protocol`: a class with `__json_form__` and `__from_json_form__` is a kind that has a form; its form is encoded and decoded like the fields of a dataclass; decoding builds it only through `__from_json_form__`.

## Impact

- **Code:** `packages/protocol/src/robot_jsonrpcremote_protocol/values.py` (the kinds with a form, encoding and decoding of the form). Client and server use the value format and need no change of their own.
- **Wire format:** no new marker: a value of such a class travels as `{"__type__", "value"}` or as its bare form for a declared type, as other typed values do.
- **Sequence:** apply after `add-remote-object-references`, whose code changes the same functions of `values.py` and whose rules this change's classes take part in.
- **Users:** libraries with their own value classes, such as PlatynUI, can make them travel without pickles by adding two methods; PlatynUI does so in its change `remote-ready-python-objects`.
