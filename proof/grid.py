from dataclasses import dataclass

from alignment.coordinates import GridTransform
from jobs.media import GridExtent, MediaPair, Point
from marks.projection import ProjectedMark


@dataclass(frozen=True)
class GridView:
    paper: GridExtent
    film_corners: tuple[Point, ...]
    visible_marks: tuple[ProjectedMark, ...]


def build_grid_view(media: MediaPair, transform: GridTransform,
                    marks: tuple[ProjectedMark, ...]) -> GridView:
    corners = tuple(transform.film_to_paper(point) for point in media.film.corner_points())
    visible = tuple(mark for mark in marks if media.paper.contains(mark.paper_point))
    return GridView(media.paper, corners, visible)


def _percent(numerator: int, denominator: int) -> str:
    return f'{100 * numerator / denominator:.10g}%'


def _center(coordinate: int, extent: int) -> str:
    return _percent(2 * coordinate + 1, 2 * extent)


def _film_layer(grid: GridView) -> str:
    paper = grid.paper
    film_left = min(x for x, _ in grid.film_corners)
    film_right = max(x for x, _ in grid.film_corners)
    film_bottom = min(y for _, y in grid.film_corners)
    film_top = max(y for _, y in grid.film_corners)
    left, right = max(0, film_left), min(paper.width - 1, film_right)
    bottom, top = max(0, film_bottom), min(paper.height - 1, film_top)
    if left > right or bottom > top:
        return ''
    fill = (f'left:{_percent(left, paper.width)};bottom:{_percent(bottom, paper.height)};'
            f'width:{_percent(right - left + 1, paper.width)};'
            f'height:{_percent(top - bottom + 1, paper.height)}')
    edges = [f'<span class="film-fill" style="{fill}"></span>']
    for y in sorted({film_bottom, film_top}):
        if bottom <= y <= top:
            style = (f'left:{_center(left, paper.width)};bottom:{_center(y, paper.height)};'
                     f'width:{_percent(right - left, paper.width)}')
            edges.append(f'<span class="film-edge horizontal" style="{style}"></span>')
    for x in sorted({film_left, film_right}):
        if left <= x <= right:
            style = (f'left:{_center(x, paper.width)};bottom:{_center(bottom, paper.height)};'
                     f'height:{_percent(top - bottom, paper.height)}')
            edges.append(f'<span class="film-edge vertical" style="{style}"></span>')
    return ''.join(edges)


def render_grid(grid: GridView) -> str:
    paper = grid.paper
    corners = ' '.join(f'{x},{y}' for x, y in grid.film_corners)
    pins = []
    for mark in grid.visible_marks:
        x, y = mark.paper_point
        style = f'left:{_center(x, paper.width)};bottom:{_center(y, paper.height)}'
        pins.append(f'<span class="pin {mark.medium.value}" data-drawn-mark="{mark.mark_id}" '
                    f'title="{mark.medium.label} #{mark.mark_id} ({x},{y})" style="{style}"></span>')
    cell = f'{_percent(1, paper.width)} {_percent(1, paper.height)}'
    return (f'<figure><div class="paper-grid" data-film-corners="{corners}" '
            f'aria-hidden="true" style="background-size:{cell}">'
            f'{_film_layer(grid)}{"".join(pins)}</div>'
            f'<figcaption>印纸 {paper.width} × {paper.height} 格，左下 (0,0)。'
            f'透明片角点（纸面格） {corners}。</figcaption></figure>')
