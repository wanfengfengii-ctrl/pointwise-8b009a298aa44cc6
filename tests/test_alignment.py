from alignment.history import UnknownPlacement, current_placement, placement_at
from alignment.ledger import PlacementLedger
from alignment.moves import InvalidMove, place
from alignment.undo import UndoRejected, undo
from jobs.catalog import UnknownJob, transaction
from tests.support import DatabaseCase, Page


class TestAlignment(DatabaseCase):
    def test_rotate_translate(self):
        self.job()
        with transaction(self.db):
            first = place(self.db, 'A', 'ccw')
            second = place(self.db, 'A', 'shift', 10, 0)
        self.assertEqual(first.placement.transform.film_to_paper((1, 0)), (0, 1))
        self.assertEqual(second.placement.transform.film_to_paper((1, 0)), (10, 1))
        self.assertEqual(second.placement.transform.paper_to_film((10, 1)), (1, 0))
        self.assertEqual(second.placement.revision, second.action_id)

    def test_action_order(self):
        self.job('A')
        self.job('B')
        with transaction(self.db):
            place(self.db, 'A', 'shift', 3, 0)
            a = place(self.db, 'A', 'ccw')
            place(self.db, 'B', 'ccw')
            b = place(self.db, 'B', 'shift', 3, 0)
        self.assertEqual(a.placement.transform.film_to_paper((1, 0)), (0, 4))
        self.assertEqual(b.placement.transform.film_to_paper((1, 0)), (3, 1))
        with self.assertRaises(UnknownPlacement):
            placement_at(self.db, 'A', b.action_id)

    def test_undo_retains_later_paper_shift(self):
        self.job(origin=(12, 12))
        with transaction(self.db):
            rotation = place(self.db, 'A', 'ccw')
            shift = place(self.db, 'A', 'shift', 10, 0)
            current = undo(self.db, 'A', rotation.action_id)
        self.assertEqual(current.transform.film_to_paper((13, 12)), (23, 12))
        self.assertEqual(placement_at(self.db, 'A', rotation.action_id).transform.paper_to_film((12, 13)), (13, 12))
        self.assertEqual(placement_at(self.db, 'A', shift.action_id).transform.film_to_paper((13, 12)), (22, 13))
        self.assertEqual(placement_at(self.db, 'A', current.revision), current)

    def test_invalid_move(self):
        self.job()
        with transaction(self.db):
            start = place(self.db, 'A', 'cw')
        for args in [('shift', 1.5, 0), ('shift', True, 0), ('cw', 1, 0), ('turn-180',)]:
            with self.subTest(args=args):
                with self.assertRaises(InvalidMove), transaction(self.db):
                    place(self.db, 'A', *args)
        self.assertEqual(current_placement(self.db, 'A'), start.placement)
        self.assertEqual([event.event_id for event in PlacementLedger(self.db).read_events('A')], [start.action_id])

    def test_view_boundary(self):
        self.job(paper=(9, 8), film=(4, 3), origin=(1, 1))
        with transaction(self.db):
            place(self.db, 'A', 'cw')
            place(self.db, 'A', 'shift', 2, 1)
        page = self.page()
        self.assertEqual(page.grid.film_corners, ((2, 3), (2, 0), (4, 0), (4, 3)))
        self.assertEqual(Page(page.html).only('data-film-corners'), '2,3 2,0 4,0 4,3')

    def test_unknown_job(self):
        with self.assertRaisesRegex(UnknownJob, '无此工作单'):
            self.page('MISSING')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM pick_contexts').fetchone()[0], 0)

    def test_foreign_action(self):
        self.job('A')
        self.job('B')
        ledger = PlacementLedger(self.db)
        with transaction(self.db):
            a = place(self.db, 'A', 'shift', 1, 2)
            b = place(self.db, 'B', 'shift', 5, 0)
        before = ledger.read_events('A'), ledger.read_events('B')
        with self.assertRaisesRegex(UndoRejected, '另一工作单'), transaction(self.db):
            undo(self.db, 'A', b.action_id)
        self.assertEqual((ledger.read_events('A'), ledger.read_events('B')), before)
        self.assertEqual(current_placement(self.db, 'A'), a.placement)
        self.assertEqual(current_placement(self.db, 'B'), b.placement)

    def test_unknown_action(self):
        self.job()
        before = current_placement(self.db, 'A')
        with self.assertRaisesRegex(UndoRejected, '不存在'), transaction(self.db):
            undo(self.db, 'A', 867)
        self.assertEqual(PlacementLedger(self.db).read_events('A'), ())
        self.assertEqual(current_placement(self.db, 'A'), before)

    def test_already_undone(self):
        self.job()
        ledger = PlacementLedger(self.db)
        with transaction(self.db):
            action = place(self.db, 'A', 'shift', 2, 1)
            undone = undo(self.db, 'A', action.action_id)
        original = ledger.read_events('A')
        with self.assertRaisesRegex(UndoRejected, '已经撤销'), transaction(self.db):
            undo(self.db, 'A', action.action_id)
        self.assertEqual(ledger.read_events('A'), original)
        self.assertEqual(current_placement(self.db, 'A'), undone)
