from collections.abc import Iterable
from dataclasses import dataclass

from alignment.coordinates import GridTransform, rotate_about, translate_in_paper
from jobs.media import Point


@dataclass(frozen=True)
class Move:
    kind: str
    dx: int = 0
    dy: int = 0

    def as_transform(self, origin: Point) -> GridTransform:
        if self.kind == 'shift':
            return translate_in_paper(self.dx, self.dy)
        if self.kind == 'cw':
            return rotate_about(origin, -1)
        if self.kind == 'ccw':
            return rotate_about(origin, 1)
        raise ValueError(f'未知对位动作 {self.kind}')

    def description(self) -> str:
        if self.kind == 'shift':
            return f'纸面平移 ({self.dx},{self.dy})'
        return '顺时针转 90°' if self.kind == 'cw' else '逆时针转 90°'


@dataclass(frozen=True)
class Placement:
    revision: int
    transform: GridTransform


def initial_placement() -> Placement:
    return Placement(0, GridTransform())


def replay_placement(origin: Point, moves: Iterable[Move], revision: int) -> Placement:
    transform = initial_placement().transform
    for move in moves:
        transform = move.as_transform(origin).compose(transform)
    return Placement(revision, transform)
