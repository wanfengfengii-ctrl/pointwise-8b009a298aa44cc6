from collections.abc import Iterable
from dataclasses import dataclass

from alignment.placement import Placement
from jobs.media import Point
from marks.anchors import AnchorMark, AnchorMedium
from marks.projection import project_marks


@dataclass(frozen=True)
class WorksheetLine:
    mark_id: int
    medium: AnchorMedium
    paper_point: Point


@dataclass(frozen=True)
class Worksheet:
    lines: tuple[WorksheetLine, ...]


def build_worksheet(placement: Placement, marks: Iterable[AnchorMark]) -> Worksheet:
    ordered = sorted(marks, key=lambda mark: mark.mark_id)
    return Worksheet(tuple(WorksheetLine(mark.mark_id, mark.medium, mark.paper_point)
                           for mark in project_marks(ordered, placement.transform)))


def render_worksheet(worksheet: Worksheet) -> str:
    rows = []
    for line in worksheet.lines:
        x, y = line.paper_point
        operation = '修版' if line.medium is AnchorMedium.FILM else '套准'
        rows.append(f'<tr data-worksheet-mark="{line.mark_id}" data-medium="{line.medium.value}" '
                    f'data-x="{x}" data-y="{y}"><td>{line.mark_id}</td><td>{line.medium.label}</td>'
                    f'<td>{operation}</td><td>({x},{y})</td></tr>')
    return ('<h2>逐点修版单</h2><div class="table-wrap"><table><thead><tr><th>编号</th>'
            '<th>处理介质</th><th>处理</th><th>纸面位置</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')
