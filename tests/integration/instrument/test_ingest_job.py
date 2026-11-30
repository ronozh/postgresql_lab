"""Ingest jobs against PostgreSQL: create, run, status, and NOTIFY."""

import psycopg
import pytest
from sqlalchemy import func, select

from app.db.models import InstrumentSource
from app.instrument import repository
from app.instrument.errors import IngestJobNotFound, InputFileNotFound

pytestmark = pytest.mark.integration


def count_rows(engine, model) -> int:
    with engine.connect() as conn:
        return conn.execute(select(func.count()).select_from(model)).scalar_one()


@pytest.fixture
def listen(postgres_url):
    """A separate connection that LISTENs, as another worker process would."""
    # psycopg wants a plain postgresql:// URL, without SQLAlchemy's +psycopg.
    conn = psycopg.connect(postgres_url.replace("+psycopg", ""), autocommit=True)
    conn.execute("LISTEN ingest_job")
    yield lambda: [n.payload for n in conn.notifies(timeout=0.5)]
    conn.close()


def test_job_runs_to_succeeded(service, clean_engine, fixture_file):
    accepted = service.create_job(fixture_file("instrument/valid.jsonl"), "VENDOR_A")
    assert accepted.status == "queued"
    assert service.get_job(accepted.job_id).status == "queued"

    service.run_ingest_job(accepted.job_id)

    job = service.get_job(accepted.job_id)
    assert job.status == "succeeded"
    assert (job.rows_total, job.rows_processed, job.error) == (10, 10, None)
    assert count_rows(clean_engine, InstrumentSource) == 10


def test_duplicate_job_fails_with_clean_error_and_no_new_rows(
    service, clean_engine, fixture_file
):
    service.ingest_file(fixture_file("instrument/valid.jsonl"), "VENDOR_A")
    accepted = service.create_job(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    service.run_ingest_job(accepted.job_id)

    job = service.get_job(accepted.job_id)
    assert job.status == "failed"
    # The client-facing message, never the raw Postgres text.
    assert job.error == (
        "Instrument already exists for this source: source=VENDOR_A "
        "isin=AU0000ACGB01, AU0000ACGB02, AU0000ACGB03, AU0000ACGB04, AU0000ACGB05 "
        "and 5 more"
    )
    assert count_rows(clean_engine, InstrumentSource) == 10


def test_job_with_a_duplicate_inside_the_file_fails_and_inserts_nothing(
    service, clean_engine, fixture_file
):
    accepted = service.create_job(fixture_file("instrument/duplicates.jsonl"), "VENDOR_A")

    service.run_ingest_job(accepted.job_id)

    job = service.get_job(accepted.job_id)
    assert job.status == "failed"
    assert job.error == "Duplicate ISIN in file: AU0000ACGB01 on lines 1 and 3"
    assert count_rows(clean_engine, InstrumentSource) == 0


def test_missing_file_creates_no_job(service, clean_engine):
    with pytest.raises(InputFileNotFound):
        service.create_job("/data/nope.jsonl", "VENDOR_A")

    with clean_engine.connect() as conn:
        assert conn.exec_driver_sql("SELECT count(*) FROM ingest_job").scalar_one() == 0


def test_unknown_job_raises(service, clean_engine):
    with pytest.raises(IngestJobNotFound):
        service.get_job("8f0c1a52-2b8e-4d55-9a57-1c6f0c1e2d3a")


def test_every_status_change_is_notified_with_the_job_id(
    service, clean_engine, fixture_file, listen
):
    accepted = service.create_job(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    service.run_ingest_job(accepted.job_id)

    payloads = listen()
    # running, one per processed row (10), succeeded. The payload is only the
    # id: listeners re-read the row, the database is the truth.
    assert payloads == [str(accepted.job_id)] * 12


def test_notify_is_sent_on_commit_and_dropped_on_rollback(
    service, clean_engine, fixture_file, listen
):
    accepted = service.create_job(fixture_file("instrument/valid.jsonl"), "VENDOR_A")

    with clean_engine.connect() as conn:
        tx = conn.begin()
        repository.update_job(conn, accepted.job_id, status="running")
        tx.rollback()
    assert listen() == []

    with clean_engine.begin() as conn:
        repository.update_job(conn, accepted.job_id, status="running")
    assert listen() == [str(accepted.job_id)]
