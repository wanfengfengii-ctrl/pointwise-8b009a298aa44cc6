import sqlite3
from dataclasses import dataclass

from alignment.coordinates import GridTransform
from jobs.media import Point


class UnknownPinOrder(LookupError):
    pass


class UnknownPinReceipt(LookupError):
    pass


@dataclass(frozen=True)
class PinOrder:
    pin_id: int
    job_no: str
    paper_mark_id: int
    film_mark_id: int
    pin_point: Point
    created_revision: int
    clamp_revision: int | None

    @property
    def href(self) -> str:
        return f'/jobs/{self.job_no}/pin-orders/{self.pin_id}'


@dataclass(frozen=True)
class PinReceipt:
    receipt_id: int
    pin_id: int
    job_no: str
    paper_mark_id: int
    film_mark_id: int
    pin_point: Point
    basis_revision: int
    basis_transform: GridTransform

    @property
    def href(self) -> str:
        return f'/jobs/{self.job_no}/pin-receipts/{self.receipt_id}'


def _order(row: sqlite3.Row) -> PinOrder:
    clamp = row['clamp_revision']
    return PinOrder(row['pin_id'], row['job_no'], row['paper_mark_id'], row['film_mark_id'],
                    (int(row['pin_x']), int(row['pin_y'])), row['created_revision'],
                    None if clamp is None else int(clamp))


def _receipt(row: sqlite3.Row) -> PinReceipt:
    transform = GridTransform(row['turns'], (int(row['offset_x']), int(row['offset_y'])))
    return PinReceipt(row['receipt_id'], row['pin_id'], row['job_no'],
                      row['paper_mark_id'], row['film_mark_id'],
                      (int(row['pin_x']), int(row['pin_y'])), row['basis_revision'], transform)


class PinLedger:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS pin_orders (
                pin_id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_no TEXT NOT NULL REFERENCES sheet_jobs(job_no),
                paper_mark_id INTEGER NOT NULL,
                film_mark_id INTEGER NOT NULL,
                pin_x TEXT NOT NULL, pin_y TEXT NOT NULL,
                created_revision INTEGER NOT NULL CHECK (created_revision >= 0),
                clamp_revision INTEGER
            );
            CREATE UNIQUE INDEX IF NOT EXISTS pin_order_by_job ON pin_orders(job_no);
            CREATE TABLE IF NOT EXISTS pin_receipts (
                receipt_id INTEGER PRIMARY KEY AUTOINCREMENT,
                pin_id INTEGER NOT NULL REFERENCES pin_orders(pin_id),
                job_no TEXT NOT NULL REFERENCES sheet_jobs(job_no),
                paper_mark_id INTEGER NOT NULL,
                film_mark_id INTEGER NOT NULL,
                pin_x TEXT NOT NULL, pin_y TEXT NOT NULL,
                basis_revision INTEGER NOT NULL CHECK (basis_revision >= 0),
                turns INTEGER NOT NULL CHECK (turns BETWEEN 0 AND 3),
                offset_x TEXT NOT NULL, offset_y TEXT NOT NULL
            );
            CREATE UNIQUE INDEX IF NOT EXISTS pin_receipt_by_order ON pin_receipts(pin_id);
        ''')

    def add_order(self, job_no: str, paper_mark_id: int, film_mark_id: int,
                  pin_point: Point, created_revision: int) -> PinOrder:
        cursor = self.db.execute('''
            INSERT INTO pin_orders (job_no, paper_mark_id, film_mark_id, pin_x, pin_y, created_revision)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (job_no, paper_mark_id, film_mark_id, str(pin_point[0]), str(pin_point[1]),
              created_revision))
        return PinOrder(cursor.lastrowid, job_no, paper_mark_id, film_mark_id,
                        pin_point, created_revision, None)

    def get_order(self, pin_id: int) -> PinOrder | None:
        row = self.db.execute('SELECT * FROM pin_orders WHERE pin_id = ?', (str(pin_id),)).fetchone()
        return _order(row) if row is not None else None

    def find_order(self, job_no: str, pin_id: int) -> PinOrder | None:
        row = self.db.execute('''
            SELECT * FROM pin_orders WHERE job_no = ? AND pin_id = ?
        ''', (job_no, str(pin_id))).fetchone()
        return _order(row) if row is not None else None

    def find_order_by_job(self, job_no: str) -> PinOrder | None:
        row = self.db.execute('SELECT * FROM pin_orders WHERE job_no = ?', (job_no,)).fetchone()
        return _order(row) if row is not None else None

    def set_clamp(self, pin_id: int, clamp_revision: int) -> None:
        self.db.execute('''
            UPDATE pin_orders SET clamp_revision = ? WHERE pin_id = ? AND clamp_revision IS NULL
        ''', (clamp_revision, str(pin_id)))

    def add_receipt(self, order: PinOrder, basis_revision: int,
                    basis_transform: GridTransform) -> PinReceipt:
        cursor = self.db.execute('''
            INSERT INTO pin_receipts (pin_id, job_no, paper_mark_id, film_mark_id, pin_x, pin_y,
                                      basis_revision, turns, offset_x, offset_y)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''', (order.pin_id, order.job_no, order.paper_mark_id, order.film_mark_id,
              str(order.pin_point[0]), str(order.pin_point[1]), basis_revision,
              basis_transform.turns, *(str(value) for value in basis_transform.offset)))
        return PinReceipt(cursor.lastrowid, order.pin_id, order.job_no, order.paper_mark_id,
                          order.film_mark_id, order.pin_point, basis_revision, basis_transform)

    def get_receipt(self, receipt_id: int) -> PinReceipt | None:
        row = self.db.execute('''
            SELECT * FROM pin_receipts WHERE receipt_id = ?
        ''', (str(receipt_id),)).fetchone()
        return _receipt(row) if row is not None else None

    def find_receipt(self, job_no: str, receipt_id: int) -> PinReceipt | None:
        row = self.db.execute('''
            SELECT * FROM pin_receipts WHERE job_no = ? AND receipt_id = ?
        ''', (job_no, str(receipt_id))).fetchone()
        return _receipt(row) if row is not None else None

    def find_receipt_for_order(self, pin_id: int) -> PinReceipt | None:
        row = self.db.execute('''
            SELECT * FROM pin_receipts WHERE pin_id = ?
        ''', (str(pin_id),)).fetchone()
        return _receipt(row) if row is not None else None
