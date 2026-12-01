from collections.abc import Iterable

from marks.anchors import AnchorMark, ReviewStatus


class ProofNotReady(ValueError):
    pass


def reviewed_for_issue(marks: Iterable[AnchorMark]) -> tuple[AnchorMark, ...]:
    reviewed = tuple(mark for mark in marks if mark.status is ReviewStatus.REVIEWED)
    if not reviewed:
        raise ProofNotReady('签样至少需要一处已复核标记。')
    return reviewed
