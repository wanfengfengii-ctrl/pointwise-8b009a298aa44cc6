import sqlite3
from dataclasses import dataclass

from alignment.placement import Move


@dataclass(frozen=True)
class PlacementEvent:
    event_id: int
    job_no: str
    move: Move | None
    target: int | None


def _event(row: sqlite3.Row) -> PlacementEvent:
    move = None
    if row['kind'] != 'undo':
        move = Move(row['kind'], int(row['dx']), int(row['dy']))
    return PlacementEvent(row['event_id'], row['job_no'], move, row['target'])


class PlacementLedger:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def initialize(self) -> None:
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS placement_events (
                event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_no TEXT NOT NULL REFERENCES sheet_jobs(job_no),
                kind TEXT NOT NULL CHECK (kind IN ('cw', 'ccw', 'shift', 'undo')),
                dx TEXT NOT NULL, dy TEXT NOT NULL,
                target INTEGER REFERENCES placement_events(event_id),
                CHECK ((kind = 'undo') = (target IS NOT NULL))
            );
            CREATE INDEX IF NOT EXISTS placement_by_job ON placement_events(job_no, event_id);
        ''')

    def append_move(self, job_no: str, move: Move) -> int:
        cursor = self.db.execute('''
            INSERT INTO placement_events (job_no, kind, dx, dy) VALUES (?, ?, ?, ?)
        ''', (job_no, move.kind, str(move.dx), str(move.dy)))
        return cursor.lastrowid

    def append_undo(self, job_no: str, action_id: int) -> int:
        cursor = self.db.execute('''
            INSERT INTO placement_events (job_no, kind, dx, dy, target) VALUES (?, 'undo', '0', '0', ?)
        ''', (job_no, action_id))
        return cursor.lastrowid

    def find_action(self, action_id: int) -> PlacementEvent | None:
        row = self.db.execute('''
            SELECT * FROM placement_events WHERE event_id = ? AND kind <> 'undo'
        ''', (str(action_id),)).fetchone()
        return _event(row) if row is not None else None

    def read_events(self, job_no: str, through: int | None = None) -> tuple[PlacementEvent, ...]:
        query = 'SELECT * FROM placement_events WHERE job_no = ?'
        parameters = (job_no,)
        if through is not None:
            query += ' AND event_id <= ?'
            parameters += (str(through),)
        return tuple(_event(row) for row in self.db.execute(query + ' ORDER BY event_id', parameters))
