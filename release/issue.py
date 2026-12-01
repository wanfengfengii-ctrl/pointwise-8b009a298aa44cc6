import sqlite3

from alignment.history import current_placement
from jobs.catalog import JobCatalog, transaction
from marks.register import MarkRegister
from pinning.ledger import PinLedger
from release.archive import IssuedProof, store_issued_proof
from release.readiness import ProofNotReady, reviewed_for_issue
from release.worksheet import build_worksheet


class IssueFailed(RuntimeError):
    pass


def issue(db: sqlite3.Connection, job_no: str) -> IssuedProof:
    try:
        with transaction(db):
            job = JobCatalog(db).require_job(job_no)
            ledger = PinLedger(db)
            order = ledger.find_order_by_job(job_no)
            receipt = None
            if order is not None:
                receipt = ledger.find_receipt_for_order(order.pin_id)
                if receipt is None:
                    raise ProofNotReady(f'同位单 #{order.pin_id} 待报实，报实后方可签样。')
            placement = current_placement(db, job_no)
            marks = reviewed_for_issue(MarkRegister(db).list_marks(job_no))
            worksheet = build_worksheet(placement, marks)
            issued = store_issued_proof(db, job_no, job.media, placement, worksheet,
                                        None if receipt is None else receipt.receipt_id)
    except sqlite3.Error as error:
        raise IssueFailed('样张未能签存，可以重试。') from error
    return issued
