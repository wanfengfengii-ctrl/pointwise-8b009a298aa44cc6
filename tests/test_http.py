import json
import unittest
from dataclasses import dataclass

from tests.support import Page, browser


@dataclass
class Handoff:
    href: str
    rotation: int
    old_film: Page
    old_paper: Page
    film_receipt: Page
    paper_receipt: Page
    live: Page
    signed: Page
    archived: Page


def _open_fields(job_no, *, origin=(0, 0)):
    return dict(job_no=job_no, paper_width=40, paper_height=40, film_width=32,
                film_height=32, origin_x=origin[0], origin_y=origin[1])


def _handoff(client, *, early=False, keep_rotation=False, origin=(0, 0)):
    if origin == (0, 0):
        opened = client.post('/sample', expected=303)
    else:
        opened = client.post('/jobs', _open_fields('ORIGIN', origin=origin), expected=303)
    href = opened.location
    rotation = int(client.post(href + '/place', {'kind': 'ccw'}, 201).only('data-action-id'))
    old_film, old_paper = client.get(href), client.get(href)
    film_form, paper_form = old_film.forms['film'], old_paper.forms['paper']
    point = origin[0], origin[1] + 1
    client.post(href + '/place', {'kind': 'shift', 'dx': 10, 'dy': 0}, 201)

    def submit():
        return (client.post(film_form.action, film_form.point(*point), 201),
                client.post(paper_form.action, paper_form.point(*point), 201))

    if early:
        film_receipt, paper_receipt = submit()
    if not keep_rotation:
        client.post(href + '/undo', {'action_id': rotation})
    if not early:
        film_receipt, paper_receipt = submit()
    for receipt in (film_receipt, paper_receipt):
        client.post(href + '/review', {'mark_id': receipt.only('data-pick-mark')})
    live = client.get(href)
    signed = client.post(href + '/issue', expected=201)
    archived = client.get(signed.location)
    return Handoff(href, rotation, old_film, old_paper, film_receipt, paper_receipt, live, signed, archived)


def _positions(rows):
    return [(medium, point) for _, medium, point in rows]


def _assert_handoff(test, flow, expected, *, receipt_expected=None):
    label = 'RETAINED_PAGE_ALIGNMENT'
    test.assertEqual(flow.old_film.only('data-placement-revision'), str(flow.rotation), label)
    test.assertEqual(flow.old_paper.only('data-placement-revision'), str(flow.rotation), label)
    film_id = int(flow.film_receipt.only('data-pick-mark'))
    paper_id = int(flow.paper_receipt.only('data-pick-mark'))
    test.assertNotEqual(film_id, paper_id, label)
    live = flow.live.marks('live')
    test.assertEqual(_positions(live), expected, label + ' 当前校样介质及纸面位置')
    test.assertEqual([row[0] for row in live], [film_id, paper_id], label)
    test.assertEqual(flow.live.values('data-status'), ['reviewed', 'reviewed'], label)
    test.assertEqual(flow.signed.marks('worksheet'), live, label + ' 签发修版单')
    test.assertEqual(flow.archived.marks('worksheet'), live, label + ' 原号查回')
    test.assertEqual(flow.signed.only('data-placement-revision'), flow.live.only('data-placement-revision'), label)
    test.assertEqual(flow.archived.only('data-film-corners'), flow.signed.only('data-film-corners'), label)
    test.assertEqual(flow.archived.only('data-proof-id'), flow.signed.only('data-proof-id'), label)
    receipts = flow.film_receipt.marks('pick') + flow.paper_receipt.marks('pick')
    test.assertEqual(_positions(receipts), expected if receipt_expected is None else receipt_expected, label + ' 取点回执')
    test.assertEqual(flow.film_receipt.only('data-source-revision'), str(flow.rotation), label)
    test.assertEqual(flow.paper_receipt.only('data-source-revision'), str(flow.rotation), label)
    return live


class TestHTTP(unittest.TestCase):
    def test_retained_page_issue(self):
        with browser() as client:
            flow = _handoff(client)
            _assert_handoff(self, flow, [('film', (11, 0)), ('paper', (0, 1))])
            film = flow.old_film.forms['film']
            paper = flow.old_paper.forms['paper']
            self.assertEqual((film.fields['purpose'], paper.fields['purpose']), ('film', 'paper'))
            self.assertNotEqual(film.fields['context'], paper.fields['context'])
            self.assertNotEqual(film.fields['context'], flow.old_paper.forms['film'].fields['context'])
            self.assertEqual(flow.live.only('data-film-corners'), '10,0 41,0 41,31 10,31')

    def test_before_undo(self):
        expected = [('film', (11, 0)), ('paper', (0, 1))]
        with browser() as client:
            early = _handoff(client, early=True)
            early_live = _assert_handoff(self, early, expected,
                                         receipt_expected=[('film', (10, 1)), ('paper', (0, 1))])
        with browser() as client:
            late = _handoff(client)
            late_live = _assert_handoff(self, late, expected)
        self.assertEqual(_positions(early_live), _positions(late_live))
        self.assertEqual(_positions(early.archived.marks('worksheet')), _positions(late.archived.marks('worksheet')))

    def test_with_rotation(self):
        with browser() as client:
            flow = _handoff(client, keep_rotation=True)
            _assert_handoff(self, flow, [('film', (10, 1)), ('paper', (0, 1))])

    def test_nonzero_origin_retained_page(self):
        with browser() as client:
            flow = _handoff(client, origin=(12, 12))
            _assert_handoff(self, flow, [('film', (23, 12)), ('paper', (12, 13))])

    def test_invalid_requests_leave_current_proof(self):
        with browser() as client:
            home = client.get('/')
            self.assertIn('开工作单', home.html)
            bad = client.post('/jobs', dict(_open_fields('ZERO'), paper_width=0), 400)
            self.assertIn('正整数格', bad.html)
            self.assertIn('无此工作单', client.get('/jobs/ZERO', 404).html)
            a = client.post('/jobs', _open_fields('A'), 303).location
            b = client.post('/jobs', _open_fields('B'), 303).location
            old_a = client.get(a)
            old_b = client.get(b)
            form = old_a.forms['paper']
            foreign = client.post(b + '/pick', form.point(1, 2), 400)
            outside = client.post(form.action, form.point(40, 0), 400)
            self.assertIn('另一工作单', foreign.html)
            self.assertIn('超出印纸范围', outside.html)
            self.assertIn('已登记', client.post('/jobs', _open_fields('A'), 409).html)
            for path, before in ((a, old_a), (b, old_b)):
                after = client.get(path)
                self.assertEqual(after.marks('live'), [])
                self.assertEqual(after.only('data-placement-revision'), before.only('data-placement-revision'))
                self.assertIn('已复核', client.post(path + '/issue', expected=409).html)
                self.assertIn('本单没有该样张', client.get(path + '/proofs/1', 404).html)

    def test_issued_page_stays_fixed_after_shift_and_sample_reload(self):
        with browser() as client:
            flow = _handoff(client)
            _assert_handoff(self, flow, [('film', (11, 0)), ('paper', (0, 1))])
            original = flow.archived.marks('worksheet')
            client.post(flow.href + '/place', {'kind': 'shift', 'dx': 4, 'dy': 0}, 201)
            self.assertEqual(client.post('/sample', expected=303).location, flow.href)
            current = client.get(flow.href)
            self.assertEqual(_positions(current.marks('live')), [('film', (15, 0)), ('paper', (0, 1))])
            retrieved = client.get(flow.href + '/lookup?proof_id=' + flow.signed.only('data-proof-id'))
            self.assertEqual(retrieved.marks('worksheet'), original)
            self.assertEqual(retrieved.only('data-film-corners'), flow.archived.only('data-film-corners'))
            self.assertNotEqual(current.only('data-placement-revision'), retrieved.only('data-placement-revision'))
            foreign = client.post('/jobs', _open_fields('OTHER'), 303).location
            self.assertIn('本单没有该样张', client.get(foreign + '/proofs/' + flow.signed.only('data-proof-id'), 404).html)


def demo():
    test = unittest.TestCase()
    expected = [('film', (11, 0)), ('paper', (0, 1))]
    with browser() as client:
        flow = _handoff(client)
        live = _assert_handoff(test, flow, expected)
        delivery = _positions(flow.archived.marks('worksheet'))
        print('POINTWISE_SCENARIO ' + json.dumps({
            'case_id': 'v8.retained_page_issue',
            'input': {'paper': [40, 40], 'film': [32, 32], 'origin': [0, 0],
                      'actions': ['ccw', 'shift(10,0)', 'undo(ccw)'],
                      'retained_page_picks': {'film': [0, 1], 'paper': [0, 1]}},
            'expected': expected,
            'actual': _positions(live),
            'downstream_expected': {'issue': expected, 'lookup': expected},
            'downstream_actual': {'issue': _positions(flow.signed.marks('worksheet')), 'lookup': delivery},
            'code_paths': ['proof/forms.py', 'proof/workbench.py', 'alignment/history.py', 'marks/intake.py',
                           'marks/projection.py', 'release/issue.py', 'release/worksheet.py', 'release/archive.py'],
            'oracle': '旋转页纸面 (0,1) 对应片上 (1,0)。撤掉旋转后只保留右移十格，所以片点为 (11,0)，纸点为 (0,1)。',
        }, ensure_ascii=False))
        client.post(flow.href + '/place', {'kind': 'shift', 'dx': 4, 'dy': 0}, 201)
        updated = _positions(client.get(flow.href).marks('live'))
        retrieved = _positions(client.get(flow.signed.location).marks('worksheet'))
        test.assertEqual(updated, [('film', (15, 0)), ('paper', (0, 1))])
        test.assertEqual(retrieved, expected)
        print(f'再右移四格，当前校样 {updated}。原样张 #{flow.signed.only("data-proof-id")} {retrieved}。')


if __name__ == '__main__':
    demo()
