import argparse
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from alignment.ledger import PlacementLedger
from alignment.moves import InvalidMove, place
from alignment.undo import UndoRejected, undo
from jobs.catalog import JobCatalog, UnknownJob, open_database, transaction
from jobs.intake import JobOpenError, open_job
from jobs.sample import load_sample, read_sample_definition
from marks.anchors import ReviewStatus
from marks.projection import ProjectedMark
from marks.register import MarkRegister
from marks.review import ReviewRejected, review
from pinning.ledger import PinLedger, UnknownPinOrder, UnknownPinReceipt
from pinning.orders import PinConflict, claim_order, clamp_order
from pinning.pages import render_order_page, render_receipt_basis, render_receipt_page
from pinning.report import report_pin
from proof.forms import initialize_form_contexts, read_integer
from proof.grid import build_grid_view, render_grid
from proof.workbench import (render_current_state, render_document, render_home,
                             render_placement, submit_pick, view)
from release.archive import IssuedProof, ProofLookupRejected, initialize_archive, lookup
from release.issue import IssueFailed, issue
from release.readiness import ProofNotReady
from release.worksheet import render_worksheet

SAMPLE_PATH = Path(__file__).resolve().parents[1] / 'samples' / 'classroom.json'


@dataclass(frozen=True)
class Response:
    status: int
    title: str
    body: str
    location: str | None = None


class BadRequest(ValueError):
    pass


class UnknownRoute(LookupError):
    pass


def _fields(encoded: str) -> dict[str, str]:
    try:
        values = parse_qs(encoded, keep_blank_values=True, strict_parsing=True,
                          errors='strict', max_num_fields=32)
    except ValueError as error:
        raise BadRequest('无法读取表单。') from error
    if any(len(entries) != 1 for entries in values.values()):
        raise BadRequest('表单字段不能重复。')
    return {name: entries[0] for name, entries in values.items()}


def _number(fields: dict[str, str], name: str) -> int:
    try:
        return read_integer(fields.get(name, ''))
    except ValueError as error:
        raise BadRequest(f'字段 {name} 需要有效整数。') from error


def _return_link(href: str) -> str:
    return f'<p><a href="{escape(href)}">返回当前校样</a></p>'


def _pin_section(issued: IssuedProof) -> str:
    receipt = issued.pin
    if receipt is None:
        return ''
    x, y = receipt.pin_point
    return (f'<h2>同位针记</h2>'
            f'<p data-proof-pin-receipt="{receipt.receipt_id}" data-pin-order="{receipt.pin_id}" '
            f'data-pin-paper-mark="{receipt.paper_mark_id}" data-pin-film-mark="{receipt.film_mark_id}" '
            f'data-pin-grid-x="{x}" data-pin-grid-y="{y}">实记 #{receipt.receipt_id}，'
            f'同位单 #{receipt.pin_id}：纸点 #{receipt.paper_mark_id}、片点 #{receipt.film_mark_id}，'
            f'实针纸格 ({x},{y})。</p>'
            f'{render_receipt_basis(receipt)}'
            f'<p><a href="{escape(receipt.href)}">实记原号地址</a></p>')


def _issued_page(issued: IssuedProof) -> str:
    marks = tuple(ProjectedMark(line.mark_id, line.medium, line.paper_point, ReviewStatus.REVIEWED)
                  for line in issued.worksheet.lines)
    grid = build_grid_view(issued.media, issued.placement.transform, marks)
    return (f'<p data-proof-id="{issued.proof_id}">固定样张 #{issued.proof_id}，工作单 {escape(issued.job_no)}。</p>'
            f'{render_placement(issued.placement)}{render_grid(grid)}{render_worksheet(issued.worksheet)}'
            f'{_pin_section(issued)}'
            f'<p><a href="{escape(issued.href)}">样张原号地址</a></p>'
            f'{_return_link(f"/jobs/{issued.job_no}")}')


def _redirect(href: str) -> Response:
    return Response(303, '工作单已就绪', _return_link(href), href)


def _get(db: sqlite3.Connection, parts: list[str], fields: dict[str, str]) -> Response:
    if not parts:
        return Response(200, '工作单', render_home(JobCatalog(db).list_jobs()))
    if len(parts) < 2 or parts[0] != 'jobs':
        raise UnknownRoute('没有这个页面。')
    job_no = parts[1]
    if len(parts) == 2:
        page = view(db, job_no)
        return Response(200, f'校样 {job_no}', page.html)
    if len(parts) == 4 and parts[2] == 'pin-orders':
        pin_id = _number({'pin_id': parts[3]}, 'pin_id')
        return Response(200, f'同位单 #{pin_id}', render_order_page(db, job_no, pin_id))
    if len(parts) == 4 and parts[2] == 'pin-receipts':
        receipt_id = _number({'receipt_id': parts[3]}, 'receipt_id')
        return Response(200, f'实记 #{receipt_id}', render_receipt_page(db, job_no, receipt_id))
    if len(parts) == 3 and parts[2] == 'lookup':
        proof_id = _number(fields, 'proof_id')
    elif len(parts) == 4 and parts[2] == 'proofs':
        proof_id = _number({'proof_id': parts[3]}, 'proof_id')
    else:
        raise UnknownRoute('没有这个页面。')
    issued = lookup(db, job_no, proof_id)
    return Response(200, f'样张 #{issued.proof_id}', _issued_page(issued))


def _post(db: sqlite3.Connection, parts: list[str], fields: dict[str, str]) -> Response:
    if parts == ['jobs']:
        opened = open_job(db, fields.get('job_no', ''),
                          (_number(fields, 'paper_width'), _number(fields, 'paper_height')),
                          (_number(fields, 'film_width'), _number(fields, 'film_height')),
                          (_number(fields, 'origin_x'), _number(fields, 'origin_y')))
        return _redirect(opened.href)
    if parts == ['sample']:
        return _redirect(load_sample(db, read_sample_definition(SAMPLE_PATH)).href)
    if len(parts) < 2 or parts[0] != 'jobs':
        raise UnknownRoute('没有这个操作。')
    job_no = parts[1]
    if len(parts) == 3 and parts[2] == 'pin-orders':
        order = claim_order(db, job_no, _number(fields, 'revision'),
                            _number(fields, 'paper_mark_id'), _number(fields, 'film_mark_id'))
        return Response(201, f'同位单 #{order.pin_id} 已领取',
                        render_order_page(db, job_no, order.pin_id), order.href)
    if len(parts) == 5 and parts[2] == 'pin-orders' and parts[4] == 'clamp':
        pin_id = _number({'pin_id': parts[3]}, 'pin_id')
        order = clamp_order(db, job_no, pin_id, _number(fields, 'basis_revision'))
        return Response(200, f'同位单 #{order.pin_id} 已确认夹存',
                        render_order_page(db, job_no, order.pin_id))
    if len(parts) == 5 and parts[2] == 'pin-orders' and parts[4] == 'report':
        pin_id = _number({'pin_id': parts[3]}, 'pin_id')
        receipt = report_pin(db, job_no, pin_id,
                             (_number(fields, 'x'), _number(fields, 'y')),
                             _number(fields, 'basis_revision'))
        return Response(200, f'实记 #{receipt.receipt_id}',
                        render_receipt_page(db, job_no, receipt.receipt_id), receipt.href)
    if len(parts) != 3:
        raise UnknownRoute('没有这个操作。')
    job = JobCatalog(db).require_job(job_no)
    link = _return_link(job.href)
    action = parts[2]
    if action == 'place':
        dx = _number(fields, 'dx') if 'dx' in fields else None
        dy = _number(fields, 'dy') if 'dy' in fields else None
        receipt = place(db, job_no, fields.get('kind', ''), dx, dy)
        return Response(201, '对位已记录', f'<p data-action-id="{receipt.action_id}">'
                        f'动作 #{receipt.action_id}。</p>{render_placement(receipt.placement)}{link}')
    if action == 'undo':
        placement = undo(db, job_no, _number(fields, 'action_id'))
        return Response(200, '对位已撤销', render_placement(placement) + link)
    if action == 'pick':
        status, body = submit_pick(db, job_no, fields)
        return Response(status, '点记回执' if status == 201 else '取点失败', body)
    if action == 'review':
        mark = review(db, job_no, _number(fields, 'mark_id'))
        return Response(200, '复核回执', f'<p data-reviewed-mark="{mark.mark_id}" '
                        f'data-status="{mark.status.value}">标记 #{mark.mark_id} {mark.status.label}。</p>{link}')
    raise UnknownRoute('没有这个操作。')


def _dispatch(db: sqlite3.Connection, method: str, parts: list[str], fields: dict[str, str]) -> Response:
    if method == 'POST' and len(parts) == 3 and parts[0] == 'jobs' and parts[2] == 'issue':
        issued = issue(db, parts[1])
        return Response(201, f'样张 #{issued.proof_id} 已签发', _issued_page(issued), issued.href)
    writes_contexts = len(parts) == 2 and parts[0] == 'jobs'
    with transaction(db, write=method == 'POST' or writes_contexts):
        return _post(db, parts, fields) if method == 'POST' else _get(db, parts, fields)


class WorkbenchHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self._handle('GET')

    def do_POST(self) -> None:
        self._handle('POST')

    def _read_post(self) -> dict[str, str]:
        if self.headers.get_content_type() != 'application/x-www-form-urlencoded':
            raise BadRequest('请使用网页表单格式提交。')
        raw_size = self.headers.get('Content-Length', '')
        if not raw_size.isascii() or not raw_size.isdecimal() or len(raw_size) > 5:
            raise BadRequest('表单长度无效。')
        size = int(raw_size)
        if size > 32768:
            raise BadRequest('表单内容过长。')
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise BadRequest('表单传输未完成。')
        try:
            return _fields(raw.decode('utf-8'))
        except UnicodeError as error:
            raise BadRequest('表单编码无效。') from error

    def _handle(self, method: str) -> None:
        href = '/'
        try:
            try:
                requested = urlsplit(self.path)
            except ValueError as error:
                raise BadRequest('请求地址无效。') from error
            parts = requested.path.strip('/').split('/') if requested.path.strip('/') else []
            fields = self._read_post() if method == 'POST' else _fields(requested.query)
            with closing(open_database(self.server.database)) as db:
                if len(parts) >= 2 and parts[0] == 'jobs':
                    job = JobCatalog(db).get_job(parts[1])
                    if job is not None:
                        href = job.href
                try:
                    response = _dispatch(db, method, parts, fields)
                except PinConflict as error:
                    response = self._pin_conflict(db, href, str(error))
        except JobOpenError as error:
            response = self._error(409 if error.conflict else 400, str(error), href)
        except (UnknownJob, UnknownRoute, ProofLookupRejected,
                UnknownPinOrder, UnknownPinReceipt) as error:
            response = self._error(404, str(error), href)
        except (BadRequest, InvalidMove, UndoRejected, ReviewRejected) as error:
            response = self._error(400, str(error), href)
        except ProofNotReady as error:
            response = self._error(409, str(error), href)
        except IssueFailed as error:
            response = self._error(503, str(error), href)
        except sqlite3.Error:
            response = self._error(503, '数据库暂时无法完成请求。', href)
        self._respond(response)

    def _pin_conflict(self, db: sqlite3.Connection, href: str, message: str) -> Response:
        body = f'<p role="alert">{escape(message)}</p>'
        if href == '/':
            return Response(409, '请求未完成', body + '<p><a href="/">返回开单页</a></p>')
        job_no = href.rsplit('/', 1)[-1]
        body += render_current_state(db, job_no) + _return_link(href)
        return Response(409, '请求未完成', body)

    def _error(self, status: int, message: str, href: str) -> Response:
        link = '<p><a href="/">返回开单页</a></p>' if href == '/' else _return_link(href)
        return Response(status, '请求未完成', f'<p role="alert">{escape(message)}</p>{link}')

    def _respond(self, response: Response) -> None:
        encoded = render_document(response.title, response.body).encode('utf-8')
        self.send_response(response.status)
        self.send_header('Content-Type', 'text/html; charset=utf-8')
        self.send_header('Content-Length', str(len(encoded)))
        self.send_header('Cache-Control', 'no-store')
        if response.location is not None:
            self.send_header('Location', response.location)
        self.end_headers()
        self.wfile.write(encoded)


class WorkbenchServer(ThreadingHTTPServer):
    def __init__(self, database: str | Path, port: int):
        self.database = database
        super().__init__(('127.0.0.1', port), WorkbenchHandler)


def initialize_workbench(database: str | Path) -> None:
    with closing(open_database(database)) as db:
        JobCatalog(db).initialize()
        PlacementLedger(db).initialize()
        initialize_form_contexts(db)
        MarkRegister(db).initialize()
        PinLedger(db).initialize()
        initialize_archive(db)


def serve(database: str | Path, port: int = 8765) -> WorkbenchServer:
    initialize_workbench(database)
    return WorkbenchServer(database, port)


def main() -> None:
    parser = argparse.ArgumentParser(description='运行暗房叠片校样台')
    parser.add_argument('--db', type=Path, default=Path('darkroom.sqlite3'))
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    with serve(args.db, args.port) as server:
        print(f'暗房叠片校样台 http://127.0.0.1:{server.server_port}/', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
