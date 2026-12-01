from html import escape

from marks.intake import PickReceipt


def render_pick_success(receipt: PickReceipt, href: str) -> str:
    mark = receipt.projected
    x, y = mark.paper_point
    attrs = (f'data-pick-mark="{mark.mark_id}" data-medium="{mark.medium.value}" '
             f'data-x="{x}" data-y="{y}" data-source-revision="{receipt.mark.source_revision}"')
    return (f'<p role="status" {attrs}>已登记标记 #{mark.mark_id}，{mark.medium.label}，'
            f'当前纸面位置 ({x},{y})，{mark.status.label}。</p>'
            f'<p><a href="{escape(href)}">查看当前校样</a></p>')


def render_pick_rejection(message: str, href: str) -> str:
    return (f'<p role="alert">取点失败。{escape(message)}</p>'
            f'<p><a href="{escape(href)}">返回当前校样</a></p>')
