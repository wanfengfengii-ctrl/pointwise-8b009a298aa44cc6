import re
import sqlite3
from dataclasses import dataclass

from jobs.calibration import CalibrationError, calibrate_media
from jobs.catalog import DuplicateJob, JobCatalog, SheetJob
from jobs.media import Point


class JobOpenError(ValueError):
    def __init__(self, message: str, *, conflict: bool = False):
        super().__init__(message)
        self.conflict = conflict


@dataclass(frozen=True)
class OpenedJob:
    job: SheetJob

    @property
    def href(self) -> str:
        return self.job.href


def open_job(db: sqlite3.Connection, job_no: str, paper: Point, film: Point, origin: Point) -> OpenedJob:
    if not isinstance(job_no, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}', job_no):
        raise JobOpenError('单号须以字母或数字开头，只能包含字母、数字、下划线或连字符，最多 64 字符。')
    try:
        job = SheetJob(job_no, calibrate_media(paper, film, origin))
        JobCatalog(db).insert_job(job)
    except CalibrationError as error:
        raise JobOpenError(str(error)) from error
    except DuplicateJob as error:
        raise JobOpenError(str(error), conflict=True) from error
    return OpenedJob(job)
