"""Test-only library, loaded on the server: warns at the import of its module and in its constructor.

Its scope is GLOBAL, so that one import runs its constructor once.
"""

from robot.api import logger

logger.warn("ImportWarningLib: warning at the import of the module")


class ImportWarningLib:
    ROBOT_LIBRARY_SCOPE = "GLOBAL"

    def __init__(self) -> None:
        logger.warn("ImportWarningLib: no configuration found")
        logger.info("ImportWarningLib: info in the constructor")

    def ping(self) -> str:
        return "pong"
