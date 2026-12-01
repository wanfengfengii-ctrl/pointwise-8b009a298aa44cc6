from dataclasses import dataclass

from jobs.media import Point


def _rotate(point: Point, turns: int) -> Point:
    x, y = point
    match turns % 4:
        case 0:
            return x, y
        case 1:
            return -y, x
        case 2:
            return -x, -y
        case _:
            return y, -x


@dataclass(frozen=True)
class GridTransform:
    turns: int = 0
    offset: Point = (0, 0)

    def compose(self, earlier: 'GridTransform') -> 'GridTransform':
        """Apply earlier first, then apply this transform in paper coordinates."""
        return GridTransform((earlier.turns + self.turns) % 4, self.film_to_paper(earlier.offset))

    def film_to_paper(self, point: Point) -> Point:
        x, y = _rotate(point, self.turns)
        dx, dy = self.offset
        return x + dx, y + dy

    def paper_to_film(self, point: Point) -> Point:
        x, y = point
        dx, dy = self.offset
        return _rotate((x - dx, y - dy), -self.turns)


def rotate_about(origin: Point, turns: int) -> GridTransform:
    x, y = _rotate(origin, turns)
    return GridTransform(turns % 4, (origin[0] - x, origin[1] - y))


def translate_in_paper(dx: int, dy: int) -> GridTransform:
    return GridTransform(offset=(dx, dy))
