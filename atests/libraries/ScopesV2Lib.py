"""Test-only library, loaded on the server, with a listener of API version 2 that records the end of each test.

It writes to the file of ``ScopesLib``, with ``v2`` in front.
"""

from typing import Any

from ScopesLib import record


class ScopesV2Lib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"
    ROBOT_LISTENER_API_VERSION = 2

    def __init__(self) -> None:
        self.ROBOT_LIBRARY_LISTENER = self

    def _end_test(self, name: str, attributes: dict[str, Any]) -> None:
        record(f"v2 end_test {name} {attributes['status']} {attributes['longname']}")

    def ping(self) -> str:
        return "pong"
