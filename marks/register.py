import sqlite3

from marks.anchors import AnchorMark, AnchorMedium, AnchorPoint, ReviewStatus


def _mark(row: sqlite3.Row) -> AnchorMark:
    anchor = AnchorPoint(AnchorMedium(row['medium']), (int(row['x']), int(row['y'])))
    return AnchorMark(row['mark_id'], row['job_no'], row['source_revision'], anchor,
                      ReviewStatus(row['status']))


class MarkRegister:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS anchor_marks (
                mark_id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_no TEXT NOT NULL REFERENCES sheet_jobs(job_no),
                source_revision INTEGER NOT NULL CHECK (source_revision >= 0),
                medium TEXT NOT NULL CHECK (medium IN ('film', 'paper')),
                x TEXT NOT NULL, y TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('pending', 'reviewed'))
            );
            CREATE INDEX IF NOT EXISTS marks_by_job ON anchor_marks(job_no, mark_id);
        ''')

    def add_mark(self, job_no: str, source_revision: int, anchor: AnchorPoint) -> AnchorMark:
        x, y = anchor.point
        cursor = self.db.execute('''
            INSERT INTO anchor_marks (job_no, source_revision, medium, x, y, status)
            VALUES (?, ?, ?, ?, ?, 'pending')
        ''', (job_no, source_revision, anchor.medium.value, str(x), str(y)))
        return AnchorMark(cursor.lastrowid, job_no, source_revision, anchor, ReviewStatus.PENDING)

    def get_mark(self, job_no: str, mark_id: int) -> AnchorMark | None:
        row = self.db.execute('''
            SELECT * FROM anchor_marks WHERE job_no = ? AND mark_id = ?
        ''', (job_no, str(mark_id))).fetchone()
        return _mark(row) if row is not None else None

    def list_marks(self, job_no: str) -> tuple[AnchorMark, ...]:
        rows = self.db.execute('SELECT * FROM anchor_marks WHERE job_no = ? ORDER BY mark_id', (job_no,))
        return tuple(_mark(row) for row in rows)

    def set_reviewed(self, job_no: str, mark_id: int) -> AnchorMark | None:
        self.db.execute('''
            UPDATE anchor_marks SET status = 'reviewed'
            WHERE job_no = ? AND mark_id = ? AND status = 'pending'
        ''', (job_no, str(mark_id)))
        return self.get_mark(job_no, mark_id)
