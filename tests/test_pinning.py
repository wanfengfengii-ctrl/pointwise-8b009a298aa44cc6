import unittest
from contextlib import closing

from alignment.history import current_placement
from alignment.moves import place
from alignment.undo import undo
from jobs.catalog import open_database, transaction
from marks.review import review
from pinning.ledger import PinLedger
from pinning.orders import PinConflict, claim_order, clamp_order
from pinning.report import report_pin
from pinning_sample import seed
from release.archive import lookup
from release.issue import issue
from release.readiness import ProofNotReady
from tests.support import DatabaseCase, browser

PIN_GRID = (2, 0)


def _claim_fields(sample, **overrides):
    fields = {'revision': str(sample.revision),
              'paper_mark_id': str(sample.paper_mark_id),
              'film_mark_id': str(sample.film_mark_id)}
    fields.update({name: str(value) for name, value in overrides.items()})
    return fields


def _claim(client, sample, expected=201, **overrides):
    return client.post(sample.href + '/pin-orders', _claim_fields(sample, **overrides), expected)


class TestPinningHTTP(unittest.TestCase):
    def test_claim_validation(self):
        with browser() as client:
            sample = seed(client)
            href = sample.href
            stale = _claim(client, sample, 409, revision=0)
            self.assertIn('已过期', stale.html)
            self.assertIn('当前校样回显', stale.html)
            self.assertEqual(stale.only('data-placement-revision'), str(sample.revision))
            offgrid = _claim(client, sample, 409, film_mark_id=sample.other_film_mark_id)
            self.assertIn('纸内同格', offgrid.html)
            swapped = _claim(client, sample, 409, paper_mark_id=sample.film_mark_id,
                             film_mark_id=sample.paper_mark_id)
            self.assertIn('介质', swapped.html)
            page = client.get(href)
            form = page.forms['paper']
            pending = int(client.post(form.action, form.point(4, 4), 201).only('data-pick-mark'))
            unreviewed = _claim(client, sample, 409, paper_mark_id=pending)
            self.assertIn('已复核', unreviewed.html)
            self.assertIn('领同位单', page.html)
            self.assertIn('工作台保护', page.html)
            self.assertIn('独立夹存', page.html)

            claimed = _claim(client, sample)
            self.assertEqual(claimed.location, href + '/pin-orders/1')
            self.assertEqual(claimed.only('data-pin-order'), '1')
            self.assertEqual((claimed.only('data-pin-grid-x'), claimed.only('data-pin-grid-y')),
                             ('2', '0'))
            self.assertEqual(claimed.only('data-pin-status'), 'protected')
            self.assertEqual(claimed.only('data-pin-basis-revision'), str(sample.revision))
            self.assertEqual(claimed.marks('pin-paper'), [(sample.paper_mark_id, 'paper', PIN_GRID)])
            self.assertEqual(claimed.marks('pin-film'), [(sample.film_mark_id, 'film', (1, 0))])

            duplicate = _claim(client, sample, 409)
            self.assertIn('只领一次', duplicate.html)
            live = client.get(href)
            self.assertEqual(live.only('data-pin-status'), 'protected')
            blocked = client.post(href + '/issue', expected=409)
            self.assertIn('待报实', blocked.html)

    def test_protection_and_report(self):
        with browser() as client:
            sample = seed(client)
            href = sample.href
            order_href = _claim(client, sample).location
            turned = client.post(href + '/place', {'kind': 'ccw'}, 201)
            client.post(href + '/undo', {'action_id': turned.only('data-action-id')}, 200)
            kept_revision = client.get(href).only('data-placement-revision')
            self.assertNotEqual(kept_revision, str(sample.revision))
            broken = client.post(href + '/undo', {'action_id': sample.shift_id}, 409)
            self.assertIn('工作台保护', broken.html)
            self.assertIn('当前校样回显', broken.html)
            self.assertEqual(broken.only('data-placement-revision'), kept_revision)
            moved = client.post(href + '/place', {'kind': 'shift', 'dx': 1, 'dy': 0}, 409)
            self.assertIn('工作台保护', moved.html)
            self.assertIn('当前校样回显', moved.html)

            wrong_grid = client.post(order_href + '/report',
                                     {'x': 3, 'y': 0, 'basis_revision': sample.revision}, 409)
            self.assertIn('针格不符', wrong_grid.html)
            bad_basis = client.post(order_href + '/report',
                                    {'x': 2, 'y': 0, 'basis_revision': 99}, 409)
            self.assertIn('排版', bad_basis.html)
            reported = client.post(order_href + '/report',
                                   {'x': 2, 'y': 0, 'basis_revision': sample.revision}, 200)
            receipt_href = reported.location
            self.assertEqual(receipt_href, href + '/pin-receipts/1')
            self.assertEqual(reported.only('data-pin-receipt'), '1')
            self.assertEqual(reported.only('data-pin-basis-revision'), str(sample.revision))
            self.assertEqual(reported.marks('pin-film'), [(sample.film_mark_id, 'film', (1, 0))])
            self.assertEqual(reported.marks('pin-paper'), [(sample.paper_mark_id, 'paper', PIN_GRID)])

            reclaimed = client.post(order_href + '/report',
                                    {'x': 2, 'y': 0, 'basis_revision': sample.revision}, 200)
            self.assertEqual(reclaimed.location, receipt_href)
            self.assertEqual(reclaimed.only('data-pin-receipt'), '1')
            client.post(order_href + '/report',
                        {'x': 3, 'y': 0, 'basis_revision': sample.revision}, 409)
            order_page = client.get(order_href)
            self.assertEqual(order_page.only('data-pin-status'), 'reported')
            self.assertIn('实记 #1', order_page.html)

            client.post(href + '/undo', {'action_id': sample.shift_id}, 200)
            signed = client.post(href + '/issue', expected=201)
            self.assertEqual(signed.only('data-proof-pin-receipt'), '1')
            self.assertEqual(signed.only('data-pin-basis-revision'), str(sample.revision))
            self.assertEqual((signed.only('data-pin-grid-x'), signed.only('data-pin-grid-y')),
                             ('2', '0'))
            worksheet = {mark_id: point for mark_id, _, point in signed.marks('worksheet')}
            self.assertEqual(worksheet[sample.film_mark_id], (1, 0))
            self.assertEqual(worksheet[sample.other_film_mark_id], PIN_GRID)
            archived = client.get(signed.location)
            self.assertEqual(archived.only('data-proof-pin-receipt'), '1')
            self.assertEqual(archived.only('data-pin-basis-revision'), str(sample.revision))
            receipt_page = client.get(receipt_href)
            self.assertEqual(receipt_page.only('data-pin-order'), '1')

    def test_clamp_flow(self):
        with browser() as client:
            sample = seed(client)
            href = sample.href
            order_href = _claim(client, sample).location
            stale = client.post(order_href + '/clamp', {'basis_revision': sample.revision + 5}, 409)
            self.assertIn('已变', stale.html)
            clamped = client.post(order_href + '/clamp', {'basis_revision': sample.revision}, 200)
            self.assertEqual(clamped.only('data-pin-status'), 'clamped')
            self.assertEqual(clamped.only('data-pin-basis-revision'), str(sample.revision))
            again = client.post(order_href + '/clamp', {'basis_revision': sample.revision}, 200)
            self.assertEqual(again.only('data-pin-status'), 'clamped')

            client.post(href + '/undo', {'action_id': sample.shift_id}, 200)
            live = client.get(href)
            current_revision = live.only('data-placement-revision')
            self.assertNotEqual(current_revision, str(sample.revision))
            order_page = client.get(order_href)
            self.assertEqual(order_page.marks('pin-film'), [(sample.film_mark_id, 'film', (1, 0))])
            self.assertEqual(order_page.only('data-pin-basis-revision'), str(sample.revision))

            mismatch = client.post(order_href + '/report',
                                   {'x': 2, 'y': 0, 'basis_revision': current_revision}, 409)
            self.assertIn('夹存', mismatch.html)
            reported = client.post(order_href + '/report',
                                   {'x': 2, 'y': 0, 'basis_revision': sample.revision}, 200)
            self.assertEqual(reported.only('data-pin-receipt'), '1')
            self.assertEqual(reported.marks('pin-film'), [(sample.film_mark_id, 'film', (1, 0))])

            signed = client.post(href + '/issue', expected=201)
            self.assertEqual(signed.only('data-pin-basis-revision'), str(sample.revision))
            worksheet = {mark_id: point for mark_id, _, point in signed.marks('worksheet')}
            self.assertEqual(worksheet[sample.other_film_mark_id], PIN_GRID)
            self.assertEqual(worksheet[sample.film_mark_id], (1, 0))
            archived = client.get(signed.location)
            self.assertEqual(archived.only('data-pin-basis-revision'), str(sample.revision))

    def test_cross_job_and_unknown(self):
        with browser() as client:
            sample = seed(client)
            href = sample.href
            _claim(client, sample)
            other = client.post('/jobs', {
                'job_no': 'ELSE', 'paper_width': 8, 'paper_height': 8,
                'film_width': 4, 'film_height': 4, 'origin_x': 0, 'origin_y': 0,
            }, 303).location
            self.assertIn('没有该同位单', client.get(other + '/pin-orders/1', 404).html)
            cross = client.post(other + '/pin-orders/1/report',
                                {'x': 2, 'y': 0, 'basis_revision': 0}, 409)
            self.assertIn('另一工作单', cross.html)
            self.assertIn('没有该同位单', client.get(href + '/pin-orders/99', 404).html)
            self.assertIn('没有该实记', client.get(href + '/pin-receipts/99', 404).html)
            self.assertIn('无此工作单', client.get('/jobs/NOPE/pin-orders/1', 404).html)
            bad = client.post(href + '/pin-orders',
                              {'revision': 'x', 'paper_mark_id': '1', 'film_mark_id': '2'}, 400)
            self.assertIn('有效整数', bad.html)


class TestPinning(DatabaseCase):
    def _claimed(self):
        self.job(paper=(8, 8), film=(4, 4), origin=(2, 0))
        film_id = self.saved_pick('film', 1, 0)
        paper_id = self.saved_pick('paper', *PIN_GRID)
        with transaction(self.db):
            review(self.db, 'A', film_id)
            review(self.db, 'A', paper_id)
            shift = place(self.db, 'A', 'shift', 1, 0)
            order = claim_order(self.db, 'A', shift.action_id, paper_id, film_id)
        self.assertEqual(order.pin_point, PIN_GRID)
        return shift, order

    def test_db_protection_and_clamp(self):
        shift, order = self._claimed()
        with transaction(self.db):
            keeping = place(self.db, 'A', 'ccw')
            undo(self.db, 'A', keeping.action_id)
            with self.assertRaises(PinConflict):
                place(self.db, 'A', 'shift', 1, 0)
            with self.assertRaises(PinConflict):
                undo(self.db, 'A', shift.action_id)
            clamped_at = current_placement(self.db, 'A').revision
            clamp_order(self.db, 'A', order.pin_id, clamped_at)
            undo(self.db, 'A', shift.action_id)
            with self.assertRaises(PinConflict):
                report_pin(self.db, 'A', order.pin_id, PIN_GRID,
                           current_placement(self.db, 'A').revision)
            receipt = report_pin(self.db, 'A', order.pin_id, PIN_GRID, clamped_at)
        self.assertEqual(receipt.basis_revision, clamped_at)
        self.assertEqual(receipt.film_mark_id, order.film_mark_id)

    def test_db_issue_waits_for_report(self):
        shift, order = self._claimed()
        with self.assertRaisesRegex(ProofNotReady, '待报实'):
            issue(self.db, 'A')
        with transaction(self.db):
            report_pin(self.db, 'A', order.pin_id, PIN_GRID, shift.action_id)
        issued = issue(self.db, 'A')
        self.assertIsNotNone(issued.pin)
        self.assertEqual(issued.pin.pin_point, PIN_GRID)

    def test_reopen_lookup(self):
        shift, order = self._claimed()
        with transaction(self.db):
            receipt = report_pin(self.db, 'A', order.pin_id, PIN_GRID, shift.action_id)
        issued = issue(self.db, 'A')
        self.assertEqual(issued.pin, receipt)
        with closing(open_database(self.path)) as reopened:
            ledger = PinLedger(reopened)
            self.assertEqual(ledger.find_order_by_job('A'), order)
            self.assertEqual(ledger.get_receipt(receipt.receipt_id), receipt)
            self.assertEqual(lookup(reopened, 'A', issued.proof_id), issued)
