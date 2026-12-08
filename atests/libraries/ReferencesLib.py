"""Test-only library whose keywords return objects that stay on the server, and take them back.

It keeps only weak references to the carts that it opens, so a cart lives as long as the server keeps it for a client.
"""

import threading
import time
import weakref
from typing import ClassVar

from references_types import Cart, CartRef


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

    def wait_a_moment(self, seconds: float = 1.0) -> None:
        """Keeps the thread that runs the keywords busy."""
        time.sleep(seconds)
