"""A type that only the server has: the client cannot import this folder."""

import threading
from dataclasses import dataclass


@dataclass
class OnlyOnTheServer:
    value: int


class ServerOnlyCart:
    """A cart that pickle cannot copy, since it holds a lock."""

    def __init__(self) -> None:
        self.lock = threading.Lock()

    def __repr__(self) -> str:
        return "<ServerOnlyCart>"
