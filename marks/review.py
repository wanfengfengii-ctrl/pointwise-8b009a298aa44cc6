import sqlite3

from jobs.catalog import JobCatalog
from marks.anchors import AnchorMark
from marks.register import MarkRegister


class ReviewRejected(ValueError):
    pass


def review(db: sqlite3.Connection, job_no: str, mark_id: int) -> AnchorMark:
    JobCatalog(db).require_job(job_no)
    if type(mark_id) is not int or mark_id <= 0:
        raise ReviewRejected('需要有效的标记编号。')
    mark = MarkRegister(db).set_reviewed(job_no, mark_id)
    if mark is None:
        raise ReviewRejected('本单没有该标记。')
    return mark
