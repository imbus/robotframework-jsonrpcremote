from shapes import Color, Offset, Point


class Drawing:
    def move(self, point: Point, dx: int, dy: int) -> Point:
        """Returns ``point`` moved by ``dx`` and ``dy``."""
        return Point(point.x + dx, point.y + dy)

    def paint(self, point: Point, color: Color) -> str:
        """Returns a text with the name of ``color`` and the place of ``point``."""
        return f"{color.name} at {point.x},{point.y}"

    def offset_between(self, start: Point, end: Point) -> Offset:
        """Returns the offset from ``start`` to ``end``."""
        return Offset(end.x - start.x, end.y - start.y)

    def shift(self, point: Point, offset: Offset) -> Point:
        """Returns ``point`` shifted by ``offset``."""
        return Point(point.x + offset.dx, point.y + offset.dy)
