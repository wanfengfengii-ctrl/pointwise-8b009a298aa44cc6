from contextlib import closing
from dataclasses import replace

from alignment.history import current_placement
from alignment.ledger import PlacementLedger
from alignment.moves import place
from alignment.undo import undo
from jobs.catalog import JobCatalog, open_database, transaction
from jobs.intake import JobOpenError
from jobs.sample import load_sample, read_sample_definition
from marks.register import MarkRegister
from marks.review import review
from proof.server import SAMPLE_PATH, initialize_workbench
from release.archive import lookup
from release.issue import issue
from tests.support import DatabaseCase


class TestIntake(DatabaseCase):
    def test_setup_repeat(self):
        definition = read_sample_definition(SAMPLE_PATH)
        with transaction(self.db):
            first = load_sample(self.db, definition)
            moved = place(self.db, first.job.job_no, 'shift', 3, -2)
        with transaction(self.db):
            reloaded = load_sample(self.db, replace(definition, job_no='OTHER', paper=(12, 12)))
            self.assertEqual(reloaded, first)
            self.assertEqual(JobCatalog(self.db).list_jobs(), (first.job,))
            self.assertEqual(current_placement(self.db, first.job.job_no), moved.placement)
        self.assertEqual(first.href, '/jobs/CLASSROOM')
        self.assertEqual(first.job.media.paper.width, 40)
        self.assertEqual(first.job.media.film.height, 32)

    def test_sample_preserves_user_edits(self):
        definition = read_sample_definition(SAMPLE_PATH)
        with transaction(self.db):
            job_no = load_sample(self.db, definition).job.job_no
            rotation = place(self.db, job_no, 'ccw')
            place(self.db, job_no, 'shift', 2, 0)
            undo(self.db, job_no, rotation.action_id)
        mark_id = self.saved_pick('film', 3, 1, job_no=job_no)
        with transaction(self.db):
            reviewed = review(self.db, job_no, mark_id)
        issued = issue(self.db, job_no)
        history = PlacementLedger(self.db).read_events(job_no)
        self.assertEqual(history[-1].target, rotation.action_id)
        initialize_workbench(self.path)
        with closing(open_database(self.path)) as reopened, transaction(reopened):
            self.assertEqual(load_sample(reopened, definition).job.job_no, job_no)
            self.assertEqual(PlacementLedger(reopened).read_events(job_no), history)
            self.assertEqual(MarkRegister(reopened).list_marks(job_no), (reviewed,))
            self.assertEqual(reviewed.status.value, 'reviewed')
            self.assertEqual(lookup(reopened, job_no, issued.proof_id), issued)

    def test_sample_collision_preserves_work(self):
        definition = read_sample_definition(SAMPLE_PATH)
        original = self.job(definition.job_no, paper=(20, 10))
        with self.assertRaises(JobOpenError) as rejected, transaction(self.db):
            load_sample(self.db, definition)
        self.assertTrue(rejected.exception.conflict)
        catalog = JobCatalog(self.db)
        self.assertEqual(catalog.list_jobs(), (original,))
        self.assertIsNone(catalog.find_sample_job(definition.sample_id))

    def test_invalid_grid(self):
        original = self.job()
        with self.assertRaisesRegex(JobOpenError, '正整数格'):
            self.job('ZERO', paper=(0, 8))
        self.assertEqual(JobCatalog(self.db).list_jobs(), (original,))

    def test_duplicate_job(self):
        original = self.job(paper=(12, 13))
        with self.assertRaises(JobOpenError) as rejected:
            self.job(paper=(20, 30))
        self.assertTrue(rejected.exception.conflict)
        self.assertEqual(JobCatalog(self.db).list_jobs(), (original,))

    def test_origin_bounds(self):
        for paper, film, origin in [((20, 20), (6, 8), (6, 1)),
                                    ((6, 8), (20, 20), (1, 8)),
                                    ((20, 20), (20, 20), (-1, 0))]:
            with self.subTest(paper=paper, film=film, origin=origin):
                with self.assertRaisesRegex(JobOpenError, '共同原点'):
                    self.job(paper=paper, film=film, origin=origin)
        self.assertEqual(JobCatalog(self.db).list_jobs(), ())
