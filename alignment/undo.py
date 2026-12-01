import sqlite3

from alignment.history import active_moves, current_placement
from alignment.ledger import PlacementLedger
from alignment.placement import Placement, replay_placement
from jobs.catalog import JobCatalog
from pinning.orders import require_pin_kept


class UndoRejected(ValueError):
    pass


def undo(db: sqlite3.Connection, job_no: str, action_id: int) -> Placement:
    job = JobCatalog(db).require_job(job_no)
    if type(action_id) is not int or action_id <= 0:
        raise UndoRejected('需要有效的对位动作号。')
    ledger = PlacementLedger(db)
    action = ledger.find_action(action_id)
    if action is None:
        raise UndoRejected('对位动作不存在。')
    if action.job_no != job_no:
        raise UndoRejected('对位动作属于另一工作单。')
    events = ledger.read_events(job_no)
    if any(event.target == action_id for event in events):
        raise UndoRejected('该对位动作已经撤销。')
    remaining = (event.move for event in active_moves(events) if event.event_id != action_id)
    transform = replay_placement(job.calibration.origin, remaining, 0).transform
    require_pin_kept(db, job_no, transform)
    ledger.append_undo(job_no, action_id)
    return current_placement(db, job_no)
