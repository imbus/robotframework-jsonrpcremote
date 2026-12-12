"""Test-only library, loaded on the server: sets and reads variables of each scope, and has a listener of its own.

The listener appends what it hears of the client's suites, tests and user keywords to a file with a fixed name in the
temp directory, as ``GlobalCounterLib`` does; suites remove the file before they start the server. At the end of a
test or suite, it removes the files that were opened for it, as a library closes what a test opened.
"""

import gc
import os
import tempfile
from typing import Any

from robot import result, running
from robot.libraries.BuiltIn import BuiltIn

EVENTS_FILE = os.path.join(tempfile.gettempdir(), "jsonrpcremote-scopes-events.txt")


def record(line: str) -> None:
    with open(EVENTS_FILE, "a", encoding="utf-8") as file:
        file.write(f"{line}\n")


def _message(outcome: Any) -> str:
    return " | ".join(outcome.message.splitlines())


class _Kept:
    """An object that a test variable keeps; counts the objects that are alive."""

    alive = 0

    def __init__(self) -> None:
        _Kept.alive += 1

    def __del__(self) -> None:
        _Kept.alive -= 1


class _Listener:
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(self) -> None:
        self.opened_for_test: list[str] = []
        self.opened_for_suite: list[str] = []
        self.fail_at_end_test = False

    def start_suite(self, data: running.TestSuite, result: result.TestSuite) -> None:
        record(f"start_suite {result.full_name}")

    def end_suite(self, data: running.TestSuite, result: result.TestSuite) -> None:
        record(f"end_suite {result.full_name} {result.status}")
        self._close(self.opened_for_suite)

    def start_test(self, data: running.TestCase, result: result.TestCase) -> None:
        record(f"start_test {result.name}")

    def end_test(self, data: running.TestCase, result: result.TestCase) -> None:
        record(f"end_test {result.name} {result.status} {_message(result)}".rstrip())
        self._close(self.opened_for_test)
        if self.fail_at_end_test:
            self.fail_at_end_test = False
            raise RuntimeError("cleanup failed")

    def start_user_keyword(self, data: running.Keyword, implementation: Any, result: result.Keyword) -> None:
        record(f"start_user_keyword {result.name} {list(data.args)} {result.type}")

    def end_user_keyword(self, data: running.Keyword, implementation: Any, result: result.Keyword) -> None:
        record(f"end_user_keyword {result.name} {result.status}")

    @staticmethod
    def _close(paths: list[str]) -> None:
        while paths:
            os.remove(paths.pop())


class ScopesLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self) -> None:
        self.ROBOT_LIBRARY_LISTENER = _Listener()

    def set_variable_in_scope(self, name: str, value: str, scope: str) -> None:
        """Sets ``${name}`` on the server with the scope ``LOCAL``, ``TEST``, ``SUITE``, ``SUITES`` or ``GLOBAL``."""
        builtin = BuiltIn()
        variable = f"${{{name}}}"
        if scope == "LOCAL":
            builtin.set_local_variable(variable, value)
        elif scope == "TEST":
            builtin.set_test_variable(variable, value)
        elif scope == "SUITE":
            builtin.set_suite_variable(variable, value)
        elif scope == "SUITES":
            builtin.set_suite_variable(variable, value, "children=True")
        elif scope == "GLOBAL":
            builtin.set_global_variable(variable, value)
        else:
            raise ValueError(f"Unknown scope '{scope}'.")

    def read_variable(self, name: str) -> Any:
        """Returns the value of ``${name}`` on the server, or ``None`` if there is no such variable."""
        return BuiltIn().get_variable_value(f"${{{name}}}")

    def names(self) -> list[Any]:
        """Returns ``${SUITE NAME}`` and ``${TEST NAME}`` on the server."""
        builtin = BuiltIn()
        return [builtin.get_variable_value("${SUITE NAME}"), builtin.get_variable_value("${TEST NAME}")]

    def turn_off_garbage_collector(self) -> None:
        """Objects go only when their last reference does, not in a later collection."""
        gc.disable()

    def keep_object_in_test_variable(self) -> None:
        BuiltIn().set_test_variable("${kept}", _Kept())

    def live_objects(self) -> int:
        """Returns how many objects of ``Keep Object In Test Variable`` are alive."""
        return _Kept.alive

    def open_for_the_test(self, path: str) -> None:
        """Creates the file ``path``; the listener removes it when the test ends."""
        open(path, "w").close()
        self.ROBOT_LIBRARY_LISTENER.opened_for_test.append(path)

    def open_for_the_suite(self, path: str) -> None:
        """Creates the file ``path``; the listener removes it when the suite ends."""
        open(path, "w").close()
        self.ROBOT_LIBRARY_LISTENER.opened_for_suite.append(path)

    def fail_in_the_listener_at_the_end_of_the_test(self) -> None:
        self.ROBOT_LIBRARY_LISTENER.fail_at_end_test = True
