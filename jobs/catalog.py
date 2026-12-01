import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from jobs.calibration import Calibration
from jobs.media import GridExtent, MediaPair


class UnknownJob(LookupError):
    pass


class DuplicateJob(ValueError):
    pass


@dataclass(frozen=True)
class SheetJob:
    job_no: str
    calibration: Calibration

    @property
    def media(self) -> MediaPair:
        return self.calibration.media

    @property
    def href(self) -> str:
        return f'/jobs/{self.job_no}'


def open_database(path: str | Path) -> sqlite3.Connection:
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


@contextmanager
def transaction(db: sqlite3.Connection, *, write: bool = True):
    db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _sheet_job(row: sqlite3.Row) -> SheetJob:
    media = MediaPair(
        GridExtent(int(row['paper_width']), int(row['paper_height'])),
        GridExtent(int(row['film_width']), int(row['film_height'])),
        (int(row['origin_x']), int(row['origin_y'])),
    )
    return SheetJob(row['job_no'], Calibration(media))


class JobCatalog:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS sheet_jobs (
                job_no TEXT PRIMARY KEY NOT NULL,
                paper_width TEXT NOT NULL, paper_height TEXT NOT NULL,
                film_width TEXT NOT NULL, film_height TEXT NOT NULL,
                origin_x TEXT NOT NULL, origin_y TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sample_jobs (
                sample_id TEXT PRIMARY KEY NOT NULL,
                job_no TEXT NOT NULL REFERENCES sheet_jobs(job_no)
            );
        ''')

    def insert_job(self, job: SheetJob) -> None:
        media = job.media
        geometry = (media.paper.width, media.paper.height, media.film.width,
                    media.film.height, *media.origin)
        cursor = self.db.execute('''
            INSERT INTO sheet_jobs VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(job_no) DO NOTHING
        ''', (job.job_no, *(str(value) for value in geometry)))
        if cursor.rowcount == 0:
            raise DuplicateJob('工作单号已登记。')

    def get_job(self, job_no: str) -> SheetJob | None:
        row = self.db.execute('SELECT * FROM sheet_jobs WHERE job_no = ?', (job_no,)).fetchone()
        return _sheet_job(row) if row is not None else None

    def require_job(self, job_no: str) -> SheetJob:
        job = self.get_job(job_no)
        if job is None:
            raise UnknownJob('无此工作单。')
        return job

    def list_jobs(self) -> tuple[SheetJob, ...]:
        return tuple(_sheet_job(row) for row in self.db.execute('SELECT * FROM sheet_jobs ORDER BY job_no'))

    def find_sample_job(self, sample_id: str) -> SheetJob | None:
        row = self.db.execute('''
            SELECT j.* FROM sample_jobs AS s
            JOIN sheet_jobs AS j ON j.job_no = s.job_no
            WHERE s.sample_id = ?
        ''', (sample_id,)).fetchone()
        return _sheet_job(row) if row is not None else None

    def bind_sample(self, sample_id: str, job_no: str) -> None:
        self.db.execute('INSERT INTO sample_jobs (sample_id, job_no) VALUES (?, ?)', (sample_id, job_no))
