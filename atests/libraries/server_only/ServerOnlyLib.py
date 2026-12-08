"""Test-only library that only the server can import, as in a container.

`atests/library/server_only_library.robot` starts its server with this folder on the module search path. The Robot
run has no path to it, so the client cannot import the classes of the defaults.
"""

from enum import Enum
from typing import Any

from ServerOnlyTypes import ServerOnlyCart


class Button(Enum):
    LEFT = 1
    RIGHT = 2


class ServerOnlyLib:
    def click(self, button: Button = Button.LEFT) -> str:
        """Returns the name of the button."""
        return button.name

    def call(self, f: Any = lambda: 1) -> Any:
        """Returns what ``f`` returns; its default cannot be pickled."""
        return f()

    def describe_server_only_cart(self, cart: str | ServerOnlyCart) -> str:
        """Says whether the argument is a cart or a text."""
        return "a cart" if isinstance(cart, ServerOnlyCart) else f"the text {cart}"

    def open_server_only_cart(self) -> ServerOnlyCart:
        """Returns an object that stays on the server, of a class that the client cannot import."""
        return ServerOnlyCart()
