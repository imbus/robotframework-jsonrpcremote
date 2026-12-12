"""Test-only library, loaded on the server, with the scope TEST: counts how often its constructor runs."""


class CountingTestLib:
    ROBOT_LIBRARY_SCOPE = "TEST"
    created = 0

    def __init__(self) -> None:
        CountingTestLib.created += 1

    def instances(self) -> int:
        """Returns how often the constructor has run in this process."""
        return CountingTestLib.created
