"""Runs Python's garbage collection in the Robot run, for the tests of objects that stay on the server."""

import gc


class GarbageLib:
    def collect_garbage(self) -> None:
        """Runs a full collection: Robot Framework frees the variables of an ended keyword or test only in one."""
        gc.collect()
