"""Test-only library, loaded on the server: a keyword that Robot Framework cannot create, since it gives a type to an
argument that it does not have."""

from robot.api.deco import keyword


class BrokenKeywordLib:
    @keyword(types={"missing": int})
    def add_items(self, count: str) -> None:
        pass

    def ping(self) -> str:
        return "pong"
