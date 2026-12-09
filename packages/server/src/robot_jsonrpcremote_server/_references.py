"""The objects that a session keeps on the server, and the references to them that its client gets."""

import itertools
import uuid
from collections.abc import Iterable

from robot_jsonrpcremote_protocol import REF_KEY, ReferenceForm, References, UnknownReferenceError, reference_to


class _Entry:
    """An object that the session keeps, with the text of its reference and the results that carried it."""

    __slots__ = ("count", "text", "value")

    def __init__(self, value: object, text: str) -> None:
        self.value = value
        self.text = text
        # The results that carried the reference and that the client has not released yet.
        self.count = 0


class SessionReferences(References[_Entry]):
    """The objects that one connection keeps, by strong references, until its client releases them.

    Only the thread that runs the keywords uses them: it made the objects, and some objects work only there. So
    they need no lock, and an object that the session drops is deleted in that thread. Nothing here refers back to
    its owner, so dropping an entry deletes its object at once, without the cyclic garbage collector.
    """

    keeps = True

    def __init__(self) -> None:
        # A text of another session, or of an object that was dropped, names nothing here instead of another object.
        self._prefix = uuid.uuid4().hex
        self._numbers = itertools.count(1)
        # The identity of an object is a safe key while the entry holds the object.
        self._by_id: dict[int, _Entry] = {}
        self._by_text: dict[str, _Entry] = {}
        # Set when the connection has ended: the session keeps nothing more.
        self._ended = False

    def __len__(self) -> int:
        return len(self._by_text)

    def keep(self, value: object, carried: dict[str, _Entry]) -> ReferenceForm:
        entry = self._by_id.get(id(value))
        if entry is None:
            if self._ended:
                raise ConnectionError("The connection of the session has ended; it keeps no more objects.")
            entry = _Entry(value, f"{self._prefix}.{next(self._numbers)}")
            self._by_id[id(value)] = entry
            self._by_text[entry.text] = entry
        carried[entry.text] = entry
        return reference_to(entry.text, value)

    def resolve(self, data: ReferenceForm, carried: dict[str, _Entry]) -> object:
        entry = self._by_text.get(data[REF_KEY])
        if entry is None:
            raise UnknownReferenceError(data[REF_KEY])
        return entry.value

    def count(self, carried: dict[str, _Entry]) -> None:
        # Arguments carry nothing to count: only results that were encoded in full add to ``carried``.
        for entry in carried.values():
            entry.count += 1

    def discard(self, carried: dict[str, _Entry]) -> None:
        for entry in carried.values():
            if entry.count == 0:
                self._drop(entry)

    def release(self, released: Iterable[tuple[str, int]]) -> None:
        """The client released these references, each for a number of results; unknown texts are ignored."""
        for text, count in released:
            entry = self._by_text.get(text)
            if entry is None:
                continue
            entry.count -= count
            if entry.count <= 0:
                self._drop(entry)

    def drop_all(self, end: bool = True) -> None:
        """Drop every object; with ``end``, the connection has ended, and the session keeps no more."""
        self._ended = self._ended or end
        self._by_id.clear()
        self._by_text.clear()

    def _drop(self, entry: _Entry) -> None:
        del self._by_id[id(entry.value)]
        del self._by_text[entry.text]
