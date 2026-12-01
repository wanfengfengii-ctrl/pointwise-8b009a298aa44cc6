from dataclasses import dataclass
from enum import StrEnum

from alignment.coordinates import GridTransform
from jobs.media import MediaPair, Point


class PickPurpose(StrEnum):
    RETOUCH = 'film'
    REGISTER = 'paper'

    @property
    def label(self) -> str:
        return '透明片修版' if self is PickPurpose.RETOUCH else '印纸套准'


class AnchorMedium(StrEnum):
    FILM = 'film'
    PAPER = 'paper'

    @property
    def label(self) -> str:
        return '透明片' if self is AnchorMedium.FILM else '印纸'


class ReviewStatus(StrEnum):
    PENDING = 'pending'
    REVIEWED = 'reviewed'

    @property
    def label(self) -> str:
        return '已复核' if self is ReviewStatus.REVIEWED else '待复核'


@dataclass(frozen=True)
class AnchorPoint:
    medium: AnchorMedium
    point: Point


@dataclass(frozen=True)
class AnchorMark:
    mark_id: int
    job_no: str
    source_revision: int
    anchor: AnchorPoint
    status: ReviewStatus


class PointOutsideMedia(ValueError):
    pass


def anchor_from_pick(media: MediaPair, original: GridTransform, purpose: PickPurpose,
                     paper_point: Point) -> AnchorPoint:
    if not media.paper.contains(paper_point):
        raise PointOutsideMedia('取点超出印纸范围。')
    if purpose is PickPurpose.REGISTER:
        return AnchorPoint(AnchorMedium.PAPER, paper_point)
    if purpose is not PickPurpose.RETOUCH:
        raise ValueError('取点用途无效。')
    film_point = original.paper_to_film(paper_point)
    if not media.film.contains(film_point):
        raise PointOutsideMedia('取点超出原页的透明片范围。')
    return AnchorPoint(AnchorMedium.FILM, film_point)
