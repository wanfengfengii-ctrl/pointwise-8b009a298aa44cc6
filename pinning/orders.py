import sqlite3

from alignment.coordinates import GridTransform
from alignment.history import current_placement
from jobs.catalog import JobCatalog
from marks.anchors import AnchorMedium, ReviewStatus
from marks.register import MarkRegister
from pinning.ledger import PinLedger, PinOrder, UnknownPinOrder


class PinConflict(ValueError):
    pass


def _keeps_pin(db: sqlite3.Connection, order: PinOrder, transform: GridTransform) -> bool:
    register = MarkRegister(db)
    paper_mark = register.get_mark(order.job_no, order.paper_mark_id)
    film_mark = register.get_mark(order.job_no, order.film_mark_id)
    if paper_mark is None or film_mark is None:
        return True
    return (paper_mark.anchor.point == order.pin_point
            and transform.film_to_paper(film_mark.anchor.point) == order.pin_point)


def require_pin_kept(db: sqlite3.Connection, job_no: str, transform: GridTransform) -> None:
    """待报实且未确认夹存的同位单受工作台保护，新排版须保留原两点针位。"""
    ledger = PinLedger(db)
    order = ledger.find_order_by_job(job_no)
    if order is None or order.clamp_revision is not None:
        return
    if ledger.find_receipt_for_order(order.pin_id) is not None:
        return
    if not _keeps_pin(db, order, transform):
        raise PinConflict(f'同位单 #{order.pin_id} 待报实，该操作破坏原两点同位，'
                          '已被工作台保护拒绝；可先确认独立夹存再另改校样。')


def claim_order(db: sqlite3.Connection, job_no: str, revision: int,
                paper_mark_id: int, film_mark_id: int) -> PinOrder:
    job = JobCatalog(db).require_job(job_no)
    ledger = PinLedger(db)
    if ledger.find_order_by_job(job_no) is not None:
        raise PinConflict('本工作单已领同位单，每张工作单只领一次。')
    current = current_placement(db, job_no)
    if type(revision) is not int or revision != current.revision:
        raise PinConflict('校样页所见版已过期，请回到当前校样重新领单。')
    register = MarkRegister(db)
    paper_mark = register.get_mark(job_no, paper_mark_id) if type(paper_mark_id) is int else None
    film_mark = register.get_mark(job_no, film_mark_id) if type(film_mark_id) is int else None
    if paper_mark is None or film_mark is None or paper_mark_id == film_mark_id:
        raise PinConflict('须选择本单已登记的一个纸点和一个片点。')
    if (paper_mark.anchor.medium is not AnchorMedium.PAPER
            or film_mark.anchor.medium is not AnchorMedium.FILM):
        raise PinConflict('须按介质选择一个印纸点和一个透明片点。')
    if (paper_mark.status is not ReviewStatus.REVIEWED
            or film_mark.status is not ReviewStatus.REVIEWED):
        raise PinConflict('领单两点均须已复核。')
    pin_point = paper_mark.anchor.point
    if (current.transform.film_to_paper(film_mark.anchor.point) != pin_point
            or not job.media.paper.contains(pin_point)):
        raise PinConflict('所选两点须在纸内同格。')
    return ledger.add_order(job_no, paper_mark_id, film_mark_id, pin_point, current.revision)


def clamp_order(db: sqlite3.Connection, job_no: str, pin_id: int, basis_revision: int) -> PinOrder:
    JobCatalog(db).require_job(job_no)
    ledger = PinLedger(db)
    order = ledger.find_order(job_no, pin_id)
    if order is None:
        raise UnknownPinOrder('本单没有该同位单。')
    if ledger.find_receipt_for_order(order.pin_id) is not None:
        raise PinConflict('同位单已报实，无需再确认夹存。')
    if order.clamp_revision is not None:
        if basis_revision == order.clamp_revision:
            return order
        raise PinConflict('已确认夹存排版，不能改夹其他版。')
    current = current_placement(db, job_no)
    if type(basis_revision) is not int or basis_revision != current.revision:
        raise PinConflict('所见叠放已变，请按当前校样重新确认夹存。')
    if not _keeps_pin(db, order, current.transform):
        raise PinConflict('当前叠放不保留原两点针位，不能确认夹存。')
    ledger.set_clamp(order.pin_id, basis_revision)
    return ledger.find_order(job_no, pin_id)
