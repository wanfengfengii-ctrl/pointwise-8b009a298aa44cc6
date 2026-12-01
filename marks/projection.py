from collections.abc import Iterable
from dataclasses import dataclass

from alignment.coordinates import GridTransform
from jobs.media import Point
from marks.anchors import AnchorMark, AnchorMedium, ReviewStatus


@dataclass(frozen=True)
class ProjectedMark:
    mark_id: int
    medium: AnchorMedium
    paper_point: Point
    status: ReviewStatus


def project_mark(mark: AnchorMark, transform: GridTransform) -> ProjectedMark:
    medium = mark.anchor.medium
    point = mark.anchor.point
    if medium is AnchorMedium.FILM:
        point = transform.film_to_paper(point)
    return ProjectedMark(mark.mark_id, medium, point, mark.status)


def project_marks(marks: Iterable[AnchorMark], transform: GridTransform) -> tuple[ProjectedMark, ...]:
    return tuple(project_mark(mark, transform) for mark in marks)
