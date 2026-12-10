"""Types of TypedValuesLib, which client and server import by this module's name, as the protocol asks."""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum, Flag, IntEnum
from typing import Any, NamedTuple, Protocol, TypedDict


@dataclass
class Point:
    x: int
    y: int


class Pair(NamedTuple):
    first: int
    second: str


class Color(Enum):
    RED = "red"
    GREEN = "green"


class Level(IntEnum):
    LOW = 1
    HIGH = 2


class Plan(TypedDict):
    """Its keys have types that Robot Framework 7.2 converts: it fails on a key of a dataclass, also locally."""

    when: datetime
    color: Color


class Overrides(TypedDict, total=False):
    """As BareMetal's ``QuerySettingsDict``, which its waiting keywords take as ``query_overrides``."""

    timeout: float
    color: Color


class Perm(Flag):
    R = 4
    W = 2
    X = 1


class Shape(Protocol):
    """A protocol that is not ``runtime_checkable``."""

    def area(self) -> float: ...


class Serializable(Protocol):
    """A protocol that names both methods of a form."""

    def __json_form__(self) -> Any: ...

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Serializable": ...
