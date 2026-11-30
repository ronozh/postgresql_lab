"""End to end through S3: a vendor file in a MinIO bucket becomes stored rows."""

import pytest
from sqlalchemy import func, select

from app.db.models import InstrumentSource
from app.instrument.errors import InputObjectNotFound
from app.instrument.service import InstrumentService
from app.storage.s3 import S3FileSource

pytestmark = pytest.mark.integration


@pytest.fixture
def s3_service(clean_engine, s3_client, s3_bucket):
    return InstrumentService(clean_engine, S3FileSource(s3_client, s3_bucket))


def test_ingest_job_reads_its_file_from_s3(s3_service, clean_engine):
    accepted = s3_service.create_job("instrument/valid.jsonl", "VENDOR_A")

    s3_service.run_ingest_job(accepted.job_id)

    job = s3_service.get_job(accepted.job_id)
    assert (job.status, job.object_key, job.rows_processed) == (
        "succeeded", "instrument/valid.jsonl", 10,
    )
    with clean_engine.connect() as conn:
        assert conn.execute(select(func.count()).select_from(InstrumentSource)).scalar_one() == 10


def test_missing_object_in_the_bucket_creates_no_job(s3_service):
    with pytest.raises(InputObjectNotFound):
        s3_service.create_job("instrument/not-uploaded.jsonl", "VENDOR_A")
