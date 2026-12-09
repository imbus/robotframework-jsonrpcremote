"""Types for the tests of the value format, in a module of their own, so that their names are ``value_types.*``."""

import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum, Flag, IntEnum, IntFlag
from typing import Any, ClassVar, NamedTuple, NotRequired, Protocol, TypedDict, runtime_checkable

import typing_extensions


@dataclass
class Point:
    x: int
    y: int


@dataclass
class Event:
    """A dataclass whose fields have types with forms of their own."""

    name: str
    at: datetime
    where: Point
    tags: tuple[str, ...] = ()
    seen: int = field(default=0, init=False)


class Pair(NamedTuple):
    first: int
    second: str


class Color(Enum):
    RED = "red"
    GREEN = "green"


class Level(IntEnum):
    LOW = 1
    HIGH = 2


class Outer:
    @dataclass
    class Inner:
        value: int


class Text(str):
    """A subclass of a JSON type that is no enum."""


class Widget:
    """An object of a class that has no form: no dataclass, enum or named tuple."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Widget) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)


class Cart:
    """An object that pickle cannot copy, since it holds a lock; sized and iterable over its items."""

    def __init__(self, *items: str, name: str = "cart") -> None:
        self.name = name
        self.lock = threading.Lock()
        self.items = list(items)

    def __repr__(self) -> str:
        return f"<Cart with {len(self.items)} items>"

    def add_item(self, item: str) -> int:
        """Adds ``item``; the number of items then."""
        self._check()
        self.items.append(item)
        return len(self.items)

    def merge(self, other: "Cart") -> int:
        """Moves the items of ``other`` into this cart; the number of items then."""
        self.items += other.items
        other.items = []
        return len(self.items)

    def _check(self) -> None:
        if len(self.items) >= 100:
            raise ValueError("the cart is full")

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self) -> Iterator[str]:
        return iter(self.items)


class Label:
    """An object that pickle cannot copy, equal to a label and to a text with the same text, hashed by its text."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.lock = threading.Lock()

    def __repr__(self) -> str:
        return f"Label({self.text!r})"

    def __eq__(self, other: object) -> bool:
        if isinstance(other, Label):
            return other.text == self.text
        if isinstance(other, str):
            return other == self.text
        return NotImplemented

    def __hash__(self) -> int:
        return hash(self.text)


class Unhashable:
    """An object that pickle cannot copy and that has no hash."""

    __hash__ = None  # type: ignore[assignment]

    def __init__(self) -> None:
        self.lock = threading.Lock()


# The items that ``numbers`` produced, in order.
PRODUCED: list[int] = []


def numbers(count: int) -> Iterator[int]:
    """A generator of the numbers from 1 to ``count`` that records each number that it produces in ``PRODUCED``."""
    for number in range(1, count + 1):
        PRODUCED.append(number)
        yield number


class BadRepr(Cart):
    """A cart whose ``repr()`` fails."""

    def __repr__(self) -> str:
        raise RuntimeError("no repr")


class SlottedCart:
    """An object that pickle cannot copy and that allows no weak references; counts how many were deleted."""

    __slots__ = ("lock",)
    deleted: ClassVar[int] = 0

    def __init__(self) -> None:
        self.lock = threading.Lock()

    def __del__(self) -> None:
        SlottedCart.deleted += 1


class Notebook:
    """An object of a plain class that pickle can copy."""

    def __init__(self, title: str = "notes") -> None:
        self.title = title

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Notebook) and type(other) is type(self) and other.title == self.title

    def __hash__(self) -> int:
        return hash(self.title)


@dataclass
class Holder:
    item: Any


class ThreadBound:
    """An object that works only in the thread that made it; records uses and deletions in any other thread."""

    violations: ClassVar[list[str]] = []

    def __init__(self) -> None:
        self.thread = threading.get_ident()
        # Pickle cannot copy it, as for an object of an extension type that works only in its own thread.
        self.lock = threading.Lock()

    def use(self) -> str:
        if threading.get_ident() != self.thread:
            ThreadBound.violations.append("used in another thread")
        return "used"

    def __del__(self) -> None:
        if threading.get_ident() != self.thread:
            ThreadBound.violations.append("deleted in another thread")


@dataclass
class Partial:
    """A dataclass whose own pickling leaves out its first field."""

    left_out: Any
    kept: Any

    def __getstate__(self) -> dict[str, Any]:
        return {"kept": self.kept}

    def __setstate__(self, state: dict[str, Any]) -> None:
        self.left_out = None
        self.kept = state["kept"]


class LabelledCart:
    """A value whose class defines its own pickling: a name, and a cart that pickle cannot copy."""

    def __init__(self, name: str, cart: Cart) -> None:
        self.name = name
        self.cart = cart

    def __reduce__(self) -> tuple[Any, ...]:
        return (LabelledCart, (self.name, self.cart))


class Refusing:
    """An object whose own pickling refuses, as a handle does."""

    def __getstate__(self) -> Any:
        raise TypeError("a Refusing cannot be pickled")


class RefusingWithValueError:
    """An object whose own pickling refuses with an error other than ``TypeError``, as ctypes pointers do."""

    def __reduce__(self) -> Any:
        raise ValueError("a RefusingWithValueError cannot be pickled")


class Vector:
    """A class with a form of its own, an object with ``dx`` and ``dy``."""

    def __init__(self, dx: int, dy: int) -> None:
        self.dx = dx
        self.dy = dy

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Vector) and (other.dx, other.dy) == (self.dx, self.dy)

    def __hash__(self) -> int:
        return hash((self.dx, self.dy))

    def __repr__(self) -> str:
        return f"Vector({self.dx}, {self.dy})"

    def __json_form__(self) -> dict[str, Any]:
        return {"dx": self.dx, "dy": self.dy}

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Vector":
        return cls(form["dx"], form["dy"])


class Labelled:
    """A class whose form holds a typed value: a ``Vector`` and a label."""

    def __init__(self, at: Vector, label: str) -> None:
        self.at = at
        self.label = label

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Labelled) and (other.at, other.label) == (self.at, self.label)

    def __hash__(self) -> int:
        return hash((self.at, self.label))

    def __json_form__(self) -> dict[str, Any]:
        return {"at": self.at, "label": self.label}

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Labelled":
        return cls(form["at"], form["label"])


class Mode:
    """A class whose form is a text."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Mode) and other.name == self.name

    def __hash__(self) -> int:
        return hash(self.name)

    def __json_form__(self) -> str:
        return self.name

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Mode":
        return cls(form)


class HalfForm:
    """A class with only one of the two methods of the form protocol, which therefore has no form."""

    def __json_form__(self) -> dict[str, Any]:
        return {}


class Holding:
    """A class whose form holds an object, such as a ``Cart``, that stays on the server."""

    def __init__(self, cart: Any) -> None:
        self.cart = cart

    def __json_form__(self) -> dict[str, Any]:
        return {"cart": self.cart}

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Holding":
        return cls(form["cart"])


class Span:
    """A class whose form is a tuple, a typed value."""

    def __init__(self, start: int, end: int) -> None:
        self.start = start
        self.end = end

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Span) and (other.start, other.end) == (self.start, self.end)

    def __hash__(self) -> int:
        return hash((self.start, self.end))

    def __json_form__(self) -> tuple[int, int]:
        return (self.start, self.end)

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Span":
        if type(form) is not tuple:
            raise TypeError(f"the form of a span is a tuple, not {form!r}")
        return cls(*form)


class Nothing:
    """A class whose form is ``None``."""

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Nothing)

    def __hash__(self) -> int:
        return 0

    def __json_form__(self) -> None:
        return None

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Nothing":
        return cls()


class Wrapping:
    """A class whose form is the object that it wraps, such as a ``Cart`` that stays on the server."""

    def __init__(self, inner: Any) -> None:
        self.inner = inner

    def __json_form__(self) -> Any:
        return self.inner

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Wrapping":
        return cls(form)


class ExtVector(Vector):
    """A class with a form of its own that pickle cannot copy, as an extension type without pickle support."""

    def __reduce_ex__(self, protocol: Any) -> Any:
        raise TypeError("cannot pickle 'ExtVector' object")

    def __repr__(self) -> str:
        return f"ExtVector({self.dx}, {self.dy})"


class BrokenForm:
    """A class whose ``__json_form__`` fails."""

    def __json_form__(self) -> Any:
        raise RuntimeError("no form today")

    @classmethod
    def __from_json_form__(cls, form: Any) -> "BrokenForm":
        return cls()


class Plan(TypedDict):
    """A ``TypedDict`` whose keys have types with forms of their own."""

    when: datetime
    point: Point


class Limits(typing_extensions.TypedDict):
    """A ``TypedDict`` of ``typing_extensions``, whose key carries markers around its type."""

    limit: NotRequired[typing_extensions.ReadOnly[Decimal]]


class Unresolvable(TypedDict):
    """A ``TypedDict`` whose key refers to a name that does not exist."""

    when: "NoSuchName"  # type: ignore[name-defined]  # noqa: F821


class Shape(Protocol):
    """A protocol that is not ``runtime_checkable``."""

    def area(self) -> float: ...


@runtime_checkable
class WithSize(Protocol):
    """A ``runtime_checkable`` protocol with a data member, which ``issubclass`` refuses."""

    size: int


@runtime_checkable
class Items[T](Protocol):
    """A generic ``runtime_checkable`` protocol that ``list`` belongs to."""

    def __iter__(self) -> Iterator[T]: ...


class FormLike(Protocol):
    """A protocol that names both methods of a form."""

    def __json_form__(self) -> Any: ...

    @classmethod
    def __from_json_form__(cls, form: Any) -> "FormLike": ...


class Perm(Flag):
    R = 4
    W = 2
    X = 1
    RW = 6


class IPerm(IntFlag):
    R = 4
    W = 2
    X = 1
