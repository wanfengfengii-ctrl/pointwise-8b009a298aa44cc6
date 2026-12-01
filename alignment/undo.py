import sqlite3

from alignment.history import current_placement
from alignment.ledger import PlacementLedger
from alignment.placement import Placement
from jobs.catalog import JobCatalog


class UndoRejected(ValueError):
    pass


def undo(db: sqlite3.Connection, job_no: str, action_id: int) -> Placement:
    JobCatalog(db).require_job(job_no)
    if type(action_id) is not int or action_id <= 0:
        raise UndoRejected('需要有效的对位动作号。')
    ledger = PlacementLedger(db)
    action = ledger.find_action(action_id)
    if action is None:
        raise UndoRejected('对位动作不存在。')
    if action.job_no != job_no:
        raise UndoRejected('对位动作属于另一工作单。')
    if any(event.target == action_id for event in ledger.read_events(job_no)):
        raise UndoRejected('该对位动作已经撤销。')
    ledger.append_undo(job_no, action_id)
    return current_placement(db, job_no)
