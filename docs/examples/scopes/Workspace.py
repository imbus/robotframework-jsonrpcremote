from robot import result, running
from robot.libraries.BuiltIn import BuiltIn


class Workspace:
    """Keeps the project of a test in a test variable, and closes the documents of a test when the test ends."""

    ROBOT_LIBRARY_SCOPE = "GLOBAL"
    ROBOT_LISTENER_API_VERSION = 3

    def __init__(self) -> None:
        # The library is its own listener. Its listener methods start with an underscore, so they are no keywords.
        self.ROBOT_LIBRARY_LISTENER = self
        self.documents: list[str] = []

    def set_project(self, name: str) -> None:
        """Sets the project of the current test."""
        BuiltIn().set_test_variable("${PROJECT}", name)

    def project(self) -> str:
        """Returns the project of the current test, or ``none``."""
        return str(BuiltIn().get_variable_value("${PROJECT}", "none"))

    def open_document(self, name: str) -> None:
        """Opens a document; it stays open until the test ends."""
        self.documents.append(name)

    def open_documents(self) -> list[str]:
        """Returns the documents that are open."""
        return list(self.documents)

    def _end_test(self, data: running.TestCase, result: result.TestCase) -> None:
        # Closes what the test opened, as a library such as Browser closes the pages of a test.
        self.documents.clear()
