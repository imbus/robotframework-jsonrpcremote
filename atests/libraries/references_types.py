"""Types of the tests of objects that stay on the server, on the module search path of client and server."""

import threading


class Cart:
    """A cart that pickle cannot copy, since it holds a lock."""

    def __init__(self, name: str = "cart") -> None:
        self.name = name
        self.lock = threading.Lock()
        self.items: list[str] = []

    def __repr__(self) -> str:
        return f"<Cart {self.name} with {len(self.items)} items>"


class CartRef:
    """What the converter of ReferencesLib makes from the name of a cart or from a cart."""

    def __init__(self, name: str, cart: Cart | None = None) -> None:
        self.name = name
        self.cart = cart
