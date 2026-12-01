from alignment.ledger import PlacementLedger
from alignment.moves import place
from alignment.undo import undo
from jobs.catalog import transaction
from marks.register import MarkRegister
from marks.review import ReviewRejected, review
from tests.support import DatabaseCase, Page


class TestProof(DatabaseCase):
    def test_two_media_from_retained_pages(self):
        self.job()
        with transaction(self.db):
            rotated = place(self.db, 'A', 'ccw')
        film_page = Page(self.page().html)
        paper_page = Page(self.page().html)
        self.assertEqual(film_page.only('data-placement-revision'), str(rotated.action_id))
        self.assertEqual(paper_page.only('data-placement-revision'), str(rotated.action_id))
        with transaction(self.db):
            place(self.db, 'A', 'shift', 10, 0)
            undo(self.db, 'A', rotated.action_id)
        actual = []
        for medium, page in [('film', film_page), ('paper', paper_page)]:
            status, receipt = self.submit('A', page.forms[medium].point(0, 1))
            self.assertEqual(status, 201, receipt.html)
            self.assertEqual(receipt.only('data-source-revision'), str(rotated.action_id))
            actual.extend(receipt.marks('pick'))
        self.assertEqual([(medium, point) for _, medium, point in actual],
                         [('film', (11, 0)), ('paper', (0, 1))], 'RETAINED_PAGE_ALIGNMENT')
        stored = MarkRegister(self.db).list_marks('A')
        self.assertEqual([(mark.anchor.medium, mark.anchor.point) for mark in stored],
                         [('film', (1, 0)), ('paper', (0, 1))])
        self.assertEqual(Page(self.page().html).marks('live'), actual)

    def test_ordinary_pick(self):
        self.job()
        page = Page(self.page().html)
        picks = []
        for medium in ('film', 'paper'):
            status, receipt = self.submit('A', page.forms[medium].point(3, 2))
            self.assertEqual(status, 201, receipt.html)
            picks.extend(receipt.marks('pick'))
        self.assertNotEqual(picks[0][0], picks[1][0])
        self.assertEqual([(medium, point) for _, medium, point in picks], [('film', (3, 2)), ('paper', (3, 2))])
        self.assertEqual(Page(self.page().html).marks('live'), picks)

    def test_off_sheet_projection(self):
        self.job(paper=(8, 6), film=(4, 4))
        film_id = self.saved_pick('film', 1, 2)
        paper_id = self.saved_pick('paper', 1, 2)
        with transaction(self.db):
            place(self.db, 'A', 'shift', 10, 0)
        page = Page(self.page().html)
        self.assertEqual(page.marks('live'), [(film_id, 'film', (11, 2)), (paper_id, 'paper', (1, 2))])
        self.assertEqual(page.values('data-drawn-mark'), [str(paper_id)])
        self.assertIn('纸外', page.html)

    def test_review_identity(self):
        self.job()
        film_id = self.saved_pick('film', 3, 2)
        paper_id = self.saved_pick('paper', 3, 2)
        register = MarkRegister(self.db)
        before = register.list_marks('A')
        with transaction(self.db):
            updated = review(self.db, 'A', film_id)
            self.assertEqual(review(self.db, 'A', film_id), updated)
            place(self.db, 'A', 'shift', 1, 0)
        after = register.list_marks('A')
        self.assertEqual(after, (updated, before[1]))
        self.assertEqual(updated.anchor, before[0].anchor)
        self.assertEqual(updated.source_revision, before[0].source_revision)
        page = Page(self.page().html)
        self.assertEqual(page.values('data-status'), ['reviewed', 'pending'])
        self.assertEqual(page.marks('live'), [(film_id, 'film', (4, 2)), (paper_id, 'paper', (3, 2))])

    def test_review_reject(self):
        self.job('A')
        self.job('B')
        self.saved_pick('film', 2, 2)
        other = self.saved_pick('paper', 3, 2, job_no='B')
        register = MarkRegister(self.db)
        before = register.list_marks('A'), register.list_marks('B')
        for mark_id in (other, 999):
            with self.assertRaisesRegex(ReviewRejected, '本单没有'), transaction(self.db):
                review(self.db, 'A', mark_id)
        self.assertEqual((register.list_marks('A'), register.list_marks('B')), before)

    def test_wrong_page(self):
        self.job('A')
        self.job('B')
        self.saved_pick('paper', 1, 1, job_no='B')
        form = Page(self.page('A').html).forms['paper']
        ledger, register = PlacementLedger(self.db), MarkRegister(self.db)
        before = [(ledger.read_events(job), register.list_marks(job)) for job in ('A', 'B')]
        status, rejected = self.submit('B', form.point(1, 2))
        self.assertEqual(status, 400)
        self.assertIn('另一工作单', rejected.html)
        self.assertEqual([(ledger.read_events(job), register.list_marks(job)) for job in ('A', 'B')], before)

    def test_invalid_context(self):
        self.job()
        form = Page(self.page().html).forms['film']
        valid = form.point(1, 1)
        invalid = (({'purpose': 'film', 'x': '1', 'y': '1'}, '缺少原校样页'),
                   (dict(valid, context='unknown'), '无法识别'),
                   (dict(valid, purpose='paper'), '用途与原校样页控件不符'),
                   ({key: value for key, value in valid.items() if key != 'purpose'}, '用途与原校样页控件不符'),
                   (dict(valid, x='1.5'), '整数格'))
        for fields, message in invalid:
            with self.subTest(message=message):
                status, rejected = self.submit('A', fields)
                self.assertEqual(status, 400)
                self.assertIn(message, rejected.html)
        self.assertEqual(MarkRegister(self.db).list_marks('A'), ())
        self.assertEqual(len(PlacementLedger(self.db).read_events('A')), 0)

    def test_outside_sheet(self):
        self.job(paper=(8, 8), film=(4, 4))
        form = Page(self.page().html).forms['paper']
        status, receipt = self.submit('A', form.point(7, 1))
        self.assertEqual(status, 201)
        before = MarkRegister(self.db).list_marks('A')
        for point in [(8, 1), (1, 8), (-1, 1)]:
            status, rejected = self.submit('A', form.point(*point))
            self.assertEqual(status, 400)
            self.assertIn('超出印纸范围', rejected.html)
        self.assertEqual(MarkRegister(self.db).list_marks('A'), before)
        self.assertEqual(Page(self.page().html).marks('live'), receipt.marks('pick'))

    def test_film_footprint(self):
        self.job(paper=(8, 8), film=(4, 4))
        page = Page(self.page().html)
        status, rejected = self.submit('A', page.forms['film'].point(4, 1))
        self.assertEqual(status, 400)
        self.assertIn('超出原页的透明片范围', rejected.html)
        status, receipt = self.submit('A', page.forms['paper'].point(4, 1))
        self.assertEqual(status, 201)
        self.assertEqual([(medium, point) for _, medium, point in receipt.marks('pick')], [('paper', (4, 1))])
        self.assertEqual(len(MarkRegister(self.db).list_marks('A')), 1)
