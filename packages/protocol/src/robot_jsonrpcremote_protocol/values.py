"""The value format of the Robot protocol: how keyword arguments and return values travel.

A value that JSON holds travels as plain JSON. A value of a supported kind, such as a dataclass, an enum or a
``datetime``, travels as typed JSON in the form of its type where its place declares that type; where its place
declares none, it travels as a pickle of the whole value if both sides read pickles, and otherwise as typed JSON
that names its type in the key ``__type__``. Client and server have the same classes installed, in the same
modules, so a class needs no description of its own: the name of its module and its qualified name are enough.

A class can state its own form: it defines ``__json_form__(self)``, which gives the form, and the class method
``__from_json_form__(cls, form)``, which builds an object from it (see ``HasJsonForm``). Its parts travel like the
fields of a dataclass.

An object that cannot travel as a value stays on the side that keeps objects, the server, which sends a reference to
it in the key ``__ref__`` instead: without pickles, any object that is neither plain JSON nor typed JSON, and with
pickles, an object that pickle cannot copy. Inside a pickle, a reference is a persistent ID. The other side gets a
stand-in for the object, which travels back as its reference.
"""

import base64
import binascii
import collections
import contextlib
import copyreg
import dataclasses
import datetime
import decimal
import enum
import importlib
import inspect
import io
import math
import pathlib
import pickle
import types
import typing
import uuid
import weakref
import zoneinfo
from collections import OrderedDict
from collections.abc import Callable, Container, Mapping
from typing import Any, Final, Literal, NotRequired, Protocol, Self, TypedDict, overload

from typing_extensions import TypeForm, TypeIs, get_type_hints, is_protocol, is_typeddict

if typing.TYPE_CHECKING:
    from _typeshed import DataclassInstance

__all__ = [
    "NOT_DECLARED",
    "PICKLED_KEY",
    "REF_HASH_KEY",
    "REF_KEY",
    "REF_METHODS_KEY",
    "REF_OPERATIONS_KEY",
    "REF_REPR_KEY",
    "REF_TYPE_KEY",
    "TYPE_KEY",
    "VALUE_KEY",
    "HasJsonForm",
    "JsonValue",
    "PickleNotAgreedError",
    "ReferenceForm",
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
# The keys that a reference from the server carries for the client: the name of the class, a text that shows the
# object, its hash or null, the operations of its class, and the names of the public methods of its class.
REF_TYPE_KEY: Final = "type"
REF_REPR_KEY: Final = "repr"
REF_HASH_KEY: Final = "hash"
REF_OPERATIONS_KEY: Final = "operations"
REF_METHODS_KEY: Final = "methods"


# A reference: the text that the server issued for an object, and, from the server, what the client knows of the
# object without asking. A client sends back the text alone.
ReferenceForm = TypedDict(
    "ReferenceForm",
    {
        "__ref__": str,
        "type": NotRequired[str],
        "repr": NotRequired[str],
        "hash": NotRequired[int | None],
        "operations": NotRequired[list[str]],
        "methods": NotRequired[list[str]],
    },
)

# A value as it travels: JSON. A reference travels as an object of the form ``ReferenceForm``.
type JsonValue = bool | int | float | str | list[JsonValue] | dict[str, JsonValue] | None


class HasJsonForm[F](Protocol):
    """A class that states its own form: ``F`` is what ``__json_form__`` gives and ``__from_json_form__`` takes.

    The form is JSON whose parts can be any values that travel: typed values, values of other classes with a form,
    and objects that stay on the server. ``__from_json_form__`` gets the form as the other side sent it, with its parts
    decoded, so it checks what it gets and raises an exception for a form that it does not accept.
    """

    def __json_form__(self) -> F: ...

    @classmethod
    def __from_json_form__(cls, form: F) -> Self: ...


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

    def __init__(self, type_name: str, value: object, reason: str) -> None:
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

    def __init__(self, ref: object) -> None:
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
    "slice": slice,
}
_NAMES_OF_TYPES: Final[dict[type, str]] = {cls: name for name, cls in _NAMED_TYPES.items()}

# The pure paths, which exist on every system. Their names are those of classes, such as ``pathlib.PurePath``.
_PURE_PATHS: Final = (pathlib.PurePath, pathlib.PurePosixPath, pathlib.PureWindowsPath)
# The classes of the values of pure paths: ``PurePath`` makes one of these.
_PURE_PATH_VALUES: Final = (pathlib.PurePosixPath, pathlib.PureWindowsPath)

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
    if cls in _PURE_PATHS:
        # By pathlib, which has them on every version: Python 3.13 defines them in pathlib._local.
        return f"pathlib.{cls.__qualname__}"
    if cls.__module__ == "builtins":
        return cls.__qualname__
    return f"{cls.__module__}.{cls.__qualname__}"


def resolve_type_name(name: str) -> object:
    """What ``name`` names, as ``type_name`` writes it, usually a class; raises ``LookupError`` if there is nothing.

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
            found: object = importlib.import_module(module_name)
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


def _is_dataclass_type(cls: object) -> "TypeIs[type[DataclassInstance]]":
    return isinstance(cls, type) and dataclasses.is_dataclass(cls)


def _is_named_tuple_type(cls: object) -> bool:
    return isinstance(cls, type) and issubclass(cls, tuple) and hasattr(cls, "_fields")


def _is_enum_type(cls: object) -> TypeIs[type[enum.Enum]]:
    return isinstance(cls, type) and issubclass(cls, enum.Enum)


def _has_own_form(cls: object) -> TypeIs[type[HasJsonForm[Any]]]:
    """Whether ``cls`` states its own form, with both methods of the form protocol.

    ``Any``: the form is whatever the class states, which only the class knows. A protocol that names the methods
    builds nothing: no value is of it.
    """
    return (
        isinstance(cls, type)
        and not is_protocol(cls)
        and callable(getattr(cls, "__json_form__", None))
        and callable(getattr(cls, "__from_json_form__", None))
    )


def _is_built_from_typed_json(cls: object) -> bool:
    """Whether typed JSON builds values of ``cls``: the kinds that have a form."""
    return (
        _is_dataclass_type(cls)
        or _is_named_tuple_type(cls)
        or _is_enum_type(cls)
        or cls in _NAMES_OF_TYPES
        or cls in _PURE_PATHS
        or _has_own_form(cls)
    )


def _form_of[F](value: HasJsonForm[F]) -> F:
    """The form that the class of ``value`` states for it; a ``TypeError`` that names the class if it fails."""
    try:
        return value.__json_form__()
    except Exception as error:
        name = type_name(type(value))
        raise TypeError(f"The form of a value of {name!r} cannot be made: {type(error).__name__}: {error}") from None


def _flag_form(value: enum.Flag) -> str:
    """The form of a value of a flag: the name of its member, or else the names of the members that it holds joined by
    ``|``, followed by the bits that no member names as one decimal number, such as ``"R|X"`` or ``"X|8"``.

    A value without bits is ``""`` unless a member names it. The form is made here rather than taken from ``name``, so
    that it does not depend on the version of Python.
    """
    cls = type(value)
    name = value.name
    if name is not None and cls.__members__.get(name) is value:
        return name
    parts: list[str] = []
    known = 0
    for member in value:
        parts.append(str(member.name))
        known |= member.value
    unknown = value.value & ~known
    if unknown:
        parts.append(str(unknown))
    return "|".join(parts)


def _flag_from_form[F: enum.Flag](cls: type[F], form: str) -> F:
    """The value of the flag ``cls`` for its form; a ``ValueError`` that names a part that is no member or bits that
    the flag refuses.
    """
    value = cls(0)
    if not form:
        return value
    for part in form.split("|"):
        if part in cls.__members__:
            value |= cls[part]
        elif part.isascii() and part.isdecimal():
            try:
                value |= cls(int(part))
            except ValueError:
                raise ValueError(f"{type_name(cls)} has no bits {part}") from None
        else:
            raise ValueError(f"{type_name(cls)} has no member {part!r}")
    return value


def _datetime_form(value: datetime.datetime) -> str:
    """The form of a ``datetime``: its ISO 8601 text, and for a ``ZoneInfo`` the key of the zone in brackets after the
    offset, as RFC 9557 writes it, such as ``"2025-01-01T12:00:00+01:00[Europe/Berlin]"``.
    """
    zone = value.tzinfo
    if isinstance(zone, zoneinfo.ZoneInfo) and zone.key:
        return f"{value.isoformat()}[{zone.key}]"
    return value.isoformat()


def _datetime_from_form(form: str) -> datetime.datetime:
    """The ``datetime`` of its form: at the same instant in the zone that the brackets name, with its ``fold``.

    Where this side has no zone of that key, as on Windows without ``tzdata``, the ``datetime`` keeps the offset.
    """
    if not form.endswith("]"):
        return datetime.datetime.fromisoformat(form)
    text, bracket, key = form[:-1].rpartition("[")
    if not bracket:
        raise ValueError(f"a time zone starts with '[': {form!r}")
    value = datetime.datetime.fromisoformat(text)
    if value.tzinfo is None:
        raise ValueError(f"a time zone follows an offset: {form!r}")
    try:
        zone = zoneinfo.ZoneInfo(key)
    except (LookupError, ValueError, OSError):
        return value
    return value.astimezone(zone)


def _from_form[C: HasJsonForm[Any]](cls: type[C], form: object) -> C:
    """Builds an object of ``cls`` from its form; what a pickle calls for an object that it holds by its form."""
    return cls.__from_json_form__(form)


def _is_flattened(cls: object) -> bool:
    """Whether the fields of a value of ``cls`` sit next to ``__type__``, as those of a dataclass do."""
    return _is_dataclass_type(cls) and not _has_own_form(cls)


def _is_a(value: object, hint: object) -> bool:
    """Whether ``value`` is of the type ``hint``, as far as a hint can be checked at run time.

    A hint that cannot be checked, such as a type variable, a forward reference, a ``TypedDict`` or a protocol that
    is not ``runtime_checkable``, takes any value. As in Python's typing, an ``int`` is also a ``float``.
    """
    if hint is Any or hint is object or hint is NOT_DECLARED:
        return True
    if hint is None or hint is type(None):
        return value is None
    origin, arguments = typing.get_origin(hint), typing.get_args(hint)
    if origin is typing.Annotated:
        return _is_a(value, arguments[0])
    if origin in (typing.Union, types.UnionType):
        return any(_is_a(value, member) for member in arguments)
    if origin is Literal:
        return any(type(value) is type(member) and value == member for member in arguments)
    if hint is float:
        return isinstance(value, (int, float))
    cls = origin if origin is not None else hint
    if not isinstance(cls, type):
        return True
    try:
        if not isinstance(value, cls):
            return False
    except TypeError:
        return True
    if not arguments or _is_named_tuple_type(cls):
        return True
    if isinstance(value, tuple) and issubclass(cls, tuple):
        # ``tuple[A, B]`` declares an item for each place, ``tuple[A, ...]`` one for all.
        if len(arguments) == 2 and arguments[1] is Ellipsis:
            return all(_is_a(item, arguments[0]) for item in value)
        if arguments == ((),):
            return not value
        return len(value) == len(arguments) and all(_is_a(item, hint) for item, hint in zip(value, arguments))
    if isinstance(value, Mapping) and len(arguments) == 2:
        return all(_is_a(key, arguments[0]) and _is_a(item, arguments[1]) for key, item in value.items())
    if isinstance(value, (list, tuple, set, frozenset)):
        return all(_is_a(item, arguments[0]) for item in value)
    return True


def _hint_name(hint: object) -> str:
    """The name of a declared type in a message, as the library definition writes it where it can."""
    if isinstance(hint, type):
        return type_name(hint)
    return str(hint).replace("typing.", "")


# The caches by class hold their classes weakly: a server may see a class made at run time for each object.
_HINTS: Final[weakref.WeakKeyDictionary[type, dict[str, object]]] = weakref.WeakKeyDictionary()

# The methods by which a class says itself how pickle copies its objects, with those of ``object``.
_OBJECT_PICKLING: Final = tuple(
    (name, getattr(object, name, None))
    for name in ("__reduce__", "__reduce_ex__", "__getstate__", "__getnewargs__", "__getnewargs_ex__")
)
_OWN_PICKLING: Final[weakref.WeakKeyDictionary[type, bool]] = weakref.WeakKeyDictionary()


def _defines_own_pickling(cls: type) -> bool:
    """Whether ``cls`` says itself how pickle copies its objects, instead of pickle's default for any object."""
    own = _OWN_PICKLING.get(cls)
    if own is None:
        own = cls in copyreg.dispatch_table or any(
            getattr(cls, name, None) is not default for name, default in _OBJECT_PICKLING
        )
        _OWN_PICKLING[cls] = own
    return own


def _hints(cls: type) -> dict[str, object]:
    """The type hints of the fields of ``cls``, kept once resolved; none if they cannot be resolved.

    ``typing_extensions`` drops ``ReadOnly`` with the other markers also on Python 3.12, where ``typing`` keeps it.
    """
    hints = _HINTS.get(cls)
    if hints is None:
        try:
            hints = get_type_hints(cls)
        except Exception:
            hints = {}
        _HINTS[cls] = hints
    return hints


def _fixed(hint: object) -> object:
    """The type that ``hint`` fixes, or ``NOT_DECLARED``.

    A union fixes only its one member other than ``None``. A protocol fixes none: a value of any class can be one.
    """
    if hint is NOT_DECLARED or hint is Any:
        return NOT_DECLARED
    origin = typing.get_origin(hint)
    if origin in (typing.Union, types.UnionType):
        members = [member for member in typing.get_args(hint) if member is not type(None)]
        return _fixed(members[0]) if len(members) == 1 else NOT_DECLARED
    cls = origin if origin is not None else hint
    if isinstance(cls, type) and is_protocol(cls):
        return NOT_DECLARED
    return hint


def _class_and_arguments(hint: object) -> tuple[object, tuple[object, ...]]:
    origin = typing.get_origin(hint)
    return (origin if origin is not None else hint), typing.get_args(hint)


def _is_subclass(cls: type, of: object) -> bool:
    """Whether ``cls`` is a subclass of the class ``of``; false where ``of`` refuses the check, as a ``TypedDict``,
    a protocol that is not ``runtime_checkable`` and one with data members do.
    """
    if not isinstance(of, type):
        return False
    try:
        return issubclass(cls, of)
    except TypeError:
        return False


def _key_hints(fixed: object) -> dict[str, object] | None:
    """The declared types of the keys if ``fixed`` is a ``TypedDict``, which declares a type for each of its keys
    rather than one for all its values.
    """
    cls, _ = _class_and_arguments(fixed)
    return _hints(cls) if isinstance(cls, type) and is_typeddict(cls) else None


def _item_hint(fixed: object, container: type) -> object:
    """The declared type of the items of a list or of the values of a dict, if ``fixed`` declares one."""
    cls, arguments = _class_and_arguments(fixed)
    if not arguments or not _is_subclass(container, cls):
        return NOT_DECLARED
    if container is dict:
        return arguments[1] if len(arguments) == 2 else NOT_DECLARED
    return arguments[0]


def _has_marker(value: Container[object]) -> bool:
    return PICKLED_KEY in value or TYPE_KEY in value or REF_KEY in value


class _NeedsPickleError(Exception):
    """A part of a value needs a pickle; the whole value is pickled then."""


class _NoForm(enum.Enum):
    """Returned by the declared paths when the declared type gives no form for the value."""

    NO_FORM = enum.auto()


_NO_FORM: Final = _NoForm.NO_FORM

# The types of the values that JSON holds.
_JSON_KINDS: Final = frozenset((type(None), str, bool, int, float, list, dict))


def _as_json(reference: ReferenceForm) -> dict[str, JsonValue]:
    """``reference`` as the JSON object that it travels as; it holds texts only."""
    return typing.cast(dict[str, JsonValue], reference)


def _texts(value: object) -> list[str] | None:
    """``value`` if it is a list of texts."""
    if type(value) is not list or not all(type(item) is str for item in value):
        return None
    return typing.cast(list[str], value)


def _reference_in(data: Mapping[str, object]) -> ReferenceForm:
    """The reference that ``data``, an object with the key ``__ref__``, stands for. A key of the server whose value
    is not of its type is left out, as a missing one, and a text of the reference that is none is unknown."""
    text = data[REF_KEY]
    if type(text) is not str:
        raise UnknownReferenceError(text)
    reference: ReferenceForm = {REF_KEY: text}
    kind = data.get(REF_TYPE_KEY)
    if type(kind) is str:
        reference[REF_TYPE_KEY] = kind
    shown = data.get(REF_REPR_KEY)
    if type(shown) is str:
        reference[REF_REPR_KEY] = shown
    hashed = data.get(REF_HASH_KEY)
    if type(hashed) is int:
        reference[REF_HASH_KEY] = hashed
    operations = _texts(data.get(REF_OPERATIONS_KEY))
    if operations is not None:
        reference[REF_OPERATIONS_KEY] = operations
    methods = _texts(data.get(REF_METHODS_KEY))
    if methods is not None:
        reference[REF_METHODS_KEY] = methods
    return reference


# The operations that a reference names if the class of its object has their special methods. The comparisons and the
# truth value are not named: every object has them.
_OPERATION_METHODS: Final = {
    "call": "__call__",
    "contains": "__contains__",
    "getitem": "__getitem__",
    "iter": "__iter__",
    "len": "__len__",
    "next": "__next__",
}


def _class_attribute(cls: type, name: str) -> object:
    """The attribute ``name`` as the classes of ``cls`` define it, in the order of its MRO; ``None`` if none does.

    Python looks up special methods so, and so does this, without running a descriptor and without the metaclass,
    whose ``__call__`` every class would otherwise seem to have.
    """
    for base in cls.__mro__:
        if name in base.__dict__:
            return base.__dict__[name]
    return None


_SHAPES: Final[weakref.WeakKeyDictionary[type, tuple[tuple[str, ...], tuple[str, ...]]]] = weakref.WeakKeyDictionary()


def _operations_and_methods(cls: type) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The operations of the objects of ``cls``, and the names of the public methods of ``cls``; once per class.

    A method is a routine that can be called, or a class method. A property, a getter of an extension type and a
    descriptor without ``__set__`` such as a cached property are attributes, not methods: the client reads their values.
    """
    known = _SHAPES.get(cls)
    if known is not None:
        return known
    operations = tuple(
        operation for operation, special in _OPERATION_METHODS.items() if _class_attribute(cls, special) is not None
    )
    methods = []
    for name in dir(cls):
        if name.startswith("_"):
            continue
        attribute = _class_attribute(cls, name)
        # ``isroutine`` takes any descriptor without ``__set__`` for a method, also one that is no callable, such as
        # a cached property; a class method is no callable itself, but bound to the class.
        routine = inspect.isroutine(attribute)
        if routine and (callable(attribute) or isinstance(attribute, classmethod)):
            methods.append(name)
    shape = _SHAPES[cls] = (operations, tuple(methods))
    return shape


def reference_to(text: str, value: object) -> ReferenceForm:
    """The reference with ``text`` that the side that keeps ``value`` sends: with the name of its class, its repr, its
    hash or ``None``, the operations of its class and the names of the public methods of its class."""
    cls = type(value)
    name = type_name(cls)
    try:
        shown = repr(value)
    except Exception:
        shown = f"<{name} object>"
    try:
        hashed: int | None = hash(value)
    except Exception:
        # Usually a TypeError: the class sets ``__hash__`` to ``None``.
        hashed = None
    operations, methods = _operations_and_methods(cls)
    return {
        REF_KEY: text,
        REF_TYPE_KEY: name,
        REF_REPR_KEY: shown,
        REF_HASH_KEY: hashed,
        REF_OPERATIONS_KEY: list(operations),
        REF_METHODS_KEY: list(methods),
    }


class References[C]:
    """The references of one session, which each side gives its value format.

    The side that keeps objects, the server, sends a reference instead of an object that cannot travel as a value, and
    gets the object back for it. The other side, the client, gets a stand-in for each reference, which travels back as
    that reference. This base keeps nothing and resolves no reference; each side overrides what it does.

    ``carried`` holds what a side carries for each reference of one value, ``C``, by the text of the reference, as
    the side adds it while it encodes or decodes that value: the server its entries, the client its remote objects.
    Once the value is done, the value format hands it to ``count``, so that a value counts once for each reference in
    it.
    """

    #: Whether this side keeps the objects that cannot travel as values, and sends references to them.
    keeps: bool = False

    def reference_of(self, value: object) -> ReferenceForm | None:
        """The reference that ``value`` travels as, if it is the stand-in for an object of the other side."""
        return None

    def keep(self, value: object, carried: dict[str, C]) -> ReferenceForm:
        """Keep ``value``, add it to ``carried``, and give the reference to it."""
        raise TypeError("this side keeps no objects")

    def resolve(self, data: ReferenceForm, carried: dict[str, C]) -> object:
        """What the reference ``data`` stands for; ``UnknownReferenceError`` if the session holds nothing for it."""
        raise UnknownReferenceError(data[REF_KEY])

    def count(self, carried: dict[str, C]) -> None:
        """A value that carried the references of ``carried`` was encoded in full, or decoded."""

    def discard(self, carried: dict[str, C]) -> None:
        """Encoding a value failed, so the references of ``carried`` count nothing for it."""

    def unread(self, texts: set[str]) -> None:
        """The references of ``texts`` came in a value that this side did not decode in full, so nothing that it
        carries counts them; the side that releases references releases them, once each."""


class _Value:
    """What one value that is encoded or decoded carries along, for its references."""

    __slots__ = ("carried", "found", "pickled", "trials")

    def __init__(self) -> None:
        # What the side carries for each reference; ``Any``: the value format only hands it to the references.
        self.carried: dict[str, Any] = {}
        # The texts of the references in the pickle that is sent, if the value is one.
        self.pickled: set[str] = set()
        # The references found so far while encoding, by the identity of their objects, with the objects.
        self.found: dict[int, tuple[object, ReferenceForm]] = {}
        # Whether pickle copies an object on its own, by the identity of the object, with the object.
        self.trials: dict[int, tuple[object, bool]] = {}


def _path_from_form(form: str) -> pathlib.Path:
    """The path of this system for ``form``, a path with ``/``: what a pickle calls for a path of any system."""
    return pathlib.Path(form)


def _reduce_path(path: pathlib.Path) -> tuple[Callable[[str], pathlib.Path], tuple[str]]:
    """A concrete path in a pickle: ``_path_from_form`` of its form with ``/``, as in typed JSON, so that the receiver
    builds the path of its own system. A pickle names no class of ``pathlib``: ``PosixPath`` and ``WindowsPath`` exist
    only on their own systems, and Python 3.13 keeps them and ``Path`` in ``pathlib._local``, which 3.12 and 3.14 do
    not have."""
    return (_path_from_form, (path.as_posix(),))


class _PathPickler(pickle.Pickler):
    """A pickler that writes the concrete paths of a system as paths of any system, and everything else as pickle
    does, with the reducers of ``copyreg`` registered also after this module was imported."""

    # ``Any``: what a reducer gives is pickle's to read.
    dispatch_table = collections.ChainMap[type, Callable[[Any], Any]](
        {pathlib.PosixPath: _reduce_path, pathlib.WindowsPath: _reduce_path}, copyreg.dispatch_table
    )


def _dumps(value: object, protocol: int | None) -> bytes:
    """``value`` as a pickle of ``_PathPickler``."""
    file = io.BytesIO()
    _PathPickler(file, protocol=protocol).dump(value)
    return file.getvalue()


class _Pickler(_PathPickler):
    """A pickler that writes references as persistent IDs.

    In the slow pass, it also tries each object without a form on its own, and keeps the ones that pickle cannot copy,
    and it pickles an object that pickle cannot copy but whose class states its own form by that form.
    """

    def __init__(self, file: io.BytesIO, value_format: "ValueFormat", value: _Value, slow: bool) -> None:
        super().__init__(file, protocol=value_format.pickle_protocol)
        self._format = value_format
        self._value = value
        self._slow = slow
        # The texts of the references that this pickle holds.
        self.written: set[str] = set()

    def persistent_id(self, obj: object) -> ReferenceForm | None:
        reference = self._format._persistent_id(obj, self._value, self._slow)
        if reference is not None:
            self.written.add(reference[REF_KEY])
        return reference

    def reducer_override(
        self, obj: object
    ) -> tuple[Callable[..., object], tuple[object, ...]] | types.NotImplementedType:
        # In the slow pass, an object that pickle cannot copy travels by its form, if its class states one.
        kind = type(obj)
        if self._slow and _has_own_form(kind) and self._format._cannot_reduce(obj):
            return (_from_form, (kind, _form_of(typing.cast(HasJsonForm[object], obj))))
        # mypy takes ``NotImplemented`` for ``Any`` outside the operator methods.
        return NotImplemented  # type: ignore[no-any-return]


class _Unpickler(pickle.Unpickler):
    """An unpickler that turns each persistent ID into what its reference stands for."""

    def __init__(self, file: io.BytesIO, references: References[Any], value: _Value) -> None:
        super().__init__(file)
        self._references = references
        self._value = value

    def persistent_load(self, pid: object) -> object:
        if type(pid) is not dict or REF_KEY not in pid:
            raise pickle.UnpicklingError(f"A persistent ID is a reference, not {pid!r}.")
        return _resolve(self._references, _reference_in(pid), self._value)


def _references_in(encoded: JsonValue) -> set[str]:
    """The texts of the references in ``encoded``, a value in its JSON form."""
    found: set[str] = set()
    pending: list[object] = [encoded]
    while pending:
        item = pending.pop()
        if type(item) is list:
            pending += item
        elif type(item) is dict:
            if REF_KEY in item:
                text = item[REF_KEY]
                if type(text) is str:
                    found.add(text)
            else:
                pending += item.values()
    return found


class _StandIn:
    """What a pickle that is only read for its references builds for any object: it takes any arguments and state."""

    def __init__(self, *args: object, **kwargs: object) -> None:
        pass

    def __setstate__(self, state: object) -> None:
        pass

    def __setitem__(self, key: object, value: object) -> None:
        pass

    def append(self, item: object) -> None:
        pass

    def extend(self, items: object) -> None:
        pass


class _ReferenceReader(pickle.Unpickler):
    """Reads a pickle for the texts of the references in it, without importing a module or building an object of
    a class: every class that the pickle names is a ``_StandIn``."""

    def __init__(self, file: io.BytesIO) -> None:
        super().__init__(file)
        self.texts: set[str] = set()

    def find_class(self, module_name: str, name: str) -> type:
        return _StandIn

    def persistent_load(self, pid: object) -> None:
        if type(pid) is dict and type(pid.get(REF_KEY)) is str:
            self.texts.add(pid[REF_KEY])


def _resolve(references: References[Any] | None, data: ReferenceForm, value: _Value) -> object:
    if references is None:
        raise UnknownReferenceError(data[REF_KEY])
    return references.resolve(data, value.carried)


@dataclasses.dataclass(frozen=True)
class ValueFormat:
    """The value format of one session: the agreed pickle protocol, or ``None``, the further dict types, and the
    references of the session, if it has any.

    ``dict_types`` are types that travel as dicts, such as Robot Framework's ``DotDict``; they arrive as plain
    dicts. ``declared`` is the type hint of the place of a value, such as ``Point`` or ``list[Point] | None``, or
    ``NOT_DECLARED``. ``references`` is ``References[Any]``: the value format does not look into what a side carries
    for a reference.
    """

    pickle_protocol: int | None = None
    dict_types: tuple[type, ...] = ()
    references: References[Any] | None = None

    @property
    def pickles(self) -> bool:
        return self.pickle_protocol is not None

    def encode(self, value: object, declared: TypeForm[object] | _NotDeclared = NOT_DECLARED) -> JsonValue:
        """``value`` as it travels, for the place that declares ``declared``."""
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

    @overload
    def decode(self, data: JsonValue, *, check: bool = True) -> object: ...

    @overload
    def decode[T](self, data: JsonValue, declared: TypeForm[T], *, check: Literal[True] = True) -> T: ...

    @overload
    def decode(
        self, data: JsonValue, declared: TypeForm[object] | _NotDeclared, *, check: Literal[False]
    ) -> object: ...

    def decode(
        self, data: JsonValue, declared: TypeForm[object] | _NotDeclared = NOT_DECLARED, *, check: bool = True
    ) -> object:
        """The value that ``data`` stands for, built by ``declared`` where that is a kind with a form.

        With ``check``, a value that is not of the declared type fails with ``ValueDoesNotFitError``, so that the
        caller gets what it declared. Without it, decoding leaves what it does not build as it arrived, and a
        reference gives what it stands for whatever the place declares: Robot Framework converts such values later,
        as client and server let it.
        """
        state = _Value()
        try:
            if type(data) is dict and PICKLED_KEY in data:
                if not self.pickles:
                    raise PickleNotAgreedError
                pickled = data[PICKLED_KEY]
                if type(pickled) is not str:
                    raise ValueDoesNotFitError("pickle", data, "a pickle is a text of hexadecimal digits")
                value = self._unpickle(bytes.fromhex(pickled), state)
            else:
                value = self._decode(data, declared, state)
        except BaseException:
            # The other side counted every reference in the value, also those that decoding did not reach.
            if self.references is not None:
                unread = self.references_in(data) - state.carried.keys()
                if unread:
                    self.references.unread(unread)
            raise
        finally:
            # Also when decoding fails: the other side counted the value when it sent it.
            if self.references is not None and state.carried:
                self.references.count(state.carried)
        if check and not _is_a(value, declared):
            raise ValueDoesNotFitError(_hint_name(declared), data, f"it is of type {type_name(type(value))!r}")
        return value

    def references_in(self, data: JsonValue) -> set[str]:
        """The texts of the references that ``data``, a value as it travels, holds, also inside a pickle, without
        decoding it: for the references of a value that this side does not decode in full, or not at all."""
        if type(data) is dict and PICKLED_KEY in data:
            pickled = data[PICKLED_KEY]
            if type(pickled) is not str:
                return set()
            try:
                reader = _ReferenceReader(io.BytesIO(bytes.fromhex(pickled)))
            except ValueError:
                return set()
            # What the pickle holds up to where it cannot be read, if it is broken.
            with contextlib.suppress(Exception):
                reader.load()
            return reader.texts
        return _references_in(data)

    # --- encoding ---------------------------------------------------------------------------------------------

    def _encode_whole(self, value: object, declared: object, state: _Value) -> JsonValue:
        try:
            return self._encode(value, declared, state)
        except _NeedsPickleError:
            pass
        # Outside the handler, so that a failure has no context that holds the parts of the value.
        return self._pickle(value, state)

    def _pickle(self, value: object, state: _Value) -> JsonValue:
        """``value`` as one pickle, with the references in it as persistent IDs; a reference if it is one itself.

        A pickle is only ever a whole value, since it is only unpacked at the top level. The fast pass pickles the
        value once; only if that fails, the slow pass decides for each object without a form whether it stays on the
        server as a whole.
        """
        references = self.references
        if references is None:
            return {PICKLED_KEY: _dumps(value, self.pickle_protocol).hex()}
        try:
            return {PICKLED_KEY: self._dump(value, state, slow=False).hex()}
        except Exception:
            pass
        if references.keeps and self._stays_whole(value, state):
            return _as_json(self._keep(value, state))
        return {PICKLED_KEY: self._dump(value, state, slow=True).hex()}

    def _dump(self, value: object, state: _Value, slow: bool) -> bytes:
        if not slow and not state.found:
            # Nothing that needs a persistent ID so far: a value that travels without references costs what it did.
            raw = _dumps(value, self.pickle_protocol)
            state.pickled = set()
            return raw
        file = io.BytesIO()
        pickler = _Pickler(file, self, state, slow)
        pickler.dump(value)
        state.pickled = pickler.written
        return file.getvalue()

    def _persistent_id(self, obj: object, state: _Value, slow: bool) -> ReferenceForm | None:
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

    def _stays_whole(self, obj: object, state: _Value) -> bool:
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

    def _keep(self, value: object, state: _Value) -> ReferenceForm:
        references = self.references
        assert references is not None
        reference = references.keep(value, state.carried)
        state.found[id(value)] = (value, reference)
        return reference

    def _has_form(self, value: object) -> bool:
        """Whether ``value`` is plain JSON or of a kind with a form, which is taken apart instead of kept whole."""
        kind = type(value)
        return (
            kind in _JSON_KINDS
            or kind in self.dict_types
            or isinstance(value, pathlib.Path)
            or _is_built_from_typed_json(kind)
        )

    def _cannot_reduce(self, value: object) -> bool:
        """The cheap check: whether pickle fails on ``value`` itself, as for an extension type without pickle support.

        Pickle copies functions and classes by their names, and the types of ``copyreg`` through their reducers,
        whatever their ``__reduce_ex__`` does.
        """
        kind = type(value)
        if kind is types.FunctionType or isinstance(value, type) or kind in copyreg.dispatch_table:
            return False
        try:
            value.__reduce_ex__(self.pickle_protocol if self.pickle_protocol is not None else pickle.HIGHEST_PROTOCOL)
        except Exception:
            # Usually a TypeError; a class's own pickling may refuse with any error, as ctypes does with a ValueError.
            return True
        return False

    def _pickles_alone(self, value: object, state: _Value) -> bool:
        """Whether pickle copies ``value`` on its own, tried once per object of a value."""
        known = state.trials.get(id(value))
        if known is not None:
            return known[1]
        try:
            _dumps(value, self.pickle_protocol)
            copies = True
        except Exception:
            copies = False
        state.trials[id(value)] = (value, copies)
        return copies

    def _is_dict(self, value: object) -> TypeIs[Mapping[Any, object]]:
        return type(value) is dict or type(value) in self.dict_types

    def _encode(self, value: object, declared: object, state: _Value) -> JsonValue:
        if value is None or type(value) is str or type(value) is bool or type(value) is int:
            return typing.cast(JsonValue, value)
        if type(value) is float and math.isfinite(value):
            return value
        kind = type(value)
        references = self.references
        if references is not None:
            reference = references.reference_of(value)
            if reference is not None:
                state.found[id(value)] = (value, reference)
                return _as_json(reference)
        fixed = _fixed(declared)
        if isinstance(value, list) and kind is list:
            return [self._encode(item, _item_hint(fixed, list), state) for item in value]
        if self._is_dict(value) and _has_text_keys(value) and not _has_marker(value):
            key_hints = _key_hints(fixed)
            if key_hints is not None:
                return {key: self._encode(item, key_hints.get(key, NOT_DECLARED), state) for key, item in value.items()}
            return {key: self._encode(item, _item_hint(fixed, dict), state) for key, item in value.items()}
        if fixed is not NOT_DECLARED:
            form = self._declared_form(value, fixed, state)
            if form is not _NO_FORM:
                if _has_own_form(kind) and (form is None or (type(form) is dict and _has_marker(form))):
                    # The receiver would read the form as what it is, not as the declared class: name the class.
                    return {TYPE_KEY: type_name(kind), VALUE_KEY: form}
                return form
        keeps = references is not None and references.keeps
        if self.pickles:
            if _has_own_form(kind) and self._cannot_reduce(value):
                # Pickle cannot copy it, but its form carries it, with pickles or without.
                return self._tagged(value, state)
            if keeps and not self._has_form(value) and self._cannot_reduce(value):
                # The cheap check: an object that pickle fails on itself stays on the server at once.
                return _as_json(self._keep(value, state))
            raise _NeedsPickleError
        if keeps and not self._has_form(value):
            # Without pickles, whatever is neither plain JSON nor typed JSON stays on the server.
            return _as_json(self._keep(value, state))
        try:
            return self._tagged(value, state)
        except ValueCannotTravelError:
            if not keeps:
                raise
        # Such as a dict with the key of a marker, which no typed JSON holds either.
        return _as_json(self._keep(value, state))

    def _declared_form(self, value: object, fixed: object, state: _Value) -> JsonValue | _NoForm:
        """The form of ``value`` for the declared type ``fixed``, or ``_NO_FORM`` if it is not of that type."""
        cls, arguments = _class_and_arguments(fixed)
        if not isinstance(cls, type):
            return _NO_FORM
        if cls is pathlib.Path:
            return value.as_posix() if isinstance(value, pathlib.Path) else _NO_FORM
        if cls in _PURE_PATHS:
            # A pure path itself: a concrete Path, which is a PurePath too, keeps its class as without a declared type.
            if isinstance(value, _PURE_PATH_VALUES) and type(value) in _PURE_PATH_VALUES:
                if cls is pathlib.PurePath or type(value) is cls:
                    return value.as_posix()
            return _NO_FORM
        if not (type(value) is cls or (cls is dict and self._is_dict(value))):
            return _NO_FORM
        if not _is_built_from_typed_json(cls):
            # A subclass of a kind with a form, such as a subclass of ``float``, which only the class could rebuild.
            return _NO_FORM
        # From here on, ``value`` is of the class ``cls`` itself; each branch states what that means for mypy.
        if _has_own_form(cls):
            # The class's own form comes first; its parts travel like the fields of a dataclass without types.
            return self._encode(_form_of(typing.cast(HasJsonForm[object], value)), NOT_DECLARED, state)
        if _is_dataclass_type(cls):
            field_hints = _hints(cls)
            return {
                field.name: self._encode(getattr(value, field.name), field_hints.get(field.name, NOT_DECLARED), state)
                for field in dataclasses.fields(cls)
            }
        if _is_named_tuple_type(cls) and isinstance(value, tuple):
            field_hints = _hints(cls)
            names: tuple[str, ...] = getattr(cls, "_fields")
            return [self._encode(item, field_hints.get(name, NOT_DECLARED), state) for name, item in zip(names, value)]
        if isinstance(value, enum.Flag):
            return _flag_form(value)
        if isinstance(value, enum.Enum):
            return value.name
        if isinstance(value, float):
            return "NaN" if math.isnan(value) else ("Infinity" if value > 0 else "-Infinity")
        if isinstance(value, tuple):
            if len(arguments) == 2 and arguments[1] is Ellipsis:
                item_hints: list[object] = [arguments[0]] * len(value)
            elif arguments and arguments != ((),):
                item_hints = list(arguments)
            else:
                item_hints = [NOT_DECLARED] * len(value)
            return [self._encode(item, hint, state) for item, hint in zip(value, item_hints, strict=False)]
        if isinstance(value, (set, frozenset)):
            item = arguments[0] if arguments else NOT_DECLARED
            return [self._encode(member, item, state) for member in value]
        if isinstance(value, slice):
            return [self._encode(part, NOT_DECLARED, state) for part in (value.start, value.stop, value.step)]
        if isinstance(value, Mapping):
            key_hint, value_hint = arguments if len(arguments) == 2 else (NOT_DECLARED, NOT_DECLARED)
            if _has_text_keys(value):
                if _has_marker(value):
                    return _NO_FORM
                return {key: self._encode(item, value_hint, state) for key, item in value.items()}
            return [
                [self._encode(key, key_hint, state), self._encode(item, value_hint, state)]
                for key, item in value.items()
            ]
        if cls in (datetime.datetime, datetime.date, datetime.time) and isinstance(
            value, (datetime.date, datetime.time)
        ):
            if isinstance(value, datetime.datetime):
                return _datetime_form(value)
            return value.isoformat()
        if isinstance(value, datetime.timedelta):
            return value.total_seconds()
        if isinstance(value, (decimal.Decimal, uuid.UUID)):
            return str(value)
        if isinstance(value, (bytes, bytearray)):
            return base64.b64encode(value).decode("ascii")
        return _NO_FORM

    def _tagged(self, value: object, state: _Value) -> JsonValue:
        """``value`` as typed JSON that names its type, where its place declares none and no pickles are agreed."""
        cls: type = pathlib.Path if isinstance(value, pathlib.Path) else type(value)
        if self._is_dict(value):
            cls = dict
        form = self._declared_form(value, cls, state) if _is_built_from_typed_json(cls) else _NO_FORM
        if form is _NO_FORM:
            name = type_name(type(value))
            raise ValueCannotTravelError(f"A value of type {name!r} is not JSON, and no pickles are agreed.", name)
        if _is_flattened(cls) and isinstance(form, dict):
            return {TYPE_KEY: type_name(cls), **form}
        # A form of a class's own can be a scalar or an array, so it is not flattened as a dataclass is.
        return {TYPE_KEY: type_name(cls), VALUE_KEY: form}

    # --- decoding ---------------------------------------------------------------------------------------------

    def _unpickle(self, raw: bytes, state: _Value) -> object:
        if self.references is None:
            return pickle.loads(raw)
        return _Unpickler(io.BytesIO(raw), self.references, state).load()

    def _decode(self, data: JsonValue, declared: object, state: _Value) -> object:
        if data is None:
            return None
        if isinstance(data, dict):
            if REF_KEY in data:
                # Before any declared type: a reference stands for an object, whatever the place declares.
                return _resolve(self.references, _reference_in(data), state)
            if TYPE_KEY in data:
                return self._decode_tagged(data, state)
            if PICKLED_KEY in data:
                raise ValueDoesNotFitError("pickle", data, "a pickle only travels as a whole value")
        fixed = _fixed(declared)
        if fixed is not NOT_DECLARED:
            built = self._decode_declared(data, fixed, state)
            if built is not _NO_FORM:
                return built
        if isinstance(data, list):
            return [self._decode(item, NOT_DECLARED, state) for item in data]
        if isinstance(data, dict):
            return {key: self._decode(item, NOT_DECLARED, state) for key, item in data.items()}
        return data

    def _decode_tagged(self, data: Mapping[str, JsonValue], state: _Value) -> object:
        name = data[TYPE_KEY]
        if type(name) is not str:
            raise ValueDoesNotFitError(repr(name), data, "the name of a type is a text")
        try:
            cls = resolve_type_name(name)
        except LookupError as error:
            raise ValueDoesNotFitError(name, data, f"it cannot be imported: {error}") from None
        if not isinstance(cls, type) or not _is_built_from_typed_json(cls):
            raise ValueDoesNotFitError(
                name,
                data,
                "typed JSON builds only dataclasses, enums, named tuples, the types of the protocol and classes "
                "with a form of their own",
            )
        if _is_flattened(cls):
            return self._decode_dataclass({key: item for key, item in data.items() if key != TYPE_KEY}, cls, state)
        if VALUE_KEY not in data:
            raise ValueDoesNotFitError(name, data, f"its form is missing in the key {VALUE_KEY!r}")
        built = self._decode_declared(data[VALUE_KEY], cls, state)
        return data[VALUE_KEY] if built is _NO_FORM else built

    def _decode_declared(self, data: JsonValue, fixed: object, state: _Value) -> object:
        """The value of ``data`` for the declared type ``fixed``, or ``_NO_FORM`` if that type builds nothing."""
        cls, arguments = _class_and_arguments(fixed)
        if not isinstance(cls, type):
            return _NO_FORM
        if issubclass(cls, UnresolvedType):
            raise ValueDoesNotFitError(cls.type_name, data, f"it cannot be imported: {cls.reason}")
        key_hints = _key_hints(cls)
        if key_hints is not None:
            # A TypedDict: a dict, each value by the type of its key.
            if not isinstance(data, dict):
                return _NO_FORM
            return {key: self._decode(item, key_hints.get(key, NOT_DECLARED), state) for key, item in data.items()}
        name = type_name(cls)

        def does_not_fit(reason: str) -> ValueDoesNotFitError:
            return ValueDoesNotFitError(name, data, reason)

        if _has_own_form(cls):
            # The parts first, as the fields of a dataclass without types; only the class builds itself from them.
            parts = self._decode(data, NOT_DECLARED, state)
            try:
                return cls.__from_json_form__(parts)
            except Exception as error:
                raise does_not_fit(str(error) or type(error).__name__) from None
        if cls is list or cls is dict:
            # Plain JSON kinds: a form that is no list or dict stays as it is.
            return self._decode_container(data, cls, arguments, state)
        if cls is float:
            return _NON_FINITE[data] if type(data) is str and data in _NON_FINITE else _NO_FORM
        if not _is_built_from_typed_json(cls):
            # An abstract container, such as Sequence[X] or Mapping[str, X], builds the list or the dict that was sent,
            # with the items by the type that encoding gave them.
            if isinstance(data, list) and _is_subclass(list, cls):
                item_hint = _item_hint(fixed, list)
                return [self._decode(member, item_hint, state) for member in data]
            if isinstance(data, dict) and _is_subclass(dict, cls):
                item_hint = _item_hint(fixed, dict)
                return {key: self._decode(member, item_hint, state) for key, member in data.items()}
            return _NO_FORM
        if _is_dataclass_type(cls):
            if not isinstance(data, dict):
                raise does_not_fit("its form is an object with its fields")
            return self._decode_dataclass(data, cls, state)
        if _is_named_tuple_type(cls):
            fields: tuple[str, ...] = getattr(cls, "_fields")
            if not isinstance(data, list) or len(data) != len(fields):
                raise does_not_fit(f"its form is an array of {len(fields)} items")
            field_hints = _hints(cls)
            items = [
                self._decode(item, field_hints.get(field, NOT_DECLARED), state) for field, item in zip(fields, data)
            ]
            return cls(*items)
        if _is_enum_type(cls):
            if type(data) is not str:
                raise does_not_fit("its form is the name of a member")
            if data in cls.__members__:
                return cls[data]
            if issubclass(cls, enum.Flag):
                # Not a member: the names of its members joined by |, with the bits that no member names.
                try:
                    return _flag_from_form(cls, data)
                except ValueError as error:
                    raise does_not_fit(str(error)) from None
            raise does_not_fit(f"{name} has no member {data!r}")
        if cls is tuple or cls is set or cls is frozenset:
            if not isinstance(data, list):
                raise does_not_fit("its form is an array")
            if cls is tuple and len(arguments) == 2 and arguments[1] is Ellipsis:
                hints_of_items: list[object] = [arguments[0]] * len(data)
            elif cls is tuple and arguments and arguments != ((),):
                if len(arguments) != len(data):
                    raise does_not_fit(f"its form is an array of {len(arguments)} items")
                hints_of_items = list(arguments)
            else:
                hints_of_items = [arguments[0] if arguments else NOT_DECLARED] * len(data)
            items = [self._decode(item, hint, state) for item, hint in zip(data, hints_of_items)]
            return tuple(items) if cls is tuple else (set(items) if cls is set else frozenset(items))
        if cls is slice:
            if not isinstance(data, list) or len(data) != 3:
                raise does_not_fit("its form is an array of start, stop and step")
            start, stop, step = (self._decode(part, NOT_DECLARED, state) for part in data)
            return slice(start, stop, step)
        if cls is OrderedDict:
            built = self._decode_container(data, dict, arguments, state)
            if not isinstance(built, dict):
                raise does_not_fit("its form is an object or an array of pairs")
            return OrderedDict(built)
        if cls is datetime.timedelta:
            if type(data) is not int and type(data) is not float:
                raise does_not_fit("its form is a number of seconds")
            return datetime.timedelta(seconds=data)
        if type(data) is not str:
            raise does_not_fit("its form is a text")
        try:
            if cls is datetime.datetime:
                return _datetime_from_form(data)
            if cls is datetime.date:
                return datetime.date.fromisoformat(data)
            if cls is datetime.time:
                return datetime.time.fromisoformat(data)
            if cls is decimal.Decimal:
                return decimal.Decimal(data)
            if cls is uuid.UUID:
                return uuid.UUID(data)
            if cls is bytes:
                return base64.b64decode(data, validate=True)
            if cls is bytearray:
                return bytearray(base64.b64decode(data, validate=True))
            if cls is pathlib.Path:
                return pathlib.Path(data)
            if cls is pathlib.PurePath or cls is pathlib.PurePosixPath or cls is pathlib.PureWindowsPath:
                # PurePath makes the pure path of this system.
                return cls(data)
        except (ValueError, decimal.InvalidOperation, binascii.Error) as error:
            if isinstance(error, ValueDoesNotFitError):
                raise
            raise does_not_fit(str(error) or type(error).__name__) from None
        return _NO_FORM

    def _decode_container(self, data: JsonValue, cls: type, arguments: tuple[object, ...], state: _Value) -> object:
        if cls is list:
            if not isinstance(data, list):
                return _NO_FORM
            item = arguments[0] if arguments else NOT_DECLARED
            return [self._decode(member, item, state) for member in data]
        key_hint, value_hint = arguments if len(arguments) == 2 else (NOT_DECLARED, NOT_DECLARED)
        if isinstance(data, dict):
            return {key: self._decode(item, value_hint, state) for key, item in data.items()}
        if isinstance(data, list) and all(isinstance(pair, list) and len(pair) == 2 for pair in data):
            pairs = typing.cast(list[list[JsonValue]], data)
            return {self._decode(key, key_hint, state): self._decode(item, value_hint, state) for key, item in pairs}
        return _NO_FORM

    def _decode_dataclass(self, data: Mapping[str, JsonValue], cls: type[Any], state: _Value) -> object:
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


def _has_text_keys(value: Mapping[Any, object]) -> TypeIs[Mapping[str, object]]:
    return all(type(key) is str for key in value)
