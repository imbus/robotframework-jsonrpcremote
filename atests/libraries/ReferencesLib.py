"""Test-only library whose keywords return objects that stay on the server, and take them back.

It keeps only weak references to the carts that it opens, so a cart lives as long as the server keeps it for a client.
"""

import threading
import time
import weakref
from collections.abc import Iterator
from typing import Any, ClassVar

from references_types import Cart, CartRef, Label


class SlottedCart:
    """A cart that pickle cannot copy and that allows no weak references."""

    __slots__ = ("items", "lock")

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.items = ["apple", "pear"]

    def __repr__(self) -> str:
        return f"<SlottedCart with {len(self.items)} items>"


class ThreadBound:
    """An object that works only in the thread that made it, like an iterator of PlatynUI; pickle cannot copy it.

    It records each use and each deletion in another thread, and counts the objects that are alive.
    """

    violations: ClassVar[list[str]] = []
    alive: ClassVar[int] = 0

    def __init__(self) -> None:
        self.thread = threading.get_ident()
        self.lock = threading.Lock()
        ThreadBound.alive += 1

    def use(self) -> str:
        if threading.get_ident() != self.thread:
            ThreadBound.violations.append("used in another thread")
        return "used"

    def __del__(self) -> None:
        ThreadBound.alive -= 1
        if threading.get_ident() != self.thread:
            ThreadBound.violations.append("deleted in another thread")


class Recorder:
    """An object that records each attribute that is read of it and each operation on it; pickle cannot copy it.

    It does not record ``__class__``, which ``isinstance()`` reads of any object whose type it does not match.
    """

    def __init__(self) -> None:
        object.__setattr__(self, "_uses", [])
        object.__setattr__(self, "_lock", threading.Lock())

    def __getattribute__(self, name: str) -> Any:
        if name != "__class__":
            object.__getattribute__(self, "_uses").append(name)
        return object.__getattribute__(self, name)

    def __bool__(self) -> bool:
        object.__getattribute__(self, "_uses").append("bool")
        return True

    def __repr__(self) -> str:
        return "<Recorder>"


class MissingItemError(AttributeError):
    """What a shelf raises for an attribute that it does not have: a subclass of ``AttributeError``."""


class Shelf:
    """A sequence with ``__getitem__`` and ``__len__`` only, as some extension types are; pickle cannot copy it."""

    def __init__(self, *items: str) -> None:
        self.items = list(items)
        self.lock = threading.Lock()

    def __getitem__(self, index: int) -> str:
        return self.items[index]

    def __len__(self) -> int:
        return len(self.items)

    def __getattr__(self, name: str) -> Any:
        raise MissingItemError(f"the shelf has no {name}")

    def __repr__(self) -> str:
        return f"<Shelf with {len(self.items)} items>"


class Factory:
    """An object that pickle cannot copy, whose method makes an object late, for a call that the client gives up."""

    def __init__(self) -> None:
        self.lock = threading.Lock()

    def make_later(self, seconds: float) -> ThreadBound:
        time.sleep(seconds)
        return ThreadBound()


class Greeter:
    """A callable object that pickle cannot copy, which takes a named argument."""

    def __init__(self) -> None:
        self.lock = threading.Lock()

    def __call__(self, name: str, greeting: str = "Hello") -> str:
        return f"{greeting}, {name}"


# The numbers that the generators of ``Numbers`` produced, in order.
_PRODUCED: list[int] = []


def _numbers(count: int) -> Iterator[int]:
    for number in range(1, count + 1):
        _PRODUCED.append(number)
        yield number


def _cart_ref(value: str | Cart) -> CartRef:
    """The converter for ``CartRef``: from the name of a cart, or from a cart."""
    if isinstance(value, Cart):
        return CartRef(value.name, value)
    return CartRef(value)


class ReferencesLib:
    ROBOT_LIBRARY_CONVERTERS: ClassVar[dict[type, object]] = {CartRef: _cart_ref}

    def __init__(self) -> None:
        self._carts: weakref.WeakSet[Cart] = weakref.WeakSet()

    def open_cart(self, name: str = "cart") -> Cart:
        cart = Cart(name)
        self._carts.add(cart)
        return cart

    def add_item(self, cart: Cart, item: str) -> None:
        cart.items.append(item)

    def count_items(self, cart: Cart) -> int:
        return len(cart.items)

    def return_cart(self, cart: Cart) -> Cart:
        return cart

    def same_cart(self, cart: Cart) -> None:
        """Fails unless ``cart`` is a cart that this library opened, and not a copy of one."""
        if not any(known is cart for known in self._carts):
            raise AssertionError(f"{cart!r} is not a cart that this library opened.")

    def live_carts(self) -> int:
        """The number of the carts that this library opened and that are still alive."""
        return len(self._carts)

    def open_slotted_cart(self) -> SlottedCart:
        return SlottedCart()

    def count_slotted_items(self, cart: SlottedCart) -> int:
        return len(cart.items)

    def open_carts(self, count: int = 2) -> list[Cart]:
        return [self.open_cart(f"cart {number}") for number in range(1, count + 1)]

    def open_two_carts(self) -> tuple[Cart, Cart]:
        return self.open_cart("first"), self.open_cart("second")

    def describe(self, cart: str | Cart) -> str:
        """Says whether the argument is a cart or a text."""
        return f"the cart {cart.name}" if isinstance(cart, Cart) else f"the text {cart}"

    def cart_name_from_ref(self, ref: CartRef) -> str:
        """The name of the cart; says so if the converter got a cart that this library opened."""
        if ref.cart is None:
            return ref.name
        self.same_cart(ref.cart)
        return f"{ref.name} (the cart itself)"

    def open_thread_bound(self) -> ThreadBound:
        return ThreadBound()

    def use_thread_bound(self, bound: ThreadBound) -> str:
        return bound.use()

    def thread_violations(self) -> list[str]:
        """What the objects of ThreadBound did in another thread than the one that made them."""
        return list(ThreadBound.violations)

    def thread_bound_alive(self) -> int:
        return ThreadBound.alive

    def change_cart_name(self, cart: Cart, name: str) -> None:
        cart.name = name

    def open_label(self, text: str = "OK") -> Label:
        return Label(text)

    def numbers(self, count: int = 10) -> Iterator[int]:
        """A generator of the numbers from 1 to ``count``, which records each number that it produces."""
        _PRODUCED.clear()
        return _numbers(count)

    def produced_items(self) -> list[int]:
        """The numbers that the generator of the last ``Numbers`` produced so far."""
        return list(_PRODUCED)

    def take_anything(self, value):
        """Takes any value as it arrives, without a type that Robot Framework would convert it to."""

    def open_shelf(self) -> Shelf:
        return Shelf("apple", "pear")

    def open_factory(self) -> Factory:
        return Factory()

    def open_greeter(self) -> Greeter:
        return Greeter()

    def open_recorder(self) -> Recorder:
        return Recorder()

    def uses_of(self, recorder: Recorder) -> list[str]:
        """What was read of ``recorder`` and done with it, without this read."""
        return list(object.__getattribute__(recorder, "_uses"))

    def wait_a_moment(self, seconds: float = 1.0) -> None:
        """Keeps the thread that runs the keywords busy."""
        time.sleep(seconds)
