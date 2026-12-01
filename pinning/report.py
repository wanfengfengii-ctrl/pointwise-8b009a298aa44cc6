import sqlite3

from alignment.history import UnknownPlacement, current_placement, placement_at
from alignment.placement import Placement
from jobs.catalog import JobCatalog
from jobs.media import Point
from marks.register import MarkRegister
from pinning.ledger import PinLedger, PinOrder, PinReceipt, UnknownPinOrder
from pinning.orders import PinConflict


def _basis_placement(db: sqlite3.Connection, job_no: str, order: PinOrder,
                     basis_revision: int) -> Placement:
    if type(basis_revision) is not int or basis_revision < 0:
        raise PinConflict('下针排版版号无效。')
    if order.clamp_revision is not None:
        if basis_revision != order.clamp_revision:
            raise PinConflict('已确认独立夹存，须按夹存排版版号报实。')
    else:
        current = current_placement(db, job_no)
        if not order.created_revision <= basis_revision <= current.revision:
            raise PinConflict('下针排版须为领单起至报实前正式在用的排版。')
    try:
        basis = placement_at(db, job_no, basis_revision)
    except UnknownPlacement as error:
        raise PinConflict('本单没有该下针排版版号。') from error
    film_mark = MarkRegister(db).get_mark(job_no, order.film_mark_id)
    if (film_mark is None
            or basis.transform.film_to_paper(film_mark.anchor.point) != order.pin_point):
        raise PinConflict('该排版不保留原两点针位，不能作为下针依据。')
    return basis


def report_pin(db: sqlite3.Connection, job_no: str, pin_id: int, point: Point,
               basis_revision: int) -> PinReceipt:
    JobCatalog(db).require_job(job_no)
    ledger = PinLedger(db)
    order = ledger.get_order(pin_id)
    if order is None:
        raise UnknownPinOrder('没有该同位单。')
    if order.job_no != job_no:
        raise PinConflict('同位单属于另一工作单。')
    existing = ledger.find_receipt_for_order(order.pin_id)
    if existing is not None:
        if existing.pin_point == point and existing.basis_revision == basis_revision:
            return existing
        raise PinConflict('该同位单已报实，实针格或下针排版与实记不符。')
    if point != order.pin_point:
        raise PinConflict('实针格与同位单针格不符。')
    basis = _basis_placement(db, job_no, order, basis_revision)
    return ledger.add_receipt(order, basis.revision, basis.transform)
