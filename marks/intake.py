import sqlite3
from dataclasses import dataclass

from alignment.history import UnknownPlacement, current_placement, placement_at
from jobs.catalog import JobCatalog
from jobs.media import Point
from marks.anchors import AnchorMark, PickPurpose, PointOutsideMedia, anchor_from_pick
from marks.projection import ProjectedMark, project_mark
from marks.register import MarkRegister


class PickRejected(ValueError):
    pass


@dataclass(frozen=True)
class PickReceipt:
    mark: AnchorMark
    projected: ProjectedMark


def pick(db: sqlite3.Connection, job_no: str, source_revision: int, purpose: PickPurpose,
         paper_point: Point) -> PickReceipt:
    job = JobCatalog(db).require_job(job_no)
    try:
        intent = PickPurpose(purpose)
    except ValueError as error:
        raise PickRejected('取点用途无效。') from error
    try:
        original = placement_at(db, job_no, source_revision)
        anchor = anchor_from_pick(job.media, original.transform, intent, paper_point)
    except (UnknownPlacement, PointOutsideMedia) as error:
        raise PickRejected(str(error)) from error
    current = current_placement(db, job_no)
    mark = MarkRegister(db).add_mark(job_no, original.revision, anchor)
    return PickReceipt(mark, project_mark(mark, current.transform))
