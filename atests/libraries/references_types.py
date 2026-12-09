"""Types of the tests of objects that stay on the server, on the module search path of client and server."""

import threading
from collections.abc import Callable, Iterator
from typing import Any


class computed:  # noqa: N801 - named as the decorators that it stands for
    """A descriptor without ``__set__`` that computes a value, as the cached properties of many libraries are."""

    def __init__(self, function: Callable[[Any], Any]) -> None:
        self.function = function

    def __get__(self, instance: object, owner: type | None = None) -> Any:
        return self if instance is None else self.function(instance)


class Cart:
    """A cart that pickle cannot copy, since it holds a lock; sized and iterable over its items."""

    def __init__(self, name: str = "cart") -> None:
        self.name = name
        self.lock = threading.Lock()
        self.items: list[str] = []

    def __repr__(self) -> str:
        return f"<Cart {self.name} with {len(self.items)} items>"

    def add_item(self, item: str) -> int:
        """Adds ``item``; the number of items then. Fails for the item ``bad item``."""
        self._check(item)
        self.items.append(item)
        return len(self.items)

    def merge(self, other: "Cart") -> int:
        """Moves the items of ``other`` into this cart; the number of items then."""
        self.items += other.items
        other.items = []
        return len(self.items)

    def _check(self, item: str) -> None:
        if item == "bad item":
            raise ValueError("bad item")

    @computed
    def size(self) -> int:
        return len(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self) -> Iterator[str]:
        return iter(self.items)

    def __getitem__(self, index: int | slice) -> str | list[str]:
        return self.items[index]


class Label:
    """A label that pickle cannot copy, equal to a label and to a text with the same text, hashed by its text."""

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


class CartRef:
    """What the converter of ReferencesLib makes from the name of a cart or from a cart."""

    def __init__(self, name: str, cart: Cart | None = None) -> None:
        self.name = name
        self.cart = cart
