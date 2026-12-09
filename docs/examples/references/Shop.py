import threading
from collections.abc import Iterator


class Cart:
    """A shopping cart. It holds a lock, which pickle cannot copy, so it stays on the server."""

    def __init__(self, owner: str) -> None:
        self.owner = owner
        self.items: list[str] = []
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return f"<Cart of {self.owner} with {len(self.items)} items>"

    def add(self, item: str) -> int:
        """Adds ``item``; the number of items then."""
        with self._lock:
            self.items.append(item)
            return len(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __iter__(self) -> Iterator[str]:
        return iter(list(self.items))


class Shop:
    def open_cart(self, owner: str) -> Cart:
        return Cart(owner)

    def add_item(self, cart: Cart, item: str) -> None:
        with cart._lock:
            cart.items.append(item)

    def items_in(self, cart: Cart) -> list[str]:
        return list(cart.items)
