import re
import secrets
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from html import escape

from jobs.media import Point
from marks.anchors import PickPurpose


class InvalidPickForm(ValueError):
    pass


@dataclass(frozen=True)
class PickFormContext:
    token: str
    job_no: str
    revision: int
    purpose: PickPurpose


@dataclass(frozen=True)
class PickSubmission:
    context: PickFormContext
    paper_point: Point


def read_integer(value: str) -> int:
    if not isinstance(value, str) or not re.fullmatch(r'[+-]?[0-9]+', value):
        raise ValueError('请输入整数格或有效编号。')
    try:
        return int(value)
    except ValueError as error:
        raise ValueError('输入的整数过长。') from error


def initialize_form_contexts(db: sqlite3.Connection) -> None:
    db.execute('''
        CREATE TABLE IF NOT EXISTS pick_contexts (
            token TEXT PRIMARY KEY NOT NULL,
            job_no TEXT NOT NULL REFERENCES sheet_jobs(job_no),
            revision INTEGER NOT NULL CHECK (revision >= 0),
            purpose TEXT NOT NULL CHECK (purpose IN ('film', 'paper'))
        )
    ''')


def create_pick_forms(db: sqlite3.Connection, job_no: str, revision: int) -> tuple[PickFormContext, ...]:
    contexts = tuple(PickFormContext(secrets.token_urlsafe(24), job_no, revision, purpose)
                     for purpose in PickPurpose)
    db.executemany('''
        INSERT INTO pick_contexts (token, job_no, revision, purpose) VALUES (?, ?, ?, ?)
    ''', ((ctx.token, ctx.job_no, ctx.revision, ctx.purpose.value) for ctx in contexts))
    return contexts


def render_pick_forms(contexts: tuple[PickFormContext, ...]) -> str:
    forms = []
    for context in contexts:
        purpose = context.purpose
        forms.append(f'''
          <form method="post" action="/jobs/{escape(context.job_no)}/pick" data-pick="{purpose.value}">
            <fieldset><legend>{purpose.label}</legend>
              <input type="hidden" name="context" value="{escape(context.token)}">
              <input type="hidden" name="purpose" value="{purpose.value}">
              <label>纸面 X <input name="x" type="number" step="1" required></label>
              <label>纸面 Y <input name="y" type="number" step="1" required></label>
              <button>登记{purpose.label}点</button>
            </fieldset>
          </form>
        ''')
    return ''.join(forms)


def read_pick_submission(db: sqlite3.Connection, job_no: str,
                         fields: Mapping[str, str]) -> PickSubmission:
    token = fields.get('context')
    if not token:
        raise InvalidPickForm('缺少原校样页上下文，请使用校样页取点。')
    row = db.execute('SELECT * FROM pick_contexts WHERE token = ?', (token,)).fetchone()
    if row is None:
        raise InvalidPickForm('无法识别原校样页。')
    if row['job_no'] != job_no:
        raise InvalidPickForm('原校样页属于另一工作单。')
    if fields.get('purpose') != row['purpose']:
        raise InvalidPickForm('取点用途与原校样页控件不符。')
    try:
        point = read_integer(fields.get('x', '')), read_integer(fields.get('y', ''))
    except ValueError as error:
        raise InvalidPickForm('取点需要两个纸面整数格坐标。') from error
    context = PickFormContext(token, job_no, row['revision'], PickPurpose(row['purpose']))
    return PickSubmission(context, point)
