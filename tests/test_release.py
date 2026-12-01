from contextlib import closing

from alignment.moves import place
from jobs.catalog import open_database, transaction
from marks.review import review
from release.archive import ProofLookupRejected, lookup
from release.issue import IssueFailed, issue
from release.readiness import ProofNotReady
from tests.support import DatabaseCase, Page


class TestRelease(DatabaseCase):
    def _counts(self):
        heads = self.db.execute('SELECT COUNT(*) FROM issued_proofs').fetchone()[0]
        lines = self.db.execute('SELECT COUNT(*) FROM issued_lines').fetchone()[0]
        return heads, lines

    def _reviewed(self, *, job_no='A', point=(1, 2)):
        mark_id = self.saved_pick('film', *point, job_no=job_no)
        with transaction(self.db):
            review(self.db, job_no, mark_id)
        return mark_id

    def test_frozen_proof(self):
        job = self.job()
        mark_id = self._reviewed()
        original = self.page()
        issued = issue(self.db, 'A')
        self.assertEqual(issued.placement, original.placement)
        self.assertEqual(issued.media, job.media)
        self.assertEqual([(line.mark_id, line.medium, line.paper_point) for line in issued.worksheet.lines],
                         [(mark_id, 'film', (1, 2))])
        self.assertEqual(Page(original.html).marks('live'), [(mark_id, 'film', (1, 2))])
        self.assertEqual(lookup(self.db, 'A', issued.proof_id), issued)
        with transaction(self.db):
            place(self.db, 'A', 'shift', 10, 1)
        current = self.page()
        self.assertNotEqual(current.placement, issued.placement)
        self.assertEqual(Page(current.html).marks('live'), [(mark_id, 'film', (11, 3))])
        with closing(open_database(self.path)) as reopened:
            self.assertEqual(lookup(reopened, 'A', issued.proof_id), issued)

    def test_issue_preserves_off_sheet_coordinates(self):
        self.job(paper=(8, 8), film=(4, 4))
        mark_id = self._reviewed()
        with transaction(self.db):
            place(self.db, 'A', 'shift', -4, 0)
        issued = issue(self.db, 'A')
        line, = issued.worksheet.lines
        self.assertEqual((line.mark_id, line.medium, line.paper_point), (mark_id, 'film', (-3, 2)))
        self.assertEqual(lookup(self.db, 'A', issued.proof_id), issued)

    def test_reviewed_subset(self):
        self.job()
        pending = self.saved_pick('paper', 1, 2)
        second = self._reviewed(point=(3, 4))
        third = self.saved_pick('paper', 4, 2)
        with transaction(self.db):
            review(self.db, 'A', third)
        issued = issue(self.db, 'A')
        self.assertEqual([(line.mark_id, line.medium, line.paper_point) for line in issued.worksheet.lines],
                         [(second, 'film', (3, 4)), (third, 'paper', (4, 2))])
        self.assertEqual(lookup(self.db, 'A', issued.proof_id).worksheet, issued.worksheet)
        with transaction(self.db):
            review(self.db, 'A', pending)
        self.assertEqual(lookup(self.db, 'A', issued.proof_id), issued)

    def test_issue_rollback(self):
        self.job()
        self._reviewed()
        original = issue(self.db, 'A')
        pending = self.saved_pick('paper', 2, 2)
        with transaction(self.db):
            review(self.db, 'A', pending)
        self.db.execute(f'''
            CREATE TRIGGER reject_second_line BEFORE INSERT ON issued_lines
            WHEN NEW.mark_id = {pending}
            BEGIN
                SELECT RAISE(ABORT, 'worksheet line write failed');
            END
        ''')
        with self.assertRaises(IssueFailed) as failed:
            issue(self.db, 'A')
        self.assertIn('worksheet line write failed', str(failed.exception.__cause__))
        self.assertEqual(self._counts(), (1, 1))
        self.assertEqual(lookup(self.db, 'A', original.proof_id), original)
        self.db.execute('DROP TRIGGER reject_second_line')
        replacement = issue(self.db, 'A')
        self.assertEqual(len(replacement.worksheet.lines), 2)
        self.assertEqual(self._counts(), (2, 3))

    def test_foreign_lookup(self):
        self.job('A')
        self.job('B')
        self._reviewed()
        issued = issue(self.db, 'A')
        with self.assertRaises(ProofLookupRejected):
            lookup(self.db, 'B', issued.proof_id)
        self.assertEqual(lookup(self.db, 'A', issued.proof_id), issued)

    def test_unknown_lookup(self):
        self.job()
        with self.assertRaises(ProofLookupRejected):
            lookup(self.db, 'A', 999)
        self.assertEqual(self._counts(), (0, 0))

    def test_unreviewed(self):
        self.job()
        self.saved_pick('film', 1, 2)
        with self.assertRaisesRegex(ProofNotReady, '已复核'):
            issue(self.db, 'A')
        self.assertEqual(self._counts(), (0, 0))
        with self.assertRaises(ProofLookupRejected):
            lookup(self.db, 'A', 1)

    def test_empty_preview(self):
        self.job()
        page = Page(self.page().html)
        self.assertEqual(set(page.forms), {'film', 'paper'})
        self.assertEqual(page.marks('live'), [])
        self.assertIn('尚无标记', page.html)
        with self.assertRaises(ProofNotReady):
            issue(self.db, 'A')
        self.assertEqual(self._counts(), (0, 0))
