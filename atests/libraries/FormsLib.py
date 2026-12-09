"""Test-only library whose keywords return and take a class with a form of its own."""

import math

from forms_types import BrokenVector, Vector


class FormsLib:
    def make_vector(self, dx: int, dy: int) -> Vector:
        return Vector(dx, dy)

    def make_any_vector(self, dx: int, dy: int):  # type: ignore[no-untyped-def]
        """Returns a vector without a declared return type."""
        return Vector(dx, dy)

    def length_of(self, vector: Vector) -> float:
        return math.hypot(vector.dx, vector.dy)

    def make_bad_form(self) -> Vector:
        """Returns a vector whose form ``Vector.__from_json_form__`` refuses."""
        return Vector("one", 2)

    def make_broken_vector(self) -> Vector:
        """Returns a vector whose form cannot be made, so that the server cannot send it."""
        return BrokenVector(1, 2)
