import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from html import escape

from alignment.history import active_moves, current_placement
from alignment.ledger import PlacementLedger
from alignment.placement import Placement
from jobs.catalog import JobCatalog, SheetJob
from marks.intake import PickRejected, pick
from marks.projection import ProjectedMark, project_marks
from marks.register import MarkRegister
from pinning.pages import render_pin_section
from proof.forms import (InvalidPickForm, PickFormContext, create_pick_forms,
                         read_pick_submission, render_pick_forms)
from proof.grid import GridView, build_grid_view, render_grid
from proof.result import render_pick_rejection, render_pick_success


_STYLE = '''
:root{color-scheme:light;--ink:#182f33;--paper:#f7f5ed;--line:#c3cec5;--accent:#165953}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:1rem/1.5 system-ui,sans-serif}
header{background:#182f33;padding:.9rem max(1rem,calc((100vw - 68rem)/2))}header a{color:#fff;font-weight:650}
main{max-width:68rem;margin:auto;padding:1rem 1rem 3rem}a{color:var(--accent)}h1,h2{line-height:1.2}
figure{margin:1rem 0}figcaption{margin-top:.55rem;overflow-wrap:anywhere}
.paper-grid{position:relative;height:clamp(13rem,45vw,30rem);overflow:hidden;border:1px solid #889e94;background-color:white;
 background-image:linear-gradient(to right,#d7e2d8 1px,transparent 1px),linear-gradient(to top,#d7e2d8 1px,transparent 1px);background-position:left bottom}
.pin,.film-fill,.film-edge{position:absolute}.film-fill{background:#89cbbb52}.film-edge{color:#317e73}
.horizontal{border-top:2px solid}.vertical{border-left:2px solid}.pin{transform:translate(-50%,50%);z-index:2}
.pin.film{background:#a7363a;width:9px;height:9px;transform:translate(-50%,50%) rotate(45deg)}
.pin.paper{border:2px solid #0f4b87;width:16px;height:16px;border-radius:50%;z-index:3}
.controls{display:flex;flex-wrap:wrap;gap:1rem;align-items:flex-start}fieldset{border:1px solid var(--line);margin:0 0 .8rem;padding:.6rem}
label{display:inline-block;margin:.25rem}input{font:inherit;max-width:100%;padding:.25rem;border:1px solid #8d9e96;border-radius:4px}
input[type=number]{width:7rem}button{font:inherit;color:white;background:var(--accent);padding:.3rem .65rem;border:0;border-radius:4px;cursor:pointer}
:focus-visible{outline:3px solid #b05f1b;outline-offset:2px}table{width:100%;border-collapse:collapse;background:white}
th,td{text-align:left;padding:.45rem;border-bottom:1px solid var(--line)}.table-wrap{overflow-x:auto}
[role=alert]{color:#941f2d;border-left:4px solid;padding-left:.7rem}.actions li{margin:.35rem 0}.actions form{display:inline-block}
'''


@dataclass(frozen=True)
class ProofPage:
    job: SheetJob
    placement: Placement
    grid: GridView
    marks: tuple[ProjectedMark, ...]
    contexts: tuple[PickFormContext, ...]
    html: str


def render_document(title: str, body: str) -> str:
    heading = escape(title)
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{heading} · 暗房叠片校样台</title><style>{_STYLE}</style></head>'
            '<body><header><a href="/">暗房叠片校样台</a></header>'
            f'<main><h1>{heading}</h1>{body}</main></body></html>')


def render_home(jobs: tuple[SheetJob, ...]) -> str:
    links = ''.join(f'<li><a href="{escape(job.href)}">{escape(job.job_no)}</a></li>' for job in jobs)
    return f'''
      <h2>开工作单</h2>
      <form action="/jobs" method="post">
        <label>单号 <input name="job_no" maxlength="64" required></label>
        <fieldset><legend>印纸规格（格）</legend>
          <label>宽 <input name="paper_width" type="number" min="1" required></label>
          <label>高 <input name="paper_height" type="number" min="1" required></label>
        </fieldset>
        <fieldset><legend>透明片规格（格）</legend>
          <label>宽 <input name="film_width" type="number" min="1" required></label>
          <label>高 <input name="film_height" type="number" min="1" required></label>
        </fieldset>
        <label>共同原点 X <input name="origin_x" type="number" value="0" required></label>
        <label>共同原点 Y <input name="origin_y" type="number" value="0" required></label>
        <button>开单</button>
      </form>
      <h2>继续校样</h2>
      <form action="/sample" method="post"><button>载入课程样例</button></form>
      <ul>{links}</ul>
    '''


def render_placement(placement: Placement) -> str:
    transform = placement.transform
    x, y = transform.offset
    return (f'<p data-placement-revision="{placement.revision}">排版版号 {placement.revision}。'
            f'片坐标到纸面坐标为绕 (0,0) 逆时针转 {transform.turns * 90}° 后加 ({x},{y})。</p>')


def _alignment_controls(db: sqlite3.Connection, job: SheetJob) -> str:
    href = escape(job.href)
    events = active_moves(PlacementLedger(db).read_events(job.job_no))
    actions = []
    for event in events:
        actions.append(f'''
          <li>#{event.event_id} {escape(event.move.description())}
            <form method="post" action="{href}/undo">
              <button name="action_id" value="{event.event_id}">撤销 #{event.event_id}</button>
            </form>
          </li>''')
    history = f'<ul class="actions">{"".join(actions)}</ul>' if actions else '<p>当前无有效对位动作。</p>'
    return f'''
      <h2>调整对位</h2>
      <div class="controls">
        <form method="post" action="{href}/place">
          <button name="kind" value="ccw">逆时针转 90°</button>
          <button name="kind" value="cw">顺时针转 90°</button>
        </form>
        <form method="post" action="{href}/place">
          <input type="hidden" name="kind" value="shift">
          <label>右移格数 <input type="number" name="dx" value="0" required></label>
          <label>上移格数 <input type="number" name="dy" value="0" required></label>
          <button>平移</button>
        </form>
      </div>{history}
    '''


def _mark_table(job: SheetJob, marks: tuple[ProjectedMark, ...]) -> str:
    rows = []
    for mark in marks:
        x, y = mark.paper_point
        admission = ''
        if mark.status.value == 'pending':
            admission = (f'<form method="post" action="{escape(job.href)}/review">'
                         f'<button name="mark_id" value="{mark.mark_id}">复核 #{mark.mark_id}</button></form>')
        off_sheet = '' if job.media.paper.contains(mark.paper_point) else '（纸外）'
        rows.append(f'<tr data-live-mark="{mark.mark_id}" data-medium="{mark.medium.value}" '
                    f'data-x="{x}" data-y="{y}" data-status="{mark.status.value}">'
                    f'<td>{mark.mark_id}</td><td>{mark.medium.label}</td><td>({x},{y}){off_sheet}</td>'
                    f'<td>{mark.status.label}</td><td>{admission}</td></tr>')
    entries = ''.join(rows) or '<tr><td colspan="5">尚无标记。</td></tr>'
    return ('<div class="table-wrap"><table><thead><tr><th>编号</th><th>介质</th>'
            '<th>纸面位置</th><th>复核状态</th><th>操作</th></tr></thead>'
            f'<tbody>{entries}</tbody></table></div>')


def view(db: sqlite3.Connection, job_no: str) -> ProofPage:
    job = JobCatalog(db).require_job(job_no)
    placement = current_placement(db, job_no)
    marks = project_marks(MarkRegister(db).list_marks(job_no), placement.transform)
    grid = build_grid_view(job.media, placement.transform, marks)
    contexts = create_pick_forms(db, job_no, placement.revision)
    href = escape(job.href)
    html = f'''
      {render_placement(placement)}
      {render_grid(grid)}
      {_alignment_controls(db, job)}
      <h2>登记点记</h2><div class="controls">{render_pick_forms(contexts)}</div>
      <h2>标记与复核</h2>{_mark_table(job, marks)}
      {render_pin_section(db, job, placement, marks)}
      <h2>签样与查回</h2>
      <div class="controls">
        <form method="post" action="{href}/issue"><button>签发已复核点</button></form>
        <form method="get" action="{href}/lookup">
          <label>样张号 <input name="proof_id" type="number" min="1" required></label>
          <button>查回样张</button>
        </form>
      </div>
    '''
    return ProofPage(job, placement, grid, marks, contexts, html)


def render_current_state(db: sqlite3.Connection, job_no: str) -> str:
    """对位或领单冲突时回显的当前校样（只读，不新建取点上下文）。"""
    job = JobCatalog(db).require_job(job_no)
    placement = current_placement(db, job_no)
    marks = project_marks(MarkRegister(db).list_marks(job_no), placement.transform)
    grid = build_grid_view(job.media, placement.transform, marks)
    return (f'<h2>当前校样回显</h2>{render_placement(placement)}{render_grid(grid)}'
            f'{_mark_table(job, marks)}')


def submit_pick(db: sqlite3.Connection, job_no: str, fields: Mapping[str, str]) -> tuple[int, str]:
    job = JobCatalog(db).require_job(job_no)
    try:
        submitted = read_pick_submission(db, job_no, fields)
        source = submitted.context
        receipt = pick(db, job_no, source.revision, source.purpose, submitted.paper_point)
    except (InvalidPickForm, PickRejected) as error:
        return 400, render_pick_rejection(str(error), job.href)
    return 201, render_pick_success(receipt, job.href)
