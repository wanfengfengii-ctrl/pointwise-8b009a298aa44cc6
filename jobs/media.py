from dataclasses import dataclass

Point = tuple[int, int]


@dataclass(frozen=True)
class GridExtent:
    width: int
    height: int

    def contains(self, point: Point) -> bool:
        x, y = point
        return (
            type(x) is int and type(y) is int
            and 0 <= x < self.width and 0 <= y < self.height
        )

    def corner_points(self) -> tuple[Point, Point, Point, Point]:
        right = self.width - 1
        top = self.height - 1
        return (0, 0), (right, 0), (right, top), (0, top)


@dataclass(frozen=True)
class MediaPair:
    paper: GridExtent
    film: GridExtent
    origin: Point
