import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from jobs.calibration import CalibrationError, calibrate_media
from jobs.catalog import JobCatalog
from jobs.intake import JobOpenError, OpenedJob, open_job
from jobs.media import Point


@dataclass(frozen=True)
class SampleDefinition:
    sample_id: str
    job_no: str
    paper: Point
    film: Point
    origin: Point


def read_sample_definition(path: str | Path) -> SampleDefinition:
    try:
        record = json.loads(Path(path).read_text(encoding='utf-8'))
        sample_id, job_no = record['sample_id'], record['job_no']
        if not isinstance(sample_id, str) or not sample_id.strip() or not isinstance(job_no, str):
            raise ValueError('样例标识无效')
        media = calibrate_media(record['paper'], record['film'], record['origin']).media
    except (OSError, KeyError, TypeError, ValueError, CalibrationError) as error:
        raise JobOpenError('样例无法读取或介质规格无效。') from error
    return SampleDefinition(sample_id, job_no, (media.paper.width, media.paper.height),
                            (media.film.width, media.film.height), media.origin)


def load_sample(db: sqlite3.Connection, sample: SampleDefinition) -> OpenedJob:
    catalog = JobCatalog(db)
    existing = catalog.find_sample_job(sample.sample_id)
    if existing is not None:
        return OpenedJob(existing)
    opened = open_job(db, sample.job_no, sample.paper, sample.film, sample.origin)
    catalog.bind_sample(sample.sample_id, opened.job.job_no)
    return opened
