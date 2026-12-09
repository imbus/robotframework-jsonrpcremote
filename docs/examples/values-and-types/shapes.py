"""The types that client and server share: both import this module by its name, shapes."""

from dataclasses import dataclass
from enum import Enum


@dataclass
class Point:
    x: int
    y: int


class Color(Enum):
    RED = "red"
    GREEN = "green"


class Offset:
    """A shift on the drawing, which states its own form: an array of two integers."""

    def __init__(self, dx: int, dy: int) -> None:
        self.dx = dx
        self.dy = dy

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Offset) and (other.dx, other.dy) == (self.dx, self.dy)

    def __hash__(self) -> int:
        return hash((self.dx, self.dy))

    def __json_form__(self) -> list[int]:
        return [self.dx, self.dy]

    @classmethod
    def __from_json_form__(cls, form: object) -> "Offset":
        # The form comes from the other side: check it before using it.
        if type(form) is not list or len(form) != 2 or not all(type(part) is int for part in form):
            raise ValueError("an offset is an array of two integers")
        return cls(form[0], form[1])
