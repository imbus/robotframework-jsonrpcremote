"""The value format of the Robot protocol: how keyword arguments and return values travel.

A value that JSON holds travels as plain JSON. A value of a supported kind, such as a dataclass, an enum or a
``datetime``, travels as typed JSON in the form of its type where its place declares that type; where its place
declares none, it travels as a pickle of the whole value if both sides read pickles, and otherwise as typed JSON
that names its type in the key ``__type__``. Client and server have the same classes installed, in the same
modules, so a class needs no description of its own: the name of its module and its qualified name are enough.

An object that cannot travel as a value stays on the side that keeps objects, the server, which sends a reference to
it in the key ``__ref__`` instead: without pickles, any object that is neither plain JSON nor typed JSON, and with
pickles, an object that pickle cannot copy. Inside a pickle, a reference is a persistent ID. The other side gets a
stand-in for the object, which travels back as its reference.
"""

import base64
import binascii
import copyreg
import dataclasses
import datetime
import decimal
import enum
import importlib
import io
import math
import pathlib
import pickle
import types
import typing
import uuid
from collections import OrderedDict
from typing import Any, Final

__all__ = [
    "NOT_DECLARED",
    "PICKLED_KEY",
    "REF_KEY",
    "REF_REPR_KEY",
    "REF_TYPE_KEY",
    "TYPE_KEY",
    "VALUE_KEY",
    "PickleNotAgreedError",
    "References",
    "UnknownReferenceError",
    "UnresolvedType",
    "ValueCannotTravelError",
    "ValueDoesNotFitError",
    "ValueFormat",
    "agreed_pickle_protocol",
    "reference_to",
    "resolve_type_name",
    "type_name",
    "unresolved_type",
]

PICKLED_KEY: Final = "__pickled__"
TYPE_KEY: Final = "__type__"
VALUE_KEY: Final = "value"
REF_KEY: Final = "__ref__"
# The keys that a reference from the server carries for the client: the name of the class and a text that shows it.
REF_TYPE_KEY: Final = "type"
REF_REPR_KEY: Final = "repr"


class _NotDeclared:
    """The declared type of a place that declares none."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "NOT_DECLARED"


NOT_DECLARED: Final = _NotDeclared()


class ValueCannotTravelError(TypeError):
    """A value that may not travel: it is neither plain JSON nor typed JSON, and no pickles are agreed."""

    def __init__(self, message: str, type_name: str) -> None:
        super().__init__(message)
        self.type_name = type_name


class PickleNotAgreedError(ValueCannotTravelError):
    """A pickle that arrived although no pickles are agreed; it is not unpickled."""

    def __init__(self) -> None:
        super().__init__("A pickle arrived, but no pickles are agreed.", "pickle")


class ValueDoesNotFitError(ValueError):
    """A typed value that does not fit its type, whose class cannot be imported, or that names no supported kind."""

    def __init__(self, type_name: str, value: Any, reason: str) -> None:
        super().__init__(f"Value {value!r} cannot be converted to {type_name}: {reason}")
        self.type_name = type_name
        self.value = value
        self.reason = reason

    def describe(self, kind: str, name: str | None = None) -> str:
        """The failure as Robot Framework words a failed conversion, such as of the argument ``name`` of ``kind``."""
        typ = "" if isinstance(self.value, str) else f" ({_ROBOT_TYPE_NAMES.get(type(self.value), 'list')})"
        failure = f"cannot be converted to {self.type_name}: {self.reason}"
        if name is None:
            return f"{kind} '{self.value}'{typ} {failure}"
        return f"{kind} '{name}' got value '{self.value}'{typ} that {failure}"


# Robot Framework's names for the types of JSON values, as in its messages of failed conversions.
_ROBOT_TYPE_NAMES: Final[dict[type, str]] = {
    str: "string",
    bool: "boolean",
    int: "integer",
    float: "float",
    type(None): "None",
    dict: "dictionary",
    list: "list",
}


class UnknownReferenceError(ValueError):
    """A reference to no object that the session holds."""

    def __init__(self, ref: Any) -> None:
        super().__init__(f"The session holds no object for the reference {ref!r}.")
        self.ref = ref


class UnresolvedType:
    """The base of the placeholders that ``unresolved_type`` makes for classes that cannot be imported."""

    type_name: str = ""
    reason: str = ""


_UNRESOLVED: Final[dict[tuple[str, str], type[UnresolvedType]]] = {}


def unresolved_type(name: str, reason: str) -> type[UnresolvedType]:
    """A placeholder for the class ``name`` in a declared type, which cannot be imported for ``reason``.

    No value is of it, so a value at its place travels as one without a declared type. Decoding a value other than
    ``null`` for it fails, since only the class could build it.
    """
    placeholder = _UNRESOLVED.get((name, reason))
    if placeholder is None:
        attributes = {"type_name": name, "reason": reason, "__module__": __name__}
        placeholder = type(name.rpartition(".")[2], (UnresolvedType,), attributes)
        _UNRESOLVED[(name, reason)] = placeholder
    return placeholder


# The built-in and standard types that have a form of their own, by the names that Robot Framework gives them.
_NAMED_TYPES: Final[dict[str, type]] = {
    "tuple": tuple,
    "set": set,
    "frozenset": frozenset,
    "dict": dict,
    "OrderedDict": OrderedDict,
    "float": float,
    "datetime": datetime.datetime,
    "date": datetime.date,
    "time": datetime.time,
    "timedelta": datetime.timedelta,
    "Decimal": decimal.Decimal,
    "bytes": bytes,
    "bytearray": bytearray,
    "UUID": uuid.UUID,
    "Path": pathlib.Path,
}
_NAMES_OF_TYPES: Final[dict[type, str]] = {cls: name for name, cls in _NAMED_TYPES.items()}

_NON_FINITE: Final = {"NaN": math.nan, "Infinity": math.inf, "-Infinity": -math.inf}


def agreed_pickle_protocol(ours: int | None, theirs: int | None) -> int | None:
    """The pickle protocol that two sides agree on: the lower of the two, or ``None`` if one side reads none."""
    if ours is None or theirs is None:
        return None
    return min(ours, theirs)


def type_name(cls: type) -> str:
    """The name of ``cls`` in a library definition and in ``__type__``.

    The built-in and standard types of the protocol, and the other built-in types, go by the name that Robot
    Framework gives them; every other class by its module and its qualified name, such as ``mytypes.Point``.
    """
    name = _NAMES_OF_TYPES.get(cls)
    if name is not None:
        return name
    if issubclass(cls, pathlib.Path):
        # The concrete classes of the platform, PosixPath and WindowsPath.
        return "Path"
    if cls.__module__ == "builtins":
        return cls.__qualname__
    return f"{cls.__module__}.{cls.__qualname__}"


def resolve_type_name(name: str) -> Any:
    """The type that ``name`` names, as ``type_name`` writes it; raises ``LookupError`` if there is none.

    A dotted name is split from the right until a prefix imports as a module, and the rest is looked up as
    attributes, so ``mytypes.Outer.Inner`` tries ``mytypes.Outer`` and then ``mytypes``.
    """
    named = _NAMED_TYPES.get(name)
    if named is not None:
        return named
    parts = name.split(".")
    if len(parts) < 2:
        raise LookupError(f"there is no type {name!r}")
    failure: ImportError | None = None
    for split in range(len(parts) - 1, 0, -1):
        module_name = ".".join(parts[:split])
        try:
            found: Any = importlib.import_module(module_name)
        except ImportError as error:
            # The longest prefix that is no module gives the most precise message.
            failure = failure or error
            continue
        for attribute in parts[split:]:
            try:
                found = getattr(found, attribute)
            except AttributeError:
                raise LookupError(f"{module_name!r} has no attribute {attribute!r}") from None
        return found
    raise LookupError(str(failure))


def _is_dataclass_type(cls: Any) -> bool:
    return isinstance(cls, type) and dataclasses.is_dataclass(cls)


def _is_named_tuple_type(cls: Any) -> bool:
    return isinstance(cls, type) and issubclass(cls, tuple) and hasattr(cls, "_fields")


def _is_enum_type(cls: Any) -> bool:
    return isinstance(cls, type) and issubclass(cls, enum.Enum)


def _is_built_from_typed_json(cls: Any) -> bool:
    """Whether typed JSON builds values of ``cls``: the kinds that have a form."""
    return _is_dataclass_type(cls) or _is_named_tuple_type(cls) or _is_enum_type(cls) or cls in _NAMES_OF_TYPES


_HINTS: Final[dict[Any, dict[str, Any]]] = {}

# The methods by which a class says itself how pickle copies its objects, with those of ``object``.
_OBJECT_PICKLING: Final = tuple(
    (name, getattr(object, name, None))
    for name in ("__reduce__", "__reduce_ex__", "__getstate__", "__getnewargs__", "__getnewargs_ex__")
)
_OWN_PICKLING: Final[dict[type, bool]] = {}


def _defines_own_pickling(cls: type) -> bool:
    """Whether ``cls`` says itself how pickle copies its objects, instead of pickle's default for any object."""
    own = _OWN_PICKLING.get(cls)
    if own is None:
        own = cls in copyreg.dispatch_table or any(
            getattr(cls, name, None) is not default for name, default in _OBJECT_PICKLING
        )
        _OWN_PICKLING[cls] = own
    return own


def _hints(cls: Any) -> dict[str, Any]:
    """The type hints of the fields of ``cls``, kept once resolved; none if they cannot be resolved."""
    hints = _HINTS.get(cls)
    if hints is None:
        try:
            hints = typing.get_type_hints(cls)
        except Exception:
            hints = {}
        _HINTS[cls] = hints
    return hints


def _fixed(hint: Any) -> Any:
    """The type that ``hint`` fixes, or ``NOT_DECLARED``: a union fixes only its one member other than ``None``."""
    if hint is NOT_DECLARED or hint is Any:
        return NOT_DECLARED
    if typing.get_origin(hint) in (typing.Union, types.UnionType):
        members = [member for member in typing.get_args(hint) if member is not type(None)]
        return _fixed(members[0]) if len(members) == 1 else NOT_DECLARED
    return hint


def _class_and_arguments(hint: Any) -> tuple[Any, tuple[Any, ...]]:
    origin = typing.get_origin(hint)
    return (origin if origin is not None else hint), typing.get_args(hint)


def _item_hint(fixed: Any, container: type) -> Any:
    """The declared type of the items of a list or of the values of a dict, if ``fixed`` declares one."""
    cls, arguments = _class_and_arguments(fixed)
    if not isinstance(cls, type) or not issubclass(container, cls) or not arguments:
        return NOT_DECLARED
    if container is dict:
        return arguments[1] if len(arguments) == 2 else NOT_DECLARED
    return arguments[0]


def _has_marker(value: dict[Any, Any]) -> bool:
    return PICKLED_KEY in value or TYPE_KEY in value or REF_KEY in value


class _NeedsPickleError(Exception):
    """A part of a value needs a pickle; the whole value is pickled then."""


# Returned by the declared paths when the declared type gives no form for the value.
_NO_FORM: Final = object()

# The types of the values that JSON holds.
_JSON_KINDS: Final = frozenset((type(None), str, bool, int, float, list, dict))


def reference_to(text: str, value: Any) -> dict[str, Any]:
    """The reference with ``text`` that the side that keeps ``value`` sends: with the name of its class and its repr."""
    name = type_name(type(value))
    try:
        shown = repr(value)
    except Exception:
        shown = f"<{name} object>"
    return {REF_KEY: text, REF_TYPE_KEY: name, REF_REPR_KEY: shown}


class References:
    """The references of one session, which each side gives its value format.

    The side that keeps objects, the server, sends a reference instead of an object that cannot travel as a value, and
    gets the object back for it. The other side, the client, gets a stand-in for each reference, which travels back as
    that reference. This base keeps nothing and resolves no reference; each side overrides what it does.

    ``carried`` holds the references of one value, by their texts, as the side adds them while it encodes or decodes
    that value. Once the value is done, the value format hands it to ``count``, so that a value counts once for each
    reference in it.
    """

    #: Whether this side keeps the objects that cannot travel as values, and sends references to them.
    keeps: bool = False

    def reference_of(self, value: Any) -> dict[str, Any] | None:
        """The reference that ``value`` travels as, if it is the stand-in for an object of the other side."""
        return None

    def keep(self, value: Any, carried: dict[str, Any]) -> dict[str, Any]:
        """Keep ``value``, add it to ``carried``, and give the reference to it."""
        raise TypeError("this side keeps no objects")

    def resolve(self, data: dict[str, Any], carried: dict[str, Any]) -> Any:
        """What the reference ``data`` stands for; ``UnknownReferenceError`` if the session holds nothing for it."""
        raise UnknownReferenceError(data[REF_KEY])

    def count(self, carried: dict[str, Any]) -> None:
        """A value that carried the references of ``carried`` was encoded in full, or decoded."""

    def discard(self, carried: dict[str, Any]) -> None:
        """Encoding a value failed, so the references of ``carried`` count nothing for it."""


class _Value:
    """What one value that is encoded or decoded carries along, for its references."""

    __slots__ = ("carried", "found", "pickled", "trials")

    def __init__(self) -> None:
        self.carried: dict[str, Any] = {}
        # The texts of the references in the pickle that is sent, if the value is one.
        self.pickled: set[str] = set()
        # The references found so far while encoding, by the identity of their objects, with the objects.
        self.found: dict[int, tuple[Any, dict[str, Any]]] = {}
        # Whether pickle copies an object on its own, by the identity of the object, with the object.
        self.trials: dict[int, tuple[Any, bool]] = {}


class _Pickler(pickle.Pickler):
    """A pickler that writes references as persistent IDs.

    In the slow pass, it also tries each object without a form on its own, and keeps the ones that pickle cannot copy.
    """

    def __init__(self, file: io.BytesIO, value_format: "ValueFormat", value: _Value, slow: bool) -> None:
        super().__init__(file, protocol=value_format.pickle_protocol)
        self._format = value_format
        self._value = value
        self._slow = slow
        # The texts of the references that this pickle holds.
        self.written: set[str] = set()

    def persistent_id(self, obj: Any) -> Any:
        reference = self._format._persistent_id(obj, self._value, self._slow)
        if reference is not None:
            self.written.add(reference[REF_KEY])
        return reference


class _Unpickler(pickle.Unpickler):
    """An unpickler that turns each persistent ID into what its reference stands for."""

    def __init__(self, file: io.BytesIO, references: References, value: _Value) -> None:
        super().__init__(file)
        self._references = references
        self._value = value

    def persistent_load(self, pid: Any) -> Any:
        if type(pid) is not dict or REF_KEY not in pid:
            raise pickle.UnpicklingError(f"A persistent ID is a reference, not {pid!r}.")
        return _resolve(self._references, pid, self._value)


def _references_in(encoded: Any) -> set[str]:
    """The texts of the references in ``encoded``, a value in its JSON form."""
    found: set[str] = set()
    pending = [encoded]
    while pending:
        item = pending.pop()
        if type(item) is list:
            pending += item
        elif type(item) is dict:
            if REF_KEY in item:
                found.add(item[REF_KEY])
            else:
                pending += item.values()
    return found


def _resolve(references: References | None, data: dict[str, Any], value: _Value) -> Any:
    ref = data[REF_KEY]
    if references is None or type(ref) is not str:
        raise UnknownReferenceError(ref)
    return references.resolve(data, value.carried)


@dataclasses.dataclass(frozen=True)
class ValueFormat:
    """The value format of one session: the agreed pickle protocol, or ``None``, the further dict types, and the
    references of the session, if it has any.

    ``dict_types`` are types that travel as dicts, such as Robot Framework's ``DotDict``; they arrive as plain
    dicts. ``declared`` is the Python type hint of the place of a value, or ``NOT_DECLARED``.
    """

    pickle_protocol: int | None = None
    dict_types: tuple[type, ...] = ()
    references: References | None = None

    @property
    def pickles(self) -> bool:
        return self.pickle_protocol is not None

    def encode(self, value: Any, declared: Any = NOT_DECLARED) -> Any:
        state = _Value()
        try:
            encoded = self._encode_whole(value, declared, state)
        except BaseException:
            if self.references is not None and state.carried:
                self.references.discard(state.carried)
            raise
        if self.references is not None and state.carried:
            # Only the references that the value holds count: an attempt that was given up may have kept others.
            sent = state.pickled if type(encoded) is dict and PICKLED_KEY in encoded else _references_in(encoded)
            unsent = {text: kept for text, kept in state.carried.items() if text not in sent}
            if unsent:
                self.references.discard(unsent)
            if len(unsent) < len(state.carried):
                self.references.count({text: kept for text, kept in state.carried.items() if text in sent})
        return encoded

    def decode(self, data: Any, declared: Any = NOT_DECLARED) -> Any:
        state = _Value()
        try:
            if type(data) is dict and PICKLED_KEY in data:
                if not self.pickles:
                    raise PickleNotAgreedError
                return self._unpickle(bytes.fromhex(data[PICKLED_KEY]), state)
            return self._decode(data, declared, state)
        finally:
            # Also when decoding fails: the other side counted the value when it sent it.
            if self.references is not None and state.carried:
                self.references.count(state.carried)

    # --- encoding ---------------------------------------------------------------------------------------------

    def _encode_whole(self, value: Any, declared: Any, state: _Value) -> Any:
        try:
            return self._encode(value, declared, state)
        except _NeedsPickleError:
            pass
        # Outside the handler, so that a failure has no context that holds the parts of the value.
        return self._pickle(value, state)

    def _pickle(self, value: Any, state: _Value) -> Any:
        """``value`` as one pickle, with the references in it as persistent IDs; a reference if it is one itself.

        A pickle is only ever a whole value, since it is only unpacked at the top level. The fast pass pickles the
        value once; only if that fails, the slow pass decides for each object without a form whether it stays on the
        server as a whole.
        """
        references = self.references
        if references is None:
            return {PICKLED_KEY: pickle.dumps(value, protocol=self.pickle_protocol).hex()}
        try:
            return {PICKLED_KEY: self._dump(value, state, slow=False).hex()}
        except Exception:
            pass
        if references.keeps and self._stays_whole(value, state):
            return self._keep(value, state)
        return {PICKLED_KEY: self._dump(value, state, slow=True).hex()}

    def _dump(self, value: Any, state: _Value, slow: bool) -> bytes:
        if not slow and not state.found:
            # Nothing that needs a persistent ID so far: a value that travels without references costs what it did.
            raw = pickle.dumps(value, protocol=self.pickle_protocol)
            state.pickled = set()
            return raw
        file = io.BytesIO()
        pickler = _Pickler(file, self, state, slow)
        pickler.dump(value)
        state.pickled = pickler.written
        return file.getvalue()

    def _persistent_id(self, obj: Any, state: _Value, slow: bool) -> Any:
        found = state.found.get(id(obj))
        if found is not None:
            return found[1]
        references = self.references
        assert references is not None
        reference = references.reference_of(obj)
        if reference is not None:
            return reference
        if slow and references.keeps and self._stays_whole(obj, state):
            return self._keep(obj, state)
        return None

    def _stays_whole(self, obj: Any, state: _Value) -> bool:
        """With pickles, whether ``obj`` stays on the server as a whole.

        So does an object without a form that pickle fails on itself, or whose class leaves its pickling to pickle's
        default and that pickle cannot copy on its own: such an object is usually the handle itself, and a copy of it
        would be no use. An object whose class defines its own pickling is a value: pickle copies it as the class says,
        and only its parts that pickle cannot copy stay on the server.
        """
        if self._has_form(obj):
            return False
        if self._cannot_reduce(obj):
            return True
        return not _defines_own_pickling(type(obj)) and not self._pickles_alone(obj, state)

    def _keep(self, value: Any, state: _Value) -> dict[str, Any]:
        references = self.references
        assert references is not None
        reference = references.keep(value, state.carried)
        state.found[id(value)] = (value, reference)
        return reference

    def _has_form(self, value: Any) -> bool:
        """Whether ``value`` is plain JSON or of a kind with a form, which is taken apart instead of kept whole."""
        kind = type(value)
        return (
            kind in _JSON_KINDS
            or kind in self.dict_types
            or isinstance(value, pathlib.Path)
            or _is_built_from_typed_json(kind)
        )

    def _cannot_reduce(self, value: Any) -> bool:
        """The cheap check: whether pickle fails on ``value`` itself, as for an extension type without pickle support.

        Pickle copies functions and classes by their names, and the types of ``copyreg`` through their reducers,
        whatever their ``__reduce_ex__`` does.
        """
        kind = type(value)
        if kind is types.FunctionType or isinstance(value, type) or kind in copyreg.dispatch_table:
            return False
        try:
            value.__reduce_ex__(self.pickle_protocol)
        except Exception:
            # Usually a TypeError; a class's own pickling may refuse with any error, as ctypes does with a ValueError.
            return True
        return False

    def _pickles_alone(self, value: Any, state: _Value) -> bool:
        """Whether pickle copies ``value`` on its own, tried once per object of a value."""
        known = state.trials.get(id(value))
        if known is not None:
            return known[1]
        try:
            pickle.dumps(value, protocol=self.pickle_protocol)
            copies = True
        except Exception:
            copies = False
        state.trials[id(value)] = (value, copies)
        return copies

    def _is_dict(self, value: Any) -> bool:
        return type(value) is dict or type(value) in self.dict_types

    def _encode(self, value: Any, declared: Any, state: _Value) -> Any:
        kind = type(value)
        if value is None or kind is str or kind is bool or kind is int or (kind is float and math.isfinite(value)):
            return value
        references = self.references
        if references is not None:
            reference = references.reference_of(value)
            if reference is not None:
                state.found[id(value)] = (value, reference)
                return reference
        fixed = _fixed(declared)
        if kind is list:
            return [self._encode(item, _item_hint(fixed, list), state) for item in value]
        if self._is_dict(value) and all(type(key) is str for key in value) and not _has_marker(value):
            return {key: self._encode(item, _item_hint(fixed, dict), state) for key, item in value.items()}
        if fixed is not NOT_DECLARED:
            form = self._declared_form(value, fixed, state)
            if form is not _NO_FORM:
                return form
        keeps = references is not None and references.keeps
        if self.pickles:
            if keeps and not self._has_form(value) and self._cannot_reduce(value):
                # The cheap check: an object that pickle fails on itself stays on the server at once.
                return self._keep(value, state)
            raise _NeedsPickleError
        if keeps and not self._has_form(value):
            # Without pickles, whatever is neither plain JSON nor typed JSON stays on the server.
            return self._keep(value, state)
        try:
            return self._tagged(value, state)
        except ValueCannotTravelError:
            if not keeps:
                raise
        # Such as a dict with the key of a marker, which no typed JSON holds either.
        return self._keep(value, state)

    def _declared_form(self, value: Any, fixed: Any, state: _Value) -> Any:
        """The form of ``value`` for the declared type ``fixed``, or ``_NO_FORM`` if it is not of that type."""
        cls, arguments = _class_and_arguments(fixed)
        if not isinstance(cls, type):
            return _NO_FORM
        kind = type(value)
        if cls is pathlib.Path:
            return value.as_posix() if isinstance(value, pathlib.Path) else _NO_FORM
        if cls is dict and self._is_dict(value):
            kind = dict
        if kind is not cls:
            return _NO_FORM
        if _is_dataclass_type(cls):
            field_hints = _hints(cls)
            return {
                field.name: self._encode(getattr(value, field.name), field_hints.get(field.name, NOT_DECLARED), state)
                for field in dataclasses.fields(value)
            }
        if _is_named_tuple_type(cls):
            field_hints = _hints(cls)
            return [
                self._encode(item, field_hints.get(name, NOT_DECLARED), state)
                for name, item in zip(value._fields, value)
            ]
        if _is_enum_type(cls):
            return value.name
        if cls is float:
            return "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity")
        if cls is tuple:
            if len(arguments) == 2 and arguments[1] is Ellipsis:
                item_hints: list[Any] = [arguments[0]] * len(value)
            elif arguments and arguments != ((),):
                item_hints = list(arguments)
            else:
                item_hints = [NOT_DECLARED] * len(value)
            return [self._encode(item, hint, state) for item, hint in zip(value, item_hints, strict=False)]
        if cls is set or cls is frozenset:
            item = arguments[0] if arguments else NOT_DECLARED
            return [self._encode(member, item, state) for member in value]
        if cls is dict or cls is OrderedDict:
            key_hint, value_hint = arguments if len(arguments) == 2 else (NOT_DECLARED, NOT_DECLARED)
            if all(type(key) is str for key in value):
                if _has_marker(value):
                    return _NO_FORM
                return {key: self._encode(item, value_hint, state) for key, item in value.items()}
            return [
                [self._encode(key, key_hint, state), self._encode(item, value_hint, state)]
                for key, item in value.items()
            ]
        if cls in (datetime.datetime, datetime.date, datetime.time):
            return value.isoformat()
        if cls is datetime.timedelta:
            return value.total_seconds()
        if cls is decimal.Decimal or cls is uuid.UUID:
            return str(value)
        if cls is bytes or cls is bytearray:
            return base64.b64encode(value).decode("ascii")
        return _NO_FORM

    def _tagged(self, value: Any, state: _Value) -> Any:
        """``value`` as typed JSON that names its type, where its place declares none and no pickles are agreed."""
        cls = pathlib.Path if isinstance(value, pathlib.Path) else type(value)
        if self._is_dict(value):
            cls = dict
        form = self._declared_form(value, cls, state) if _is_built_from_typed_json(cls) else _NO_FORM
        if form is _NO_FORM:
            name = type_name(type(value))
            raise ValueCannotTravelError(f"A value of type {name!r} is not JSON, and no pickles are agreed.", name)
        if _is_dataclass_type(cls):
            return {TYPE_KEY: type_name(cls), **typing.cast(dict[str, Any], form)}
        return {TYPE_KEY: type_name(cls), VALUE_KEY: form}

    # --- decoding ---------------------------------------------------------------------------------------------

    def _unpickle(self, raw: bytes, state: _Value) -> Any:
        if self.references is None:
            return pickle.loads(raw)
        return _Unpickler(io.BytesIO(raw), self.references, state).load()

    def _decode(self, data: Any, declared: Any, state: _Value) -> Any:
        if data is None:
            return None
        if type(data) is dict:
            if REF_KEY in data:
                # Before any declared type: a reference stands for an object, whatever the place declares.
                return _resolve(self.references, data, state)
            if TYPE_KEY in data:
                return self._decode_tagged(data, state)
            if PICKLED_KEY in data:
                raise ValueDoesNotFitError("pickle", data, "a pickle only travels as a whole value")
        fixed = _fixed(declared)
        if fixed is not NOT_DECLARED:
            built = self._decode_declared(data, fixed, state)
            if built is not _NO_FORM:
                return built
        if type(data) is list:
            return [self._decode(item, NOT_DECLARED, state) for item in data]
        if type(data) is dict:
            return {key: self._decode(item, NOT_DECLARED, state) for key, item in data.items()}
        return data

    def _decode_tagged(self, data: dict[str, Any], state: _Value) -> Any:
        name = data[TYPE_KEY]
        if type(name) is not str:
            raise ValueDoesNotFitError(repr(name), data, "the name of a type is a text")
        try:
            cls = resolve_type_name(name)
        except LookupError as error:
            raise ValueDoesNotFitError(name, data, f"it cannot be imported: {error}") from None
        if not _is_built_from_typed_json(cls):
            raise ValueDoesNotFitError(
                name, data, "typed JSON builds only dataclasses, enums, named tuples and the types of the protocol"
            )
        if _is_dataclass_type(cls):
            return self._decode_dataclass({key: item for key, item in data.items() if key != TYPE_KEY}, cls, state)
        if VALUE_KEY not in data:
            raise ValueDoesNotFitError(name, data, f"its form is missing in the key {VALUE_KEY!r}")
        built = self._decode_declared(data[VALUE_KEY], cls, state)
        return data[VALUE_KEY] if built is _NO_FORM else built

    def _decode_declared(self, data: Any, fixed: Any, state: _Value) -> Any:
        """The value of ``data`` for the declared type ``fixed``, or ``_NO_FORM`` if that type builds nothing."""
        cls, arguments = _class_and_arguments(fixed)
        if not isinstance(cls, type):
            return _NO_FORM
        if issubclass(cls, UnresolvedType):
            raise ValueDoesNotFitError(cls.type_name, data, f"it cannot be imported: {cls.reason}")
        name = type_name(cls)

        def does_not_fit(reason: str) -> ValueDoesNotFitError:
            return ValueDoesNotFitError(name, data, reason)

        if cls is list or cls is dict:
            # Plain JSON kinds: a form that is no list or dict stays as it is.
            return self._decode_container(data, cls, arguments, state)
        if cls is float:
            return _NON_FINITE[data] if type(data) is str and data in _NON_FINITE else _NO_FORM
        if not _is_built_from_typed_json(cls):
            return _NO_FORM
        if _is_dataclass_type(cls):
            if type(data) is not dict:
                raise does_not_fit("its form is an object with its fields")
            return self._decode_dataclass(data, cls, state)
        if _is_named_tuple_type(cls):
            named_tuple: Any = cls
            fields: tuple[str, ...] = named_tuple._fields
            if type(data) is not list or len(data) != len(fields):
                raise does_not_fit(f"its form is an array of {len(fields)} items")
            field_hints = _hints(cls)
            items = (
                self._decode(item, field_hints.get(field, NOT_DECLARED), state) for field, item in zip(fields, data)
            )
            return named_tuple(*items)
        if _is_enum_type(cls):
            if type(data) is not str:
                raise does_not_fit("its form is the name of a member")
            try:
                return typing.cast(type[enum.Enum], cls)[data]
            except KeyError:
                raise does_not_fit(f"{name} has no member {data!r}") from None
        if cls is tuple or cls is set or cls is frozenset:
            if type(data) is not list:
                raise does_not_fit("its form is an array")
            if cls is tuple and len(arguments) == 2 and arguments[1] is Ellipsis:
                hints_of_items: list[Any] = [arguments[0]] * len(data)
            elif cls is tuple and arguments and arguments != ((),):
                if len(arguments) != len(data):
                    raise does_not_fit(f"its form is an array of {len(arguments)} items")
                hints_of_items = list(arguments)
            else:
                hints_of_items = [arguments[0] if arguments else NOT_DECLARED] * len(data)
            return cls(self._decode(item, hint, state) for item, hint in zip(data, hints_of_items))
        if cls is OrderedDict:
            built = self._decode_container(data, dict, arguments, state)
            if built is _NO_FORM:
                raise does_not_fit("its form is an object or an array of pairs")
            return OrderedDict(built)
        if type(data) is not str and cls is not datetime.timedelta:
            raise does_not_fit("its form is a text")
        try:
            if cls is datetime.datetime:
                return datetime.datetime.fromisoformat(data)
            if cls is datetime.date:
                return datetime.date.fromisoformat(data)
            if cls is datetime.time:
                return datetime.time.fromisoformat(data)
            if cls is datetime.timedelta:
                if type(data) not in (int, float):
                    raise does_not_fit("its form is a number of seconds")
                return datetime.timedelta(seconds=typing.cast(float, data))
            if cls is decimal.Decimal:
                return decimal.Decimal(data)
            if cls is uuid.UUID:
                return uuid.UUID(data)
            if cls is bytes or cls is bytearray:
                return cls(base64.b64decode(data, validate=True))
            if cls is pathlib.Path:
                return pathlib.Path(data)
        except (ValueError, decimal.InvalidOperation, binascii.Error) as error:
            if isinstance(error, ValueDoesNotFitError):
                raise
            raise does_not_fit(str(error) or type(error).__name__) from None
        return _NO_FORM

    def _decode_container(self, data: Any, cls: type, arguments: tuple[Any, ...], state: _Value) -> Any:
        if cls is list:
            if type(data) is not list:
                return _NO_FORM
            item = arguments[0] if arguments else NOT_DECLARED
            return [self._decode(member, item, state) for member in data]
        key_hint, value_hint = arguments if len(arguments) == 2 else (NOT_DECLARED, NOT_DECLARED)
        if type(data) is dict:
            return {key: self._decode(item, value_hint, state) for key, item in data.items()}
        if type(data) is list and all(type(pair) is list and len(pair) == 2 for pair in data):
            return {self._decode(key, key_hint, state): self._decode(item, value_hint, state) for key, item in data}
        return _NO_FORM

    def _decode_dataclass(self, data: dict[str, Any], cls: type, state: _Value) -> Any:
        name = type_name(cls)
        fields = dataclasses.fields(cls)
        known = {field.name for field in fields}
        for key in data:
            if key not in known:
                raise ValueDoesNotFitError(name, data, f"it has no field {key!r}")
        for field in fields:
            required = field.default is dataclasses.MISSING and field.default_factory is dataclasses.MISSING
            if field.init and required and field.name not in data:
                raise ValueDoesNotFitError(name, data, f"missing field {field.name!r}")
        hints = _hints(cls)
        arguments = {
            field.name: self._decode(data[field.name], hints.get(field.name, NOT_DECLARED), state)
            for field in fields
            if field.init and field.name in data
        }
        try:
            return cls(**arguments)
        except (TypeError, ValueError) as error:
            raise ValueDoesNotFitError(name, data, str(error)) from None
