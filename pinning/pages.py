import sqlite3
from html import escape

from alignment.history import current_placement, placement_at
from alignment.placement import Placement
from jobs.catalog import JobCatalog, SheetJob
from marks.anchors import AnchorMedium, ReviewStatus
from marks.projection import ProjectedMark
from marks.register import MarkRegister
from pinning.ledger import PinLedger, PinOrder, PinReceipt, UnknownPinOrder, UnknownPinReceipt

MODE_NOTE = ('<p>现场叠放两种办理方式任选其一：'
             '<strong>工作台保护</strong>——领单后至报实前，破坏原两点同位的对位与撤销会被拒绝，'
             '保持原针位的调整照办，现场按受保护的当前叠放下针；'
             '<strong>独立夹存</strong>——先按所见确认夹存当前叠放，之后可另改校样，'
             '现场仍按已确认的夹存版下针报实，确认前同样受工作台保护。</p>')


def _transform_text(transform) -> str:
    x, y = transform.offset
    return f'片坐标到纸面坐标为绕 (0,0) 逆时针转 {transform.turns * 90}° 后加 ({x},{y})。'


def render_basis(placement: Placement) -> str:
    return (f'<p data-pin-basis-revision="{placement.revision}">下针排版：版号 {placement.revision}，'
            f'{_transform_text(placement.transform)}</p>')


def render_receipt_basis(receipt: PinReceipt) -> str:
    return (f'<p data-pin-basis-revision="{receipt.basis_revision}">下针排版依据：版号 '
            f'{receipt.basis_revision}，{_transform_text(receipt.basis_transform)}</p>')


def _points_table(paper_mark_id: int, paper_point, film_mark_id: int, film_point) -> str:
    px, py = paper_point
    fx, fy = film_point
    return ('<div class="table-wrap"><table><thead><tr><th>标记号</th><th>介质</th>'
            '<th>介质坐标</th></tr></thead><tbody>'
            f'<tr data-pin-paper-mark="{paper_mark_id}" data-medium="paper" data-x="{px}" data-y="{py}">'
            f'<td>{paper_mark_id}</td><td>印纸</td><td>({px},{py})</td></tr>'
            f'<tr data-pin-film-mark="{film_mark_id}" data-medium="film" data-x="{fx}" data-y="{fy}">'
            f'<td>{film_mark_id}</td><td>透明片</td><td>({fx},{fy})</td></tr>'
            '</tbody></table></div>')


def _clamp_form(order: PinOrder, current_revision: int) -> str:
    return (f'<form method="post" action="{escape(order.href)}/clamp" data-pin-clamp>'
            '<fieldset><legend>确认独立夹存</legend>'
            f'<label>所见当前版号 <input name="basis_revision" type="number" min="0" '
            f'value="{current_revision}" required></label>'
            '<button>确认夹存当前叠放</button></fieldset></form>')


def _report_form(order: PinOrder, basis_revision: int) -> str:
    x, y = order.pin_point
    return (f'<form method="post" action="{escape(order.href)}/report" data-pin-report>'
            '<fieldset><legend>报实针格</legend>'
            f'<label>实针纸格 X <input name="x" type="number" step="1" value="{x}" required></label>'
            f'<label>Y <input name="y" type="number" step="1" value="{y}" required></label>'
            f'<label>下针排版版号 <input name="basis_revision" type="number" min="0" '
            f'value="{basis_revision}" required></label>'
            '<button>报实</button></fieldset></form>')


def _order_marks(db: sqlite3.Connection, order: PinOrder):
    register = MarkRegister(db)
    return (register.get_mark(order.job_no, order.paper_mark_id),
            register.get_mark(order.job_no, order.film_mark_id))


def render_order_page(db: sqlite3.Connection, job_no: str, pin_id: int) -> str:
    JobCatalog(db).require_job(job_no)
    ledger = PinLedger(db)
    order = ledger.find_order(job_no, pin_id)
    if order is None:
        raise UnknownPinOrder('本单没有该同位单。')
    paper_mark, film_mark = _order_marks(db, order)
    receipt = ledger.find_receipt_for_order(order.pin_id)
    x, y = order.pin_point
    parts = [f'<p data-pin-order="{order.pin_id}">同位单 #{order.pin_id}，工作单 {escape(job_no)}。</p>',
             f'<p data-pin-grid-x="{x}" data-pin-grid-y="{y}">针格 ({x},{y})。</p>',
             '<h2>针位两点</h2>',
             _points_table(order.paper_mark_id, paper_mark.anchor.point,
                           order.film_mark_id, film_mark.anchor.point)]
    if receipt is not None:
        parts += ['<h2>下针排版与报实状态</h2>',
                  f'<p data-pin-status="reported">已报实：实记 #{receipt.receipt_id}，'
                  f'复领仍显示首次办成的实据。</p>',
                  render_receipt_basis(receipt),
                  f'<p><a href="{escape(receipt.href)}">打开原实记</a></p>']
    elif order.clamp_revision is not None:
        basis = placement_at(db, job_no, order.clamp_revision)
        parts += ['<h2>下针排版与报实状态</h2>',
                  '<p data-pin-status="clamped">待报实。已确认独立夹存：现场按夹存排版下针，'
                  '另改校样也只按该夹存版报实。</p>',
                  render_basis(basis),
                  _report_form(order, order.clamp_revision)]
    else:
        current = current_placement(db, job_no)
        parts += ['<h2>下针排版与报实状态</h2>',
                  f'<p data-pin-status="protected">待报实。工作台保护中：现场按受保护的当前叠放下针；'
                  f'领单版号 {order.created_revision} 起至报实前正式在用且保留原针位的排版，'
                  '均可作为本次下针依据。</p>',
                  render_basis(current),
                  '<div class="controls">',
                  _clamp_form(order, current.revision),
                  _report_form(order, current.revision),
                  '</div>']
    parts += [MODE_NOTE, f'<p><a href="/jobs/{escape(job_no)}">返回当前校样</a></p>']
    return ''.join(parts)


def render_receipt_page(db: sqlite3.Connection, job_no: str, receipt_id: int) -> str:
    JobCatalog(db).require_job(job_no)
    ledger = PinLedger(db)
    receipt = ledger.find_receipt(job_no, receipt_id)
    if receipt is None:
        raise UnknownPinReceipt('本单没有该实记。')
    order = ledger.find_order(job_no, receipt.pin_id)
    paper_mark, film_mark = _order_marks(db, order)
    x, y = receipt.pin_point
    return (f'<p data-pin-receipt="{receipt.receipt_id}" data-pin-order="{receipt.pin_id}">'
            f'实记 #{receipt.receipt_id}，同位单 #{receipt.pin_id}，工作单 {escape(job_no)}。</p>'
            f'<p data-pin-grid-x="{x}" data-pin-grid-y="{y}">首次报实办成的针格 ({x},{y})，'
            '实记只归领单指定的两点。</p>'
            '<h2>针位两点</h2>'
            + _points_table(receipt.paper_mark_id, paper_mark.anchor.point,
                            receipt.film_mark_id, film_mark.anchor.point)
            + render_receipt_basis(receipt)
            + f'<p><a href="{escape(order.href)}">同位单页</a></p>'
            + f'<p><a href="/jobs/{escape(job_no)}">返回当前校样</a></p>')


def render_pin_section(db: sqlite3.Connection, job: SheetJob, placement: Placement,
                       marks: tuple[ProjectedMark, ...]) -> str:
    ledger = PinLedger(db)
    order = ledger.find_order_by_job(job.job_no)
    href = escape(job.href)
    if order is None:
        options = {}
        for medium in (AnchorMedium.PAPER, AnchorMedium.FILM):
            entries = (mark for mark in marks
                       if mark.medium is medium and mark.status is ReviewStatus.REVIEWED)
            options[medium] = ''.join(
                f'<option value="{mark.mark_id}">#{mark.mark_id} '
                f'({mark.paper_point[0]},{mark.paper_point[1]})</option>' for mark in entries)
        return (f'<h2>同位针记</h2>{MODE_NOTE}'
                '<p>按所见版选同单已复核、纸内同格的一个纸点和一个片点领单，每张工作单只领一次。</p>'
                f'<form method="post" action="{href}/pin-orders" data-pin-claim>'
                f'<input type="hidden" name="revision" value="{placement.revision}">'
                f'<label>纸点 <select name="paper_mark_id">{options[AnchorMedium.PAPER]}</select></label>'
                f'<label>片点 <select name="film_mark_id">{options[AnchorMedium.FILM]}</select></label>'
                '<button>领同位单</button></form>')
    x, y = order.pin_point
    if ledger.find_receipt_for_order(order.pin_id) is not None:
        status, note = 'reported', '已报实，可按原入口签样'
    elif order.clamp_revision is not None:
        status, note = 'clamped', '已确认夹存待报实，报实前签样入口暂不可用'
    else:
        status, note = 'protected', '工作台保护中待报实，报实前签样入口暂不可用'
    return (f'<h2>同位针记</h2>{MODE_NOTE}'
            f'<p data-pin-order="{order.pin_id}" data-pin-status="{status}" '
            f'data-pin-grid-x="{x}" data-pin-grid-y="{y}">同位单 #{order.pin_id}，'
            f'针格 ({x},{y})，{note}。</p>'
            f'<p><a href="{escape(order.href)}">办理同位单 #{order.pin_id}</a></p>')
