"""The value format of the protocol: plain JSON, pickles by the agreement, typed values and references."""

import collections
import collections.abc
import dataclasses
import datetime
import decimal
import functools
import gc
import io
import math
import os
import pathlib
import pickle
import re
import sys
import threading
import types
import uuid
import weakref
import zoneinfo
from collections import OrderedDict
from typing import Annotated, Any, ClassVar, Literal, Optional, Protocol, TypedDict, assert_type

import pytest
from value_types import (
    BadRepr,
    BrokenForm,
    Cart,
    Color,
    Event,
    ExtVector,
    FormLike,
    HalfForm,
    Holder,
    Holding,
    IPerm,
    Items,
    Label,
    Labelled,
    LabelledCart,
    Level,
    Limits,
    Mode,
    Notebook,
    Nothing,
    Outer,
    Pair,
    Partial,
    Perm,
    Plan,
    Point,
    Refusing,
    RefusingWithValueError,
    Shape,
    SlottedCart,
    Span,
    Text,
    Unhashable,
    Unresolvable,
    Vector,
    Widget,
    WithSize,
    Wrapping,
    numbers,
)

from robot_jsonrpcremote_protocol import (
    PICKLED_KEY,
    REF_HASH_KEY,
    REF_KEY,
    REF_METHODS_KEY,
    REF_OPERATIONS_KEY,
    REF_REPR_KEY,
    REF_TYPE_KEY,
    TYPE_KEY,
    JsonValue,
    PickleNotAgreedError,
    ReferenceForm,
    References,
    UnknownReferenceError,
    ValueCannotTravelError,
    ValueDoesNotFitError,
    ValueFormat,
    agreed_pickle_protocol,
    reference_to,
    type_name,
    unresolved_type,
)
from robot_jsonrpcremote_protocol.values import _is_a

WITH_PICKLES = ValueFormat(pickle_protocol=5)
WITHOUT_PICKLES = ValueFormat()
FORMATS = pytest.mark.parametrize("value_format", [WITH_PICKLES, WITHOUT_PICKLES], ids=["pickles", "no pickles"])


class FakeDotDict(dict[str, Any]):
    """Stands for Robot Framework's DotDict, which the protocol package does not know."""


def _object(encoded: JsonValue) -> dict[str, JsonValue]:
    """``encoded`` as the JSON object that the test expects it to be."""
    assert isinstance(encoded, dict)
    return encoded


def _pickle_in(encoded: JsonValue) -> bytes:
    """The pickle that ``encoded`` carries."""
    pickled = _object(encoded)[PICKLED_KEY]
    assert isinstance(pickled, str)
    return bytes.fromhex(pickled)


def _protocol_of(data: JsonValue) -> int:
    raw = _pickle_in(data)
    assert raw[0] == pickle.PROTO[0]
    return raw[1]


def _same(left: Any, right: Any) -> bool:
    """Equal and of the same type; NaN counts as equal to NaN."""
    if isinstance(left, float) and math.isnan(left):
        return isinstance(right, float) and math.isnan(right)
    return type(left) is type(right) and left == right


# --- the agreement -------------------------------------------------------------------------------------------------


def test_pickles_are_agreed_with_the_lower_protocol() -> None:
    assert agreed_pickle_protocol(5, 4) == 4
    assert agreed_pickle_protocol(4, 5) == 4


@pytest.mark.parametrize(("ours", "theirs"), [(5, None), (None, 5), (None, None)])
def test_no_pickles_are_agreed_when_one_side_states_none(ours: int | None, theirs: int | None) -> None:
    assert agreed_pickle_protocol(ours, theirs) is None


# --- plain JSON ---------------------------------------------------------------------------------------------------


@FORMATS
def test_json_values_travel_as_plain_json(value_format: ValueFormat) -> None:
    value = [1, 2.5, {"a": [True, None, "x"]}]

    encoded = value_format.encode(value)

    assert encoded == value
    assert value_format.decode(encoded) == value


@FORMATS
def test_a_further_dict_type_comes_back_as_a_plain_dict(value_format: ValueFormat) -> None:
    with_dot_dict = ValueFormat(value_format.pickle_protocol, dict_types=(FakeDotDict,))

    encoded = with_dot_dict.encode(FakeDotDict(a=1))

    assert type(encoded) is dict
    assert encoded == {"a": 1}
    assert type(with_dot_dict.decode(encoded)) is dict


def test_null_is_none_for_a_declared_type() -> None:
    # Unchecked, as client and server decode: Robot Framework decides about ``None``.
    assert WITHOUT_PICKLES.decode(None, datetime.datetime, check=False) is None


# --- pickles --------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("protocol", [4, 5])
def test_a_value_without_a_declared_type_is_pickled_with_the_agreed_protocol(protocol: int) -> None:
    value_format = ValueFormat(pickle_protocol=protocol)

    encoded = value_format.encode((1, 2))

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert _protocol_of(encoded) == protocol
    assert value_format.decode(encoded) == (1, 2)


def test_a_list_that_holds_a_tuple_is_one_pickle() -> None:
    encoded = WITH_PICKLES.encode([1, (2, 3)])

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert WITH_PICKLES.decode(encoded) == [1, (2, 3)]


@pytest.mark.parametrize("value", [Level.HIGH, OrderedDict(a=1), Text("x")], ids=["IntEnum", "OrderedDict", "str"])
def test_subclasses_of_the_json_types_are_pickled_and_keep_their_type(value: Any) -> None:
    encoded = WITH_PICKLES.encode(value)

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert _same(WITH_PICKLES.decode(encoded), value)


def test_nan_without_a_declared_type_is_a_pickle() -> None:
    encoded = WITH_PICKLES.encode(float("nan"))

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert math.isnan(WITH_PICKLES.decode(encoded, float))


def test_a_value_that_cannot_be_pickled_names_it() -> None:
    with pytest.raises((AttributeError, pickle.PicklingError), match="lambda"):
        WITH_PICKLES.encode(lambda: None)


@pytest.mark.parametrize("key", [PICKLED_KEY, TYPE_KEY])
def test_a_dict_with_a_marker_key_is_pickled(key: str) -> None:
    encoded = WITH_PICKLES.encode({key: "x"})

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert WITH_PICKLES.decode(encoded) == {key: "x"}


@pytest.mark.parametrize("key", [PICKLED_KEY, TYPE_KEY, REF_KEY])
def test_a_dict_with_a_marker_key_cannot_travel_without_pickles(key: str) -> None:
    with pytest.raises(ValueCannotTravelError):
        WITHOUT_PICKLES.encode({key: "x"})


def test_an_object_of_an_unsupported_class_cannot_travel_without_pickles() -> None:
    with pytest.raises(TypeError, match=r"value_types\.Widget"):
        WITHOUT_PICKLES.encode(Widget("w"))


@pytest.mark.parametrize(
    ("value", "name"),
    [(Text("x"), "value_types.Text"), (collections.defaultdict(int), "collections.defaultdict")],
    ids=["str", "defaultdict"],
)
def test_other_subclasses_of_the_json_types_cannot_travel_without_pickles(value: Any, name: str) -> None:
    with pytest.raises(TypeError, match=re.escape(name)):
        WITHOUT_PICKLES.encode(value)


class _GlobalsReader(pickle.Unpickler):
    """Reads a pickle and records the globals that it names; a reference reads as ``None``."""

    def __init__(self, raw: bytes) -> None:
        super().__init__(io.BytesIO(raw))
        self.names: set[tuple[str, str]] = set()

    def find_class(self, module_name: str, name: str) -> Any:
        self.names.add((module_name, name))
        return super().find_class(module_name, name)

    def persistent_load(self, pid: object) -> None:
        return None


@pytest.mark.parametrize("references", [False, True], ids=["plain", "with references"])
def test_a_path_in_a_pickle_is_a_path_of_any_system(references: bool) -> None:
    path = pathlib.Path("tmp", "x")
    value_format = _server(True) if references else WITH_PICKLES

    encoded = value_format.encode((path, Cart()) if references else (path, 1))

    reader = _GlobalsReader(_pickle_in(encoded))
    decoded = reader.load()
    # PosixPath and WindowsPath exist only on their own systems, and Python 3.13 keeps the classes of pathlib in
    # another module than 3.12 and 3.14: the pickle names none of them, and the receiver makes the path of its system.
    assert reader.names
    assert not [module for module, _ in reader.names if module == "pathlib" or module.startswith("pathlib.")]
    assert _same(decoded[0], path)


def test_a_pickle_without_the_agreement_is_not_unpickled() -> None:
    # Unpickling it would import a module that does not exist.
    data: JsonValue = {PICKLED_KEY: b"cmodule_that_does_not_exist\nThing\n.".hex()}

    with pytest.raises(PickleNotAgreedError):
        WITHOUT_PICKLES.decode(data)
    with pytest.raises(ModuleNotFoundError):
        WITH_PICKLES.decode(data)


# --- typed values of a declared type --------------------------------------------------------------------------------


@FORMATS
def test_a_declared_dataclass_travels_as_its_fields(value_format: ValueFormat) -> None:
    encoded = value_format.encode(Point(1, 2), Point)

    assert encoded == {"x": 1, "y": 2}
    assert _same(value_format.decode(encoded, Point), Point(1, 2))


@FORMATS
def test_a_declared_named_tuple_and_enum_travel_in_their_forms(value_format: ValueFormat) -> None:
    assert value_format.encode(Pair(1, "a"), Pair) == [1, "a"]
    assert value_format.encode(Color.RED, Color) == "RED"
    assert _same(value_format.decode([1, "a"], Pair), Pair(1, "a"))
    assert value_format.decode("RED", Color) is Color.RED


BUILT_IN_VALUES = [
    ((1, 2), tuple[int, int], [1, 2]),
    ((1, 2, 3), tuple[int, ...], [1, 2, 3]),
    ({1, 2}, set[int], [1, 2]),
    (frozenset({1}), frozenset[int], [1]),
    ({1: "a"}, dict[int, str], [[1, "a"]]),
    (OrderedDict(a=1), OrderedDict[str, int], {"a": 1}),
    (float("nan"), float, "NaN"),
    (float("inf"), float, "Infinity"),
    (float("-inf"), float, "-Infinity"),
    (slice(1, None, 2), slice, [1, None, 2]),
]


@FORMATS
@pytest.mark.parametrize(("value", "declared", "form"), BUILT_IN_VALUES, ids=lambda case: repr(case)[:20])
def test_declared_built_in_values_travel_in_their_forms(
    value_format: ValueFormat, value: Any, declared: Any, form: Any
) -> None:
    encoded = value_format.encode(value, declared)

    if isinstance(value, (set, frozenset)):
        # A set has no order of its own.
        assert isinstance(encoded, list)
        assert sorted(encoded, key=repr) == sorted(form, key=repr)
    else:
        assert encoded == form
    assert _same(value_format.decode(encoded, declared), value)


_UTC_TIME = datetime.datetime(2025, 12, 18, 14, 30, tzinfo=datetime.UTC)
# A path in the notation of the platform, written with / on the wire.
_PATH, _PATH_FORM = (pathlib.Path("C:\\tmp\\x"), "C:/tmp/x") if os.name == "nt" else (pathlib.Path("/tmp/x"), "/tmp/x")
_UUID = uuid.UUID("123e4567-e89b-12d3-a456-426614174000")

STANDARD_VALUES = [
    (_UTC_TIME, datetime.datetime, "2025-12-18T14:30:00+00:00"),
    (_UTC_TIME.replace(tzinfo=None), datetime.datetime, "2025-12-18T14:30:00"),
    (datetime.date(2025, 12, 18), datetime.date, "2025-12-18"),
    (datetime.time(14, 30), datetime.time, "14:30:00"),
    (datetime.timedelta(minutes=1, seconds=30.5), datetime.timedelta, 90.5),
    (decimal.Decimal("123.45"), decimal.Decimal, "123.45"),
    (_UUID, uuid.UUID, "123e4567-e89b-12d3-a456-426614174000"),
    (b"\x00\x01", bytes, "AAE="),
    (bytearray(b"\x00\x01"), bytearray, "AAE="),
    (_PATH, pathlib.Path, _PATH_FORM),
]


@FORMATS
@pytest.mark.parametrize(("value", "declared", "form"), STANDARD_VALUES, ids=lambda case: repr(case)[:24])
def test_declared_standard_types_travel_in_their_forms(
    value_format: ValueFormat, value: Any, declared: Any, form: Any
) -> None:
    encoded = value_format.encode(value, declared)

    assert encoded == form
    assert _same(value_format.decode(encoded, declared), value)


@FORMATS
def test_declared_values_inside_lists_and_dicts(value_format: ValueFormat) -> None:
    assert value_format.encode([Point(1, 2)], list[Point]) == [{"x": 1, "y": 2}]
    assert value_format.decode([{"x": 1, "y": 2}], list[Point]) == [Point(1, 2)]
    assert value_format.encode({"a": Color.RED}, dict[str, Color]) == {"a": "RED"}
    assert value_format.decode({"a": "RED"}, dict[str, Color]) == {"a": Color.RED}


@FORMATS
def test_the_fields_of_a_dataclass_travel_in_their_forms(value_format: ValueFormat) -> None:
    event = Event("start", _UTC_TIME, Point(1, 2), ("a", "b"))

    encoded = value_format.encode(event, Event)

    assert encoded == {
        "name": "start",
        "at": "2025-12-18T14:30:00+00:00",
        "where": {"x": 1, "y": 2},
        "tags": ["a", "b"],
        "seen": 0,
    }
    assert value_format.decode(encoded, Event) == event


def test_a_declared_enum_travels_as_its_name_with_pickles() -> None:
    assert WITH_PICKLES.encode(Color.RED, Color) == "RED"


def test_a_value_that_is_not_of_its_declared_type_travels_as_without_one() -> None:
    assert WITHOUT_PICKLES.encode("abc", datetime.datetime) == "abc"
    assert set(_object(WITH_PICKLES.encode(Widget("w"), Point))) == {PICKLED_KEY}
    with pytest.raises(ValueCannotTravelError):
        WITHOUT_PICKLES.encode(Widget("w"), Point)


@FORMATS
def test_decoding_a_form_that_does_not_fit_its_declared_type_fails(value_format: ValueFormat) -> None:
    with pytest.raises(ValueDoesNotFitError, match="datetime") as error:
        value_format.decode("abc", datetime.datetime)
    assert error.value.type_name == "datetime"


# --- protocols ------------------------------------------------------------------------------------------------------


@FORMATS
@pytest.mark.parametrize(
    ("declared", "list_of_them"),
    [(Shape, list[Shape]), (WithSize, list[WithSize])],
    ids=["not runtime_checkable", "with a data member"],
)
def test_a_protocol_declares_no_type(value_format: ValueFormat, declared: Any, list_of_them: Any) -> None:
    # Python refuses issubclass() with these protocols, which encoding must not ask.
    assert value_format.encode({"a": 1}, declared) == {"a": 1}
    assert value_format.encode([1], declared) == [1]
    assert value_format.encode([1], list_of_them) == [1]


def test_a_generic_protocol_gives_no_type_to_items() -> None:
    # issubclass(list, Items) is true, yet a protocol declares no type, also not for the items.
    assert WITHOUT_PICKLES.encode([Point(1, 2)], Items[Point]) == [{TYPE_KEY: "value_types.Point", "x": 1, "y": 2}]


@FORMATS
def test_a_protocol_that_names_the_methods_of_a_form_builds_nothing(value_format: ValueFormat) -> None:
    decoded: object = value_format.decode([3, 4], FormLike)
    assert decoded == [3, 4]
    with pytest.raises(ValueDoesNotFitError, match="typed JSON builds only"):
        value_format.decode({TYPE_KEY: type_name(FormLike), "value": [3, 4]})


# --- TypedDict -----------------------------------------------------------------------------------------------------

_PLAN: Plan = {"when": _UTC_TIME, "point": Point(1, 2)}
_PLAN_FORM: JsonValue = {"when": "2025-12-18T14:30:00+00:00", "point": {"x": 1, "y": 2}}


@FORMATS
@pytest.mark.parametrize(
    ("declared", "list_of_them"),
    [(Plan, list[Plan]), (Plan | None, list[Plan | None])],
    ids=["Plan", "Plan | None"],
)
def test_a_declared_typeddict_travels_by_the_types_of_its_keys(
    value_format: ValueFormat, declared: Any, list_of_them: Any
) -> None:
    assert value_format.encode(_PLAN, declared) == _PLAN_FORM
    assert value_format.encode([_PLAN], list_of_them) == [_PLAN_FORM]
    assert _same(value_format.decode(_PLAN_FORM, declared), _PLAN)
    assert _same(value_format.decode([_PLAN_FORM], list_of_them), [_PLAN])


@FORMATS
def test_a_key_with_markers_counts_by_its_type(value_format: ValueFormat) -> None:
    # NotRequired[ReadOnly[Decimal]] of typing_extensions, whose ReadOnly typing.get_type_hints keeps on 3.12.
    assert value_format.encode({"limit": decimal.Decimal("1.5")}, Limits) == {"limit": "1.5"}
    assert _same(value_format.decode({"limit": "1.5"}, Limits), {"limit": decimal.Decimal("1.5")})


def test_a_key_that_a_typeddict_does_not_name_travels_as_without_a_declared_type() -> None:
    encoded = WITHOUT_PICKLES.encode({"point": Point(1, 2), "extra": (1, 2)}, Plan)

    assert encoded == {"point": {"x": 1, "y": 2}, "extra": {TYPE_KEY: "tuple", "value": [1, 2]}}
    decoded: object = WITHOUT_PICKLES.decode(encoded, Plan)
    assert decoded == {"point": Point(1, 2), "extra": (1, 2)}
    assert WITHOUT_PICKLES.encode({"when": _UTC_TIME}, Unresolvable) == {
        "when": {TYPE_KEY: "datetime", "value": "2025-12-18T14:30:00+00:00"}
    }


@FORMATS
def test_a_list_for_a_declared_typeddict_travels_as_without_one(value_format: ValueFormat) -> None:
    # Python refuses issubclass(list, Plan), which encoding must not ask.
    assert value_format.encode([1, 2], Plan) == [1, 2]


# --- abstract containers -------------------------------------------------------------------------------------------

_SEQUENCES = [
    collections.abc.Sequence[Point],
    collections.abc.Iterable[Point],
    collections.abc.Collection[Point],
    collections.abc.MutableSequence[Point],
    collections.abc.Sequence[Point] | None,
]
_MAPPINGS = [
    collections.abc.Mapping[str, Color],
    collections.abc.MutableMapping[str, Color],
    collections.abc.Mapping[str, Color] | None,
]


@FORMATS
@pytest.mark.parametrize("declared", _SEQUENCES, ids=repr)
def test_an_abstract_container_of_a_list_declares_the_type_of_its_items(
    value_format: ValueFormat, declared: Any
) -> None:
    encoded = value_format.encode([Point(1, 2)], declared)

    assert encoded == [{"x": 1, "y": 2}]
    assert _same(value_format.decode(encoded, declared), [Point(1, 2)])


@FORMATS
@pytest.mark.parametrize("declared", _MAPPINGS, ids=repr)
def test_an_abstract_container_of_a_dict_declares_the_type_of_its_values(
    value_format: ValueFormat, declared: Any
) -> None:
    encoded = value_format.encode({"a": Color.RED}, declared)

    assert encoded == {"a": "RED"}
    assert _same(value_format.decode(encoded, declared), {"a": Color.RED})


def test_a_tuple_for_an_abstract_container_keeps_its_class() -> None:
    encoded = WITHOUT_PICKLES.encode((Point(1, 2),), collections.abc.Sequence[Point])

    assert encoded == {TYPE_KEY: "tuple", "value": [{TYPE_KEY: "value_types.Point", "x": 1, "y": 2}]}
    assert _same(WITHOUT_PICKLES.decode(encoded, collections.abc.Sequence[Point]), (Point(1, 2),))


# --- flags ---------------------------------------------------------------------------------------------------------

FLAG_FORMS = [
    (Perm.R, "R"),
    (Perm.R | Perm.X, "R|X"),
    (Perm.R | Perm.W, "RW"),
    (Perm.R | Perm.W | Perm.X, "R|W|X"),
    (Perm(0), ""),
    (IPerm(9), "X|8"),
    (IPerm(0), ""),
]


@FORMATS
@pytest.mark.parametrize(("value", "form"), FLAG_FORMS, ids=repr)
def test_a_flag_travels_as_the_names_of_its_members(value_format: ValueFormat, value: Any, form: str) -> None:
    assert value_format.encode(value, type(value)) == form
    assert _same(value_format.decode(form, type(value)), value)


@pytest.mark.parametrize(("value", "form"), FLAG_FORMS, ids=repr)
def test_a_flag_without_a_declared_type_names_its_class(value: Any, form: str) -> None:
    encoded = WITHOUT_PICKLES.encode(value)

    assert encoded == {TYPE_KEY: type_name(type(value)), "value": form}
    assert _same(WITHOUT_PICKLES.decode(encoded), value)


@pytest.mark.parametrize(
    ("form", "reason"),
    [("R|Q", "has no member 'Q'"), ("R|8", "has no bits 8"), ("R||X", "has no member ''")],
    ids=["no member", "bits that it refuses", "an empty part"],
)
def test_a_flag_that_does_not_fit_names_the_part(form: str, reason: str) -> None:
    with pytest.raises(ValueDoesNotFitError, match=rf"value_types\.Perm: value_types\.Perm {re.escape(reason)}"):
        WITHOUT_PICKLES.decode(form, Perm)


# --- pure paths ----------------------------------------------------------------------------------------------------


@FORMATS
def test_pure_paths_travel_as_a_text_with_slashes(value_format: ValueFormat) -> None:
    assert value_format.encode(pathlib.PurePosixPath("tmp/x"), pathlib.PurePath) == "tmp/x"
    # PurePath makes the pure path of this system.
    assert _same(value_format.decode("tmp/x", pathlib.PurePath), pathlib.PurePath("tmp/x"))
    # Each pure class exists on every system.
    assert value_format.encode(pathlib.PureWindowsPath(r"C:\tmp\x"), pathlib.PureWindowsPath) == "C:/tmp/x"
    assert _same(value_format.decode("C:/tmp/x", pathlib.PureWindowsPath), pathlib.PureWindowsPath(r"C:\tmp\x"))
    assert _same(value_format.decode("tmp/x", pathlib.PurePosixPath), pathlib.PurePosixPath("tmp/x"))


@pytest.mark.parametrize("value", [pathlib.PurePosixPath("tmp/x"), pathlib.PureWindowsPath(r"C:\tmp\x")], ids=repr)
def test_a_pure_path_without_a_declared_type_names_its_class(value: pathlib.PurePath) -> None:
    encoded = WITHOUT_PICKLES.encode(value)

    assert encoded == {TYPE_KEY: f"pathlib.{type(value).__name__}", "value": value.as_posix()}
    assert _same(WITHOUT_PICKLES.decode(encoded), value)


def test_pure_paths_are_named_by_pathlib() -> None:
    # Python 3.13 defines them in pathlib._local, which 3.12 and 3.14 do not have.
    assert [type_name(cls) for cls in (pathlib.PurePath, pathlib.PurePosixPath, pathlib.PureWindowsPath)] == [
        "pathlib.PurePath",
        "pathlib.PurePosixPath",
        "pathlib.PureWindowsPath",
    ]


@FORMATS
def test_a_path_for_a_declared_pure_path_stays_a_path(value_format: ValueFormat) -> None:
    encoded = value_format.encode(_PATH, pathlib.PurePath)

    assert encoded != _PATH_FORM
    assert _same(value_format.decode(encoded, pathlib.PurePath), _PATH)


# --- time zones ----------------------------------------------------------------------------------------------------

# On Windows, zoneinfo has its zones from the package tzdata, a dev dependency there.
_BERLIN = zoneinfo.ZoneInfo("Europe/Berlin")
_IN_BERLIN = datetime.datetime(2025, 1, 1, 12, tzinfo=_BERLIN)
_IN_BERLIN_FORM = "2025-01-01T12:00:00+01:00[Europe/Berlin]"


@FORMATS
def test_a_datetime_with_a_zoneinfo_names_its_time_zone(value_format: ValueFormat) -> None:
    assert value_format.encode(_IN_BERLIN, datetime.datetime) == _IN_BERLIN_FORM

    decoded = value_format.decode(_IN_BERLIN_FORM, datetime.datetime)

    assert decoded == _IN_BERLIN
    assert decoded.tzinfo is _BERLIN


def test_a_datetime_with_a_zoneinfo_names_its_time_zone_in_typed_json() -> None:
    encoded = WITHOUT_PICKLES.encode(_IN_BERLIN)

    assert encoded == {TYPE_KEY: "datetime", "value": _IN_BERLIN_FORM}
    decoded = WITHOUT_PICKLES.decode(encoded)
    assert isinstance(decoded, datetime.datetime)
    assert decoded.tzinfo is _BERLIN


@FORMATS
def test_the_repeated_hour_keeps_its_fold(value_format: ValueFormat) -> None:
    value = datetime.datetime(2025, 10, 26, 2, 30, fold=1, tzinfo=_BERLIN)

    decoded = value_format.decode(value_format.encode(value, datetime.datetime), datetime.datetime)

    assert decoded.fold == 1
    assert decoded.utcoffset() == datetime.timedelta(hours=1)
    assert decoded.tzinfo is _BERLIN


def test_a_time_zone_that_this_side_does_not_have_keeps_the_offset() -> None:
    decoded = WITHOUT_PICKLES.decode("2025-01-01T12:00:00+01:00[Nowhere/Nothing]", datetime.datetime)

    assert decoded == datetime.datetime(2025, 1, 1, 12, tzinfo=datetime.timezone(datetime.timedelta(hours=1)))
    assert decoded.tzinfo == datetime.timezone(datetime.timedelta(hours=1))


@pytest.mark.parametrize(
    "form", ["2025-01-01T12:00:00[Europe/Berlin]", "2025-01-01T12:00:00+01:00Europe/Berlin]"], ids=repr
)
def test_a_time_zone_without_an_offset_or_a_bracket_does_not_fit(form: str) -> None:
    with pytest.raises(ValueDoesNotFitError, match="datetime"):
        WITHOUT_PICKLES.decode(form, datetime.datetime)


# --- the declared type, checked -------------------------------------------------------------------------------------


@FORMATS
@pytest.mark.parametrize(
    ("data", "declared", "value"),
    [
        (1, float, 1),
        (None, int | None, None),
        ([1, 2], list[int], [1, 2]),
        ({"a": 1}, dict[str, int], {"a": 1}),
        ("a", Literal["a", "b"], "a"),
        ("x", Annotated[str, "text"], "x"),
        ({TYPE_KEY: "tuple", "value": [1, "x"]}, tuple[int, str], (1, "x")),
        ({"x": 1}, Any, {"x": 1}),
    ],
    ids=["int for float", "optional", "list", "dict", "Literal", "Annotated", "tuple", "Any"],
)
def test_a_value_of_its_declared_type_passes_the_check(
    value_format: ValueFormat, data: JsonValue, declared: Any, value: object
) -> None:
    assert _same(value_format.decode(data, declared), value)


@FORMATS
@pytest.mark.parametrize(
    ("data", "declared", "kind"),
    [
        ("x", int, "str"),
        (1.5, int, "float"),
        (None, datetime.datetime, "NoneType"),
        ([1, "x"], list[int], "list"),
        ({"a": "x"}, dict[str, int], "dict"),
        ("c", Literal["a", "b"], "str"),
    ],
    ids=["str for int", "float for int", "null", "list item", "dict value", "Literal"],
)
def test_a_value_of_another_type_fails_the_check(
    value_format: ValueFormat, data: JsonValue, declared: Any, kind: str
) -> None:
    with pytest.raises(ValueDoesNotFitError, match=rf": it is of type '{kind}'$"):
        value_format.decode(data, declared)
    # Unchecked, the value comes as decoding left it.
    assert value_format.decode(data, declared, check=False) == data


def test_a_pickle_of_another_type_fails_the_check() -> None:
    encoded = WITH_PICKLES.encode((1, 2))

    with pytest.raises(ValueDoesNotFitError, match=r"to list\[int\]: it is of type 'tuple'$"):
        WITH_PICKLES.decode(encoded, list[int])


@pytest.mark.parametrize(
    ("value", "declared"),
    [((1, 2, 3), collections.abc.Sequence[int]), ((1, 2), collections.abc.Iterable[int]), ([1], list[int])],
    ids=["Sequence", "Iterable", "list"],
)
def test_a_tuple_passes_the_check_of_a_sequence_of_its_items(value: object, declared: Any) -> None:
    assert _is_a(value, declared)
    assert not _is_a((1, "x"), collections.abc.Sequence[int])


class _HasSize(Protocol):
    """A protocol that is not checkable at run time."""

    def size(self) -> int: ...


class _Movie(TypedDict):
    title: str


def test_a_type_that_cannot_be_checked_at_run_time_takes_the_value() -> None:
    assert WITHOUT_PICKLES.decode({"title": "x"}, _Movie) == {"title": "x"}
    decoded: object = WITHOUT_PICKLES.decode(1, _HasSize)
    assert decoded == 1


def test_decoding_gives_the_declared_type_to_a_type_checker() -> None:
    # Checked by mypy: the declared type is what decoding gives, checked or not.
    data: JsonValue = {"x": 1, "y": 2}

    assert_type(WITHOUT_PICKLES.decode(data, Point), Point)
    assert_type(WITHOUT_PICKLES.decode(None, list[Point] | None), list[Point] | None)
    assert_type(WITHOUT_PICKLES.decode(data), object)
    assert_type(WITHOUT_PICKLES.decode(data, Point, check=False), object)


# --- typed values without a declared type ---------------------------------------------------------------------------


def test_an_undeclared_dataclass_names_its_type() -> None:
    encoded = WITHOUT_PICKLES.encode(Point(1, 2))

    assert encoded == {TYPE_KEY: "value_types.Point", "x": 1, "y": 2}
    assert _same(WITHOUT_PICKLES.decode(encoded), Point(1, 2))


def test_undeclared_built_in_and_standard_values_name_their_type() -> None:
    assert WITHOUT_PICKLES.encode((1, 2), Any) == {TYPE_KEY: "tuple", "value": [1, 2]}
    assert WITHOUT_PICKLES.encode(_UTC_TIME, int | datetime.datetime) == {
        TYPE_KEY: "datetime",
        "value": "2025-12-18T14:30:00+00:00",
    }
    assert _same(WITHOUT_PICKLES.decode({TYPE_KEY: "tuple", "value": [1, 2]}), (1, 2))
    assert _same(WITHOUT_PICKLES.decode({TYPE_KEY: "datetime", "value": "2025-12-18T14:30:00+00:00"}), _UTC_TIME)


class _Fraction(float):
    """A subclass of a kind with a form, which only the class could rebuild."""


def test_a_declared_subclass_of_a_kind_with_a_form_travels_as_without_its_type() -> None:
    encoded = WITH_PICKLES.encode(_Fraction(1.5), _Fraction)

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert _same(WITH_PICKLES.decode(encoded), _Fraction(1.5))
    assert set(_object(WITH_PICKLES.encode(collections.Counter(a=1), collections.Counter))) == {PICKLED_KEY}


def test_a_slice_names_its_type_without_pickles() -> None:
    assert WITHOUT_PICKLES.encode(slice(1, 3)) == {TYPE_KEY: "slice", "value": [1, 3, None]}
    assert WITHOUT_PICKLES.decode({TYPE_KEY: "slice", "value": [1, 3, None]}) == slice(1, 3)
    with pytest.raises(ValueDoesNotFitError, match=r"slice: its form is an array of start, stop and step$"):
        WITHOUT_PICKLES.decode({TYPE_KEY: "slice", "value": [1, 3]})


@pytest.mark.parametrize("declared", [Point | None, Optional[Point]], ids=["|", "Optional"])
def test_a_union_with_none_declares_the_type(declared: Any) -> None:
    assert WITHOUT_PICKLES.encode(Point(1, 2), declared) == {"x": 1, "y": 2}


def test_undeclared_typed_values_inside_a_list() -> None:
    encoded = WITHOUT_PICKLES.encode([Point(1, 2), (3, 4)])

    assert encoded == [{TYPE_KEY: "value_types.Point", "x": 1, "y": 2}, {TYPE_KEY: "tuple", "value": [3, 4]}]
    assert WITHOUT_PICKLES.decode(encoded) == [Point(1, 2), (3, 4)]


def test_a_nested_class_is_named_with_its_qualified_name() -> None:
    encoded = WITHOUT_PICKLES.encode(Outer.Inner(1))

    assert _object(encoded)[TYPE_KEY] == "value_types.Outer.Inner"
    assert WITHOUT_PICKLES.decode(encoded) == Outer.Inner(1)


def test_a_standard_type_is_named_as_by_robot_framework() -> None:
    assert _object(WITHOUT_PICKLES.encode(decimal.Decimal("1")))[TYPE_KEY] == "Decimal"
    assert type_name(type(pathlib.Path("x"))) == "Path"


def test_decoding_a_name_of_something_else_fails() -> None:
    with pytest.raises(ValueDoesNotFitError, match=r"os\.path\.join"):
        WITHOUT_PICKLES.decode({TYPE_KEY: "os.path.join", "value": ["a", "b"]})


def test_decoding_a_class_that_is_not_supported_fails() -> None:
    with pytest.raises(ValueDoesNotFitError, match="defaultdict"):
        WITHOUT_PICKLES.decode({TYPE_KEY: "collections.defaultdict", "value": {}})


def test_decoding_a_dataclass_with_a_missing_field_fails() -> None:
    with pytest.raises(ValueDoesNotFitError, match=r"value_types\.Point: missing field 'y'"):
        WITHOUT_PICKLES.decode({"x": 1}, Point)


def test_decoding_a_class_that_is_not_installed_fails() -> None:
    with pytest.raises(ValueDoesNotFitError, match=r"notinstalled\.Point.*No module named 'notinstalled'"):
        WITHOUT_PICKLES.decode({TYPE_KEY: "notinstalled.Point", "x": 1})


# --- classes that cannot be imported --------------------------------------------------------------------------------

_MISSING = unresolved_type("notinstalled.Point", "No module named 'notinstalled'")


@FORMATS
def test_decoding_a_value_for_an_unresolved_type_fails(value_format: ValueFormat) -> None:
    with pytest.raises(
        ValueDoesNotFitError, match=r"notinstalled\.Point: it cannot be imported: No module named 'notinstalled'$"
    ):
        value_format.decode({"x": 1, "y": 2}, _MISSING)


@FORMATS
def test_null_and_an_empty_list_need_nothing_of_an_unresolved_type(value_format: ValueFormat) -> None:
    # Hints built at run time, as the client builds them from the type texts of a library, and unchecked, as it
    # decodes.
    optional: Any = _MISSING | None
    list_of: Any = types.GenericAlias(list, (_MISSING,))
    assert value_format.decode(None, _MISSING, check=False) is None
    assert value_format.decode(None, optional, check=False) is None
    assert value_format.decode([], list_of, check=False) == []


def test_a_value_at_the_place_of_an_unresolved_type_travels_as_without_one() -> None:
    assert WITHOUT_PICKLES.encode({"x": 1, "y": 2}, _MISSING) == {"x": 1, "y": 2}
    assert set(_object(WITH_PICKLES.encode(Point(1, 2), _MISSING))) == {PICKLED_KEY}


# --- references -----------------------------------------------------------------------------------------------------


class ServerSide(References[object]):
    """A test double of the server's references: keeps objects by their identity, and counts the values that carry
    them."""

    keeps = True

    def __init__(self) -> None:
        self.objects: dict[str, object] = {}
        self.counts: dict[str, int] = {}
        self._texts: dict[int, str] = {}

    def keep(self, value: object, carried: dict[str, object]) -> ReferenceForm:
        text = self._texts.get(id(value))
        if text is None:
            text = f"ref-{len(self.objects) + 1}"
            self.objects[text] = value
            self.counts[text] = 0
            self._texts[id(value)] = text
        carried[text] = value
        return reference_to(text, value)

    def resolve(self, data: ReferenceForm, carried: dict[str, object]) -> object:
        try:
            return self.objects[data[REF_KEY]]
        except KeyError:
            raise UnknownReferenceError(data[REF_KEY]) from None

    def count(self, carried: dict[str, object]) -> None:
        for text in carried:
            self.counts[text] += 1

    def discard(self, carried: dict[str, object]) -> None:
        for text in carried:
            if self.counts[text] == 0:
                del self._texts[id(self.objects.pop(text))]
                del self.counts[text]


@dataclasses.dataclass(frozen=True)
class Remote:
    """What a reference becomes on the client, in the test double of the client's references."""

    ref: str
    type: str
    repr: str


class ClientSide(References[Remote]):
    """A test double of the client's references: makes a ``Remote`` of each reference, and sends it back as one."""

    def __init__(self) -> None:
        # Each reference that it resolved, as the value format handed it over.
        self.resolved: list[ReferenceForm] = []
        # The texts of each call of ``unread``.
        self.unread_texts: list[set[str]] = []

    def unread(self, texts: set[str]) -> None:
        self.unread_texts.append(texts)

    def reference_of(self, value: object) -> ReferenceForm | None:
        return {REF_KEY: value.ref} if isinstance(value, Remote) else None

    def resolve(self, data: ReferenceForm, carried: dict[str, Remote]) -> Remote:
        self.resolved.append(data)
        remote = Remote(data[REF_KEY], data.get(REF_TYPE_KEY, ""), data.get(REF_REPR_KEY, ""))
        carried[remote.ref] = remote
        return remote


def _server(pickles: bool) -> ValueFormat:
    return ValueFormat(5 if pickles else None, references=ServerSide())


def _client(pickles: bool) -> ValueFormat:
    return ValueFormat(5 if pickles else None, references=ClientSide())


PICKLES = pytest.mark.parametrize("pickles", [True, False], ids=["pickles", "no pickles"])


def _is_reference(encoded: JsonValue) -> bool:
    return type(encoded) is dict and REF_KEY in encoded and PICKLED_KEY not in encoded


def _persistent_ids(encoded: JsonValue) -> list[object]:
    """The persistent IDs in a pickle, in the order of the pickle; unpickling puts ``None`` in their places."""
    found: list[object] = []

    class Recorder(pickle.Unpickler):
        def persistent_load(self, pid: object) -> None:
            found.append(pid)

    Recorder(io.BytesIO(_pickle_in(encoded))).load()
    return found


@PICKLES
def test_a_reference_from_the_server_carries_type_and_repr(pickles: bool) -> None:
    cart = Cart("apple", "pear")

    encoded = _object(_server(pickles).encode(cart))

    assert (encoded[REF_KEY], encoded[REF_TYPE_KEY], encoded[REF_REPR_KEY]) == (
        "ref-1",
        "value_types.Cart",
        "<Cart with 2 items>",
    )


def test_a_reference_names_the_operations_and_methods_of_its_class() -> None:
    reference = reference_to("ref-1", Cart())

    assert reference.get(REF_OPERATIONS_KEY) == ["iter", "len"]
    # Not the private method, and not the attribute ``name``.
    assert reference.get(REF_METHODS_KEY) == ["add_item", "merge"]


def test_a_reference_carries_the_hash_of_its_object() -> None:
    assert reference_to("ref-1", Label("OK")).get(REF_HASH_KEY) == hash("OK")


def test_a_reference_to_an_unhashable_object_carries_no_hash() -> None:
    reference = reference_to("ref-1", Unhashable())

    assert REF_HASH_KEY in reference
    assert reference.get(REF_HASH_KEY) is None


def test_a_reference_to_a_generator_names_iter_and_next() -> None:
    reference = reference_to("ref-1", numbers(3))

    assert reference.get(REF_OPERATIONS_KEY) == ["iter", "next"]
    assert {"close", "send", "throw"} <= set(reference.get(REF_METHODS_KEY, []))


class _WithAnInstanceLength:
    """An object with ``__len__`` on itself, not on its class: Python does not take it for a sized object."""

    def __init__(self) -> None:
        self.__len__ = lambda: 1


def test_the_operations_come_from_the_class_without_its_metaclass() -> None:
    # Every class is callable through its metaclass, and Python looks up ``len`` on the class, not the object.
    assert reference_to("ref-1", Unhashable()).get(REF_OPERATIONS_KEY) == []
    assert reference_to("ref-1", _WithAnInstanceLength()).get(REF_OPERATIONS_KEY) == []
    assert reference_to("ref-1", Label).get(REF_OPERATIONS_KEY) == ["call"]


class _Computed:
    """A descriptor without ``__set__``, as the cached properties of many libraries are."""

    def __get__(self, instance: object, owner: type | None = None) -> object:
        return 1


class _WithAttributes:
    """A class with a property, cached properties, a class method and a static method."""

    computed = _Computed()

    @property
    def size(self) -> int:
        return 1

    @functools.cached_property
    def total(self) -> int:
        return 2

    @classmethod
    def make(cls) -> "_WithAttributes":
        return cls()

    @staticmethod
    def helper() -> int:
        return 3


def test_the_methods_of_a_class_are_those_that_can_be_called() -> None:
    # A getter of an extension type, such as ``closed`` of ``BytesIO``, is read as an attribute, as a property is.
    assert "closed" not in reference_to("ref-1", io.BytesIO()).get(REF_METHODS_KEY, [])
    assert "read" in reference_to("ref-1", io.BytesIO()).get(REF_METHODS_KEY, [])
    assert reference_to("ref-1", _WithAttributes()).get(REF_METHODS_KEY) == ["helper", "make"]


class _CountingMeta(type):
    """A metaclass that counts how often ``dir()`` lists the attributes of its classes."""

    listed = 0

    def __dir__(cls) -> list[str]:
        _CountingMeta.listed += 1
        return list(super().__dir__())


class _Counted(metaclass=_CountingMeta):
    def method(self) -> None:
        pass


def test_the_operations_and_methods_are_found_once_per_class() -> None:
    reference_to("ref-1", _Counted())
    listed = _CountingMeta.listed

    reference_to("ref-2", _Counted())

    assert _CountingMeta.listed == listed
    assert reference_to("ref-3", _Counted()).get(REF_METHODS_KEY) == ["method"]


@PICKLES
def test_a_reference_without_the_new_fields_reads_as_empty(pickles: bool) -> None:
    references = ClientSide()
    client = ValueFormat(5 if pickles else None, references=references)

    client.decode({REF_KEY: "ref-1", REF_TYPE_KEY: "shop.Cart", REF_REPR_KEY: "<Cart>"})
    # A server in another language may send fields of other types; they count as missing.
    client.decode({REF_KEY: "ref-2", REF_HASH_KEY: "1", REF_OPERATIONS_KEY: "len", REF_METHODS_KEY: [1]})
    client.decode({REF_KEY: "ref-3", REF_HASH_KEY: 7, REF_OPERATIONS_KEY: ["len"], REF_METHODS_KEY: ["add_item"]})

    assert references.resolved == [
        {REF_KEY: "ref-1", REF_TYPE_KEY: "shop.Cart", REF_REPR_KEY: "<Cart>"},
        {REF_KEY: "ref-2"},
        {REF_KEY: "ref-3", REF_HASH_KEY: 7, REF_OPERATIONS_KEY: ["len"], REF_METHODS_KEY: ["add_item"]},
    ]


def test_the_caches_by_class_let_their_classes_go() -> None:
    made = types.new_class("Made", exec_body=lambda namespace: namespace.update({"lock": threading.Lock()}))
    reference_to("ref-1", made())
    _server(True).encode(made())
    made_dataclass = dataclasses.make_dataclass("MadeData", [("x", int)])
    WITHOUT_PICKLES.encode(made_dataclass(1), made_dataclass)
    gone = [weakref.ref(made), weakref.ref(made_dataclass)]

    del made, made_dataclass
    gc.collect()

    assert [ref() for ref in gone] == [None, None]


def _unpicklable_module_class() -> type:
    """A class of a module that pickle finds now, and that is gone when the pickle is read."""
    module = types.ModuleType("gone_module")
    cls = types.new_class("Thing")
    cls.__module__ = "gone_module"
    module.Thing = cls  # type: ignore[attr-defined]
    sys.modules["gone_module"] = module
    return cls


def test_the_references_that_decoding_does_not_reach_are_unread() -> None:
    server, references = _server(False), ClientSide()
    client = ValueFormat(5, references=references)
    cart = Cart()
    # Without pickles: the typed value before the reference cannot be decoded.
    encoded: JsonValue = [{TYPE_KEY: "notinstalled.Point", "x": 1}, server.encode(cart)]
    with pytest.raises(ValueDoesNotFitError):
        client.decode(encoded)
    # With a pickle: its class is gone before the reference is read.
    thing = _unpicklable_module_class()
    try:
        pickled = _server(True).encode((thing(), Cart()))
    finally:
        del sys.modules["gone_module"]
    with pytest.raises(ModuleNotFoundError):
        client.decode(pickled)

    assert references.unread_texts == [{"ref-1"}, {"ref-1"}]
    assert references.resolved == []


def test_references_in_finds_the_references_of_a_pickle_without_importing() -> None:
    thing = _unpicklable_module_class()
    try:
        pickled = _server(True).encode((thing(), Cart(), [Cart()]))
    finally:
        del sys.modules["gone_module"]

    assert WITH_PICKLES.references_in(pickled) == {"ref-1", "ref-2"}
    assert "gone_module" not in sys.modules
    assert WITH_PICKLES.references_in({PICKLED_KEY: "not hex"}) == set()
    assert WITH_PICKLES.references_in([{REF_KEY: "ref-1"}, {REF_KEY: 7}]) == {"ref-1"}


def test_a_reference_with_a_failing_repr_names_its_class() -> None:
    encoded = _server(False).encode(BadRepr())

    assert _object(encoded)[REF_TYPE_KEY] == "value_types.BadRepr"
    assert _object(encoded)[REF_REPR_KEY] == "<value_types.BadRepr object>"


def test_a_reference_to_the_server_needs_only_its_text() -> None:
    server = _server(False)
    cart = Cart()
    text = _object(server.encode(cart))[REF_KEY]

    assert server.decode({REF_KEY: text}) is cart
    assert server.decode({REF_KEY: text, "type": "something.Else", "repr": "?"}) is cart


def test_a_dict_with_the_reference_key_is_pickled() -> None:
    encoded = WITH_PICKLES.encode({REF_KEY: "x"})

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert WITH_PICKLES.decode(encoded) == {REF_KEY: "x"}


def test_a_reference_decodes_to_its_object_for_a_declared_type() -> None:
    server = _server(False)
    cart = Cart()
    reference = server.encode(cart)

    assert server.decode(reference, Cart | None) is cart
    assert server.decode([reference], list[Cart]) == [cart]
    # Unchecked, as client and server decode: a type that builds its values from an object, as a dataclass does,
    # gives way to the reference.
    assert server.decode(reference, Holder, check=False) is cart


def test_a_reference_to_an_object_of_another_type_fails_the_check() -> None:
    server = _server(False)
    reference = server.encode(Cart())

    with pytest.raises(ValueDoesNotFitError, match=r"to value_types\.Holder: it is of type 'value_types\.Cart'$"):
        server.decode(reference, Holder)


@PICKLES
def test_decoding_a_reference_that_the_session_does_not_hold_fails(pickles: bool) -> None:
    with pytest.raises(ValueError, match=r"^The session holds no object for the reference 'unknown'\.$"):
        _server(pickles).decode({REF_KEY: "unknown"})
    with pytest.raises(UnknownReferenceError):
        ValueFormat().decode([{REF_KEY: "unknown"}])


def test_an_object_that_holds_a_lock_is_a_reference_with_pickles() -> None:
    assert _is_reference(_server(True).encode(Cart()))


def test_an_object_that_holds_a_lock_is_a_reference_without_pickles() -> None:
    assert _is_reference(_server(False).encode(Cart()))


def test_an_object_of_an_extension_type_is_a_reference_for_its_declared_class(monkeypatch: pytest.MonkeyPatch) -> None:
    lock = threading.Lock()
    pickled: list[Any] = []
    real_dumps = pickle.dumps

    def dumps(*args: Any, **kwargs: Any) -> bytes:
        pickled.append(args[0])
        return real_dumps(*args, **kwargs)

    monkeypatch.setattr(pickle, "dumps", dumps)

    encoded = _server(True).encode(lock, type(lock))

    assert _is_reference(encoded)
    assert _object(encoded)[REF_TYPE_KEY] == "_thread.lock"
    # The cheap check found it: nothing was pickled to find out.
    assert pickled == []


@PICKLES
def test_an_object_without_weak_references_is_a_reference(pickles: bool) -> None:
    server = _server(pickles)
    cart = SlottedCart()

    encoded = server.encode(cart)

    assert _is_reference(encoded)
    assert server.decode(encoded) is cart


def test_a_lambda_is_a_reference_when_references_are_kept() -> None:
    encoded = _server(True).encode(lambda: None)

    assert _is_reference(encoded)
    assert _object(encoded)[REF_TYPE_KEY] == "function"
    assert "<lambda>" in str(_object(encoded)[REF_REPR_KEY])


def test_an_object_that_pickle_can_copy_is_a_pickle() -> None:
    assert set(_object(_server(True).encode(Notebook()))) == {PICKLED_KEY}


@pytest.mark.parametrize(
    "value",
    [Notebook(), Text("x"), collections.defaultdict(int), {TYPE_KEY: "x"}],
    ids=["plain class", "str", "defaultdict", "marker"],
)
def test_without_pickles_a_value_that_is_neither_plain_nor_typed_json_is_a_reference(value: Any) -> None:
    server = _server(False)

    encoded = server.encode(value)

    assert _is_reference(encoded)
    assert server.decode(encoded) is value


def test_an_object_whose_class_defines_its_own_pickling_is_taken_apart() -> None:
    server = _server(True)
    cart = Cart("apple")

    encoded = server.encode(LabelledCart("fruit", cart))

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert _persistent_ids(encoded) == [reference_to("ref-1", cart)]
    decoded = _client(True).decode(encoded)
    assert type(decoded) is LabelledCart
    assert decoded.name == "fruit"
    # A remote object in the place of the cart.
    remote: Any = decoded.cart
    assert remote == Remote("ref-1", "value_types.Cart", "<Cart with 1 items>")
    assert server.decode(encoded, LabelledCart).cart is cart


@pytest.mark.parametrize("refusing", [Refusing(), RefusingWithValueError()], ids=["TypeError", "ValueError"])
def test_an_object_whose_own_pickling_refuses_is_a_reference(refusing: Any) -> None:
    assert _is_reference(_server(True).encode(refusing))
    # Also as a part of a value that is pickled.
    assert _persistent_ids(_server(True).encode((refusing, 1))) == [reference_to("ref-1", refusing)]


def test_without_keeping_references_an_object_with_a_lock_fails_as_before() -> None:
    with pytest.raises(TypeError, match=r"_thread\.lock"):
        WITH_PICKLES.encode(Cart())
    with pytest.raises(TypeError, match=r"value_types\.Cart"):
        WITHOUT_PICKLES.encode(Cart())


def test_a_reference_in_a_list_without_pickles_is_json() -> None:
    cart = Cart()

    assert _server(False).encode([cart, 1]) == [reference_to("ref-1", cart), 1]


def test_a_reference_in_a_list_with_pickles_decodes_to_a_remote_object() -> None:
    encoded = _server(True).encode([Cart("apple"), 1])

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert _client(True).decode(encoded) == [Remote("ref-1", "value_types.Cart", "<Cart with 1 items>"), 1]


def test_a_reference_in_a_tuple_without_pickles() -> None:
    cart = Cart()

    assert _server(False).encode((cart, 1)) == {TYPE_KEY: "tuple", "value": [reference_to("ref-1", cart), 1]}


@PICKLES
def test_a_reference_in_a_field_of_a_dataclass(pickles: bool) -> None:
    server = _server(pickles)
    cart = Cart()

    encoded = server.encode(Holder(item=cart), Holder)

    if pickles:
        # The field declares no type, so with pickles the whole value is one pickle, with the reference in it.
        assert _persistent_ids(encoded) == [reference_to("ref-1", cart)]
    else:
        assert encoded == {"item": reference_to("ref-1", cart)}
    assert server.decode(encoded, Holder).item is cart


def test_a_reference_in_a_pickle_is_a_persistent_id() -> None:
    server = _server(True)
    cart = Cart()

    encoded = server.encode((cart, Point(x=1, y=2)))

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert _persistent_ids(encoded) == [reference_to("ref-1", cart)]
    decoded = server.decode(encoded, tuple[Cart, Point])
    assert decoded[0] is cart
    assert decoded[1] == Point(x=1, y=2)


@PICKLES
def test_the_same_object_gets_the_same_reference(pickles: bool) -> None:
    server = _server(pickles)
    cart = Cart()

    first, second = _client(pickles).decode(server.encode([cart, cart]), list[Remote])
    again = _client(pickles).decode(server.encode(cart), Remote)

    assert first.ref == second.ref == again.ref == "ref-1"


class _EqualCart(Cart):
    """A cart that equals every other cart."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Cart)

    __hash__ = Cart.__hash__


@PICKLES
def test_equal_objects_get_different_references(pickles: bool) -> None:
    server = _server(pickles)
    one, other = _EqualCart(), _EqualCart()
    assert one == other

    first, second = _client(pickles).decode(server.encode([one, other]), list[Remote])

    assert first.ref != second.ref


@dataclasses.dataclass
class _CountedPoint:
    """A value that pickles today, which counts how often pickle reduces it."""

    x: int
    reductions: ClassVar[int] = 0

    def __reduce_ex__(self, protocol: Any) -> Any:
        _CountedPoint.reductions += 1
        return super().__reduce_ex__(protocol)


def test_only_the_references_that_a_value_holds_count() -> None:
    references = ServerSide()
    server = ValueFormat(5, references=references)
    lock = threading.Lock()

    # The walk keeps the lock as a reference, and then the whole value needs a pickle, which leaves the lock out.
    encoded = server.encode(Partial(lock, Notebook()), Partial)

    assert _persistent_ids(encoded) == []
    assert references.objects == {}
    assert references.counts == {}


def test_a_value_that_pickles_today_is_pickled_once() -> None:
    _CountedPoint.reductions = 0

    encoded = _server(True).encode([_CountedPoint(1)])

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert _CountedPoint.reductions == 1


# --- classes with a form of their own -------------------------------------------------------------------------------


@FORMATS
def test_a_class_with_its_own_form_travels_in_it_for_its_declared_type(value_format: ValueFormat) -> None:
    encoded = value_format.encode(Vector(1, 2), Vector)

    assert encoded == {"dx": 1, "dy": 2}
    assert _same(value_format.decode(encoded, Vector), Vector(1, 2))


def test_a_class_with_its_own_form_names_its_type_without_pickles() -> None:
    encoded = WITHOUT_PICKLES.encode(Vector(1, 2))

    assert encoded == {TYPE_KEY: "value_types.Vector", "value": {"dx": 1, "dy": 2}}
    assert _same(WITHOUT_PICKLES.decode(encoded), Vector(1, 2))


def test_a_class_with_its_own_form_is_pickled_without_a_declared_type() -> None:
    encoded = WITH_PICKLES.encode(Vector(1, 2))

    assert set(_object(encoded)) == {PICKLED_KEY}
    assert _same(WITH_PICKLES.decode(encoded), Vector(1, 2))


def test_a_form_can_be_a_scalar() -> None:
    encoded = WITHOUT_PICKLES.encode(Mode("control"))

    assert encoded == {TYPE_KEY: "value_types.Mode", "value": "control"}
    assert _same(WITHOUT_PICKLES.decode(encoded), Mode("control"))
    assert WITHOUT_PICKLES.encode(Mode("control"), Mode) == "control"


def test_a_typed_value_can_be_a_part_of_a_form() -> None:
    labelled = Labelled(Vector(1, 2), "a")

    encoded = WITHOUT_PICKLES.encode(labelled)

    assert encoded == {
        TYPE_KEY: "value_types.Labelled",
        "value": {"at": {TYPE_KEY: "value_types.Vector", "value": {"dx": 1, "dy": 2}}, "label": "a"},
    }
    assert _same(WITHOUT_PICKLES.decode(encoded), labelled)


def test_a_reference_can_be_a_part_of_a_form() -> None:
    cart = Cart("apple")

    encoded = _server(False).encode(Holding(cart))

    assert encoded == {TYPE_KEY: "value_types.Holding", "value": {"cart": reference_to("ref-1", cart)}}
    decoded = _client(False).decode(encoded)
    assert type(decoded) is Holding
    assert decoded.cart == Remote("ref-1", "value_types.Cart", "<Cart with 1 items>")


def test_a_class_with_only_one_method_has_no_form() -> None:
    with pytest.raises(TypeError, match=r"value_types\.HalfForm"):
        WITHOUT_PICKLES.encode(HalfForm())


@FORMATS
def test_a_form_that_the_class_refuses_does_not_fit(value_format: ValueFormat) -> None:
    with pytest.raises(ValueError, match=r"value_types\.Vector: 'dy'$"):
        value_format.decode({"dx": 1}, Vector)


def test_decoding_builds_a_class_with_its_own_form_by_its_name() -> None:
    decoded = WITHOUT_PICKLES.decode([{TYPE_KEY: "value_types.Vector", "value": {"dx": 1, "dy": 2}}])

    assert decoded == [Vector(1, 2)]


@pytest.mark.parametrize(
    ("value", "form"),
    [(Span(1, 2), {TYPE_KEY: "tuple", "value": [1, 2]}), (Nothing(), None)],
    ids=["typed value", "null"],
)
def test_a_form_that_the_receiver_would_misread_names_its_class_also_for_its_declared_type(
    value: Any, form: Any
) -> None:
    encoded = WITHOUT_PICKLES.encode(value, type(value))

    assert encoded == {TYPE_KEY: type_name(type(value)), "value": form}
    assert _same(WITHOUT_PICKLES.decode(encoded, type(value)), value)


def test_a_form_that_is_a_reference_names_its_class_also_for_its_declared_type() -> None:
    cart = Cart()

    encoded = _server(False).encode(Wrapping(cart), Wrapping)

    assert encoded == {TYPE_KEY: "value_types.Wrapping", "value": reference_to("ref-1", cart)}
    decoded = _client(False).decode(encoded, Wrapping)
    assert type(decoded) is Wrapping
    assert decoded.inner == Remote("ref-1", "value_types.Cart", "<Cart with 0 items>")


@pytest.mark.parametrize("references", [ServerSide, ClientSide], ids=["server", "client"])
def test_a_class_with_its_own_form_that_pickle_cannot_copy_travels_in_its_form_with_pickles(
    references: type[References[Any]],
) -> None:
    value_format = ValueFormat(5, references=references())

    alone = value_format.encode(ExtVector(1, 2))
    in_a_tuple = value_format.encode((ExtVector(1, 2), 1))

    assert alone == {TYPE_KEY: "value_types.ExtVector", "value": {"dx": 1, "dy": 2}}
    assert set(_object(in_a_tuple)) == {PICKLED_KEY}
    assert value_format.decode(in_a_tuple) == (ExtVector(1, 2), 1)


def test_a_form_that_cannot_be_made_names_the_class() -> None:
    with pytest.raises(TypeError, match=r"^The form of a value of 'value_types\.BrokenForm' cannot be made: "):
        WITHOUT_PICKLES.encode(BrokenForm())
