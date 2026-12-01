import sqlite3
from dataclasses import dataclass

from alignment.history import current_placement
from alignment.ledger import PlacementLedger
from alignment.placement import Move, Placement
from jobs.catalog import JobCatalog
from pinning.orders import require_pin_kept


class InvalidMove(ValueError):
    pass


@dataclass(frozen=True)
class PlacementReceipt:
    action_id: int
    placement: Placement


def place(db: sqlite3.Connection, job_no: str, kind: str,
          dx: int | None = None, dy: int | None = None) -> PlacementReceipt:
    job = JobCatalog(db).require_job(job_no)
    if kind == 'shift':
        if type(dx) is not int or type(dy) is not int:
            raise InvalidMove('平移须提供两个纸面整数位移。')
        move = Move(kind, dx, dy)
    elif kind in ('ccw', 'cw') and dx is None and dy is None:
        move = Move(kind)
    else:
        raise InvalidMove('动作须为顺时针四分之一转、逆时针四分之一转或整数平移。')
    current = current_placement(db, job_no)
    transform = move.as_transform(job.calibration.origin).compose(current.transform)
    require_pin_kept(db, job_no, transform)
    action_id = PlacementLedger(db).append_move(job_no, move)
    return PlacementReceipt(action_id, Placement(action_id, transform))
