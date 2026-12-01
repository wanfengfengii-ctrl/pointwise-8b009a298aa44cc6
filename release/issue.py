import sqlite3

from alignment.history import current_placement
from jobs.catalog import JobCatalog, transaction
from marks.register import MarkRegister
from release.archive import IssuedProof, store_issued_proof
from release.readiness import reviewed_for_issue
from release.worksheet import build_worksheet


class IssueFailed(RuntimeError):
    pass


def issue(db: sqlite3.Connection, job_no: str) -> IssuedProof:
    try:
        with transaction(db):
            job = JobCatalog(db).require_job(job_no)
            placement = current_placement(db, job_no)
            marks = reviewed_for_issue(MarkRegister(db).list_marks(job_no))
            worksheet = build_worksheet(placement, marks)
            issued = store_issued_proof(db, job_no, job.media, placement, worksheet)
    except sqlite3.Error as error:
        raise IssueFailed('样张未能签存，可以重试。') from error
    return issued
