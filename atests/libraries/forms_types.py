"""Types of the tests of classes with a form of their own, on the module search path of client and server."""

from typing import Any


class Vector:
    """A class with a form of its own: an object with ``dx`` and ``dy``, which have to be integers."""

    def __init__(self, dx: Any, dy: Any) -> None:
        self.dx = dx
        self.dy = dy

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Vector) and (other.dx, other.dy) == (self.dx, self.dy)

    def __hash__(self) -> int:
        return hash((self.dx, self.dy))

    def __repr__(self) -> str:
        return f"Vector({self.dx!r}, {self.dy!r})"

    def __json_form__(self) -> dict[str, Any]:
        return {"dx": self.dx, "dy": self.dy}

    @classmethod
    def __from_json_form__(cls, form: Any) -> "Vector":
        if type(form) is not dict or type(form.get("dx")) is not int or type(form.get("dy")) is not int:
            raise ValueError("dx and dy must be integers")
        return cls(form["dx"], form["dy"])


class BrokenVector(Vector):
    """A vector whose form cannot be made."""

    def __json_form__(self) -> dict[str, Any]:
        raise RuntimeError("the vector is broken")
