import sqlite3

from alignment.ledger import PlacementEvent, PlacementLedger
from alignment.placement import Placement, initial_placement, replay_placement
from jobs.catalog import JobCatalog, SheetJob


class UnknownPlacement(LookupError):
    pass


def active_moves(events: tuple[PlacementEvent, ...]) -> tuple[PlacementEvent, ...]:
    removed = {event.target for event in events if event.target is not None}
    return tuple(event for event in events if event.move is not None and event.event_id not in removed)


def _replay(job: SheetJob, events: tuple[PlacementEvent, ...]) -> Placement:
    if not events:
        return initial_placement()
    return replay_placement(job.calibration.origin, (event.move for event in active_moves(events)),
                            events[-1].event_id)


def current_placement(db: sqlite3.Connection, job_no: str) -> Placement:
    job = JobCatalog(db).require_job(job_no)
    return _replay(job, PlacementLedger(db).read_events(job_no))


def placement_at(db: sqlite3.Connection, job_no: str, revision: int) -> Placement:
    job = JobCatalog(db).require_job(job_no)
    if type(revision) is not int or revision < 0:
        raise UnknownPlacement('原页排版版本无效。')
    if revision == 0:
        return initial_placement()
    events = PlacementLedger(db).read_events(job_no, through=revision)
    if not events or events[-1].event_id != revision:
        raise UnknownPlacement('本单没有该原页排版版本。')
    return _replay(job, events)
