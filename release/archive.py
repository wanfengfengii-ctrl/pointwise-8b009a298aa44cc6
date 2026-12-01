import sqlite3
from dataclasses import dataclass

from alignment.coordinates import GridTransform
from alignment.placement import Placement
from jobs.media import GridExtent, MediaPair
from marks.anchors import AnchorMedium
from pinning.ledger import PinLedger, PinReceipt
from release.worksheet import Worksheet, WorksheetLine


class ProofLookupRejected(LookupError):
    pass


@dataclass(frozen=True)
class IssuedProof:
    proof_id: int
    job_no: str
    media: MediaPair
    placement: Placement
    worksheet: Worksheet
    pin: PinReceipt | None = None

    @property
    def href(self) -> str:
        return f'/jobs/{self.job_no}/proofs/{self.proof_id}'


def initialize_archive(db: sqlite3.Connection) -> None:
    db.executescript('''
        CREATE TABLE IF NOT EXISTS issued_proofs (
            proof_id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_no TEXT NOT NULL REFERENCES sheet_jobs(job_no),
            paper_width TEXT NOT NULL, paper_height TEXT NOT NULL,
            film_width TEXT NOT NULL, film_height TEXT NOT NULL,
            origin_x TEXT NOT NULL, origin_y TEXT NOT NULL,
            revision INTEGER NOT NULL,
            turns INTEGER NOT NULL CHECK (turns BETWEEN 0 AND 3),
            offset_x TEXT NOT NULL, offset_y TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS issued_lines (
            proof_id INTEGER NOT NULL REFERENCES issued_proofs(proof_id),
            mark_id INTEGER NOT NULL,
            medium TEXT NOT NULL CHECK (medium IN ('film', 'paper')),
            paper_x TEXT NOT NULL, paper_y TEXT NOT NULL,
            PRIMARY KEY (proof_id, mark_id)
        );
    ''')
    columns = {row['name'] for row in db.execute('PRAGMA table_info(issued_proofs)')}
    if 'pin_receipt_id' not in columns:
        db.execute('''
            ALTER TABLE issued_proofs
            ADD COLUMN pin_receipt_id INTEGER REFERENCES pin_receipts(receipt_id)
        ''')


def store_issued_proof(db: sqlite3.Connection, job_no: str, media: MediaPair,
                       placement: Placement, worksheet: Worksheet,
                       pin_receipt_id: int | None = None) -> IssuedProof:
    if not db.in_transaction:
        raise RuntimeError('写入样张须在签样事务内执行。')
    dimensions = (media.paper.width, media.paper.height, media.film.width, media.film.height, *media.origin)
    transform = placement.transform
    cursor = db.execute('''
        INSERT INTO issued_proofs (job_no, paper_width, paper_height, film_width, film_height,
                                   origin_x, origin_y, revision, turns, offset_x, offset_y, pin_receipt_id)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ''', (job_no, *(str(value) for value in dimensions), placement.revision,
          transform.turns, *(str(value) for value in transform.offset), pin_receipt_id))
    proof_id = cursor.lastrowid
    db.executemany('''
        INSERT INTO issued_lines (proof_id, mark_id, medium, paper_x, paper_y) VALUES (?, ?, ?, ?, ?)
    ''', ((proof_id, line.mark_id, line.medium.value, str(line.paper_point[0]), str(line.paper_point[1]))
          for line in worksheet.lines))
    pin = PinLedger(db).get_receipt(pin_receipt_id) if pin_receipt_id is not None else None
    return IssuedProof(proof_id, job_no, media, placement, worksheet, pin)


def lookup(db: sqlite3.Connection, job_no: str, proof_id: int) -> IssuedProof:
    if type(proof_id) is not int or proof_id <= 0:
        raise ProofLookupRejected('本单没有该样张。')
    head = db.execute('''
        SELECT * FROM issued_proofs WHERE job_no = ? AND proof_id = ?
    ''', (job_no, str(proof_id))).fetchone()
    if head is None:
        raise ProofLookupRejected('本单没有该样张。')
    media = MediaPair(GridExtent(int(head['paper_width']), int(head['paper_height'])),
                      GridExtent(int(head['film_width']), int(head['film_height'])),
                      (int(head['origin_x']), int(head['origin_y'])))
    transform = GridTransform(head['turns'], (int(head['offset_x']), int(head['offset_y'])))
    placement = Placement(head['revision'], transform)
    rows = db.execute('SELECT * FROM issued_lines WHERE proof_id = ? ORDER BY mark_id', (head['proof_id'],))
    lines = tuple(WorksheetLine(row['mark_id'], AnchorMedium(row['medium']),
                                (int(row['paper_x']), int(row['paper_y']))) for row in rows)
    receipt_id = head['pin_receipt_id']
    pin = PinLedger(db).get_receipt(receipt_id) if receipt_id is not None else None
    return IssuedProof(head['proof_id'], job_no, media, placement, Worksheet(lines), pin)
