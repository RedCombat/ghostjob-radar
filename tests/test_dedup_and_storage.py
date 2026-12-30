"""Unit tests for deduplication, DuckDB incremental upserts, repost detection, and DQ reports."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from pipeline.models import DataQualityReport, RawJobRecord, compute_sha256
from pipeline.quality import validate_raw_records
from pipeline.storage import JobStore


def _make_record(**overrides) -> RawJobRecord:
    base = {
        "source": "greenhouse",
        "source_job_id": "1001",
        "company": "Alamo Analytics",
        "title": "Data Engineer",
        "location": "San Antonio, TX",
        "is_remote": False,
        "url": "https://boards.greenhouse.io/alamo/jobs/1001",
        "description": (
            "Build scalable SQL and Python ETL pipelines using dbt, Airflow, and Snowflake on AWS. "
            "Partner with stakeholders on dimensional data modeling and automated data quality checks."
        ),
        "salary_min": 120000.0,
        "salary_max": 145000.0,
        "salary_currency": "USD",
        "salary_period": "year",
        "posted_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
    }
    base.update(overrides)
    return RawJobRecord(**base)


def test_compute_sha256_normalizes_whitespace_and_punctuation():
    a = compute_sha256("We need SQL, Python & dbt!")
    b = compute_sha256("  we   need sql python  dbt   ")
    assert a == b


def test_validate_raw_records_drops_invalid_and_swaps_reversed_salary():
    raw_items = [
        {
            "source": "remotive",
            "company": "Valid Co",
            "title": "Data Analyst",
            "url": "https://example.com/jobs/1",
            "salary_min": 110000,
            "salary_max": 90000,
        },
        {
            "source": "remotive",
            "company": "Bad URL Co",
            "title": "Data Analyst",
            "url": "ftp://invalid-scheme.example/1",
        },
        {
            "source": "remotive",
            "company": "",
            "title": "Missing Company",
            "url": "https://example.com/jobs/3",
        },
    ]
    valid, dropped = validate_raw_records(raw_items, "remotive")
    assert len(valid) == 1
    assert dropped == 2
    assert valid[0].salary_min == 90000
    assert valid[0].salary_max == 110000


def test_deduplicate_batch_prefers_richer_record():
    r_thin = _make_record(description="Short desc", salary_min=None, salary_max=None)
    r_rich = _make_record(
        description="Much longer description with Python, SQL, dbt, Airflow, and Snowflake details.",
        salary_min=130000,
        salary_max=150000,
    )
    with JobStore(":memory:") as store:
        deduped, dups = store.deduplicate_batch([(r_thin, "DE"), (r_rich, "DE")])
        assert dups == 1
        assert len(deduped) == 1
        assert deduped[0][0].salary_min == 130000


def test_incremental_upsert_updates_days_open_and_detects_exact_repost():
    t0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=35)
    job1 = _make_record(source_job_id="job-1", posted_at=t0)
    # Same company + identical description hash under a brand-new job_id
    job2 = _make_record(
        source_job_id="job-2",
        url="https://boards.greenhouse.io/alamo/jobs/job-2",
        posted_at=t1,
    )

    with JobStore(":memory:") as store:
        stats1 = store.upsert_jobs([(job1, "DE")], run_id="run-1", now=t0)
        assert stats1["new_jobs"] == 1
        assert stats1["reposts_detected"] == 0

        stats2 = store.upsert_jobs([(job1, "DE"), (job2, "DE")], run_id="run-2", now=t1)
        assert stats2["updated_jobs"] == 1
        assert stats2["new_jobs"] == 1
        assert stats2["reposts_detected"] == 1

        stored = {j["source_job_id"]: j for j in store.fetch_all_jobs()}
        assert stored["job-1"]["days_open"] == 35
        assert stored["job-2"]["repost_count"] == 1


def test_reactivated_inactive_job_increments_repost_count():
    t0 = datetime(2026, 11, 1, tzinfo=timezone.utc)
    t1 = t0 + timedelta(days=10)
    t2 = t0 + timedelta(days=25)
    job_a = _make_record(source_job_id="a")
    job_b = _make_record(
        source_job_id="b",
        url="https://boards.greenhouse.io/alamo/jobs/b",
        description="Completely different analytics engineer role focused on Looker and SQL.",
    )

    with JobStore(":memory:") as store:
        store.upsert_jobs([(job_a, "DE")], run_id="r1", now=t0)
        # Run 2 omits job_a with mark_absent_inactive=True
        store.upsert_jobs([(job_b, "AE")], run_id="r2", now=t1, mark_absent_inactive=True)
        assert len(store.fetch_all_jobs(active_only=True)) == 1

        # Run 3 brings job_a back -> flagged as repost
        stats = store.upsert_jobs([(job_a, "DE"), (job_b, "AE")], run_id="r3", now=t2)
        assert stats["reposts_detected"] == 1
        stored = {j["source_job_id"]: j for j in store.fetch_all_jobs()}
        assert stored["a"]["repost_count"] == 1


def test_record_and_fetch_pipeline_run():
    now = datetime.now(timezone.utc)
    report = DataQualityReport(
        run_id="demo-test-1",
        started_at=now,
        finished_at=now,
        mode="demo",
        sources_run=["demo_seed"],
        rows_fetched=25,
        invalid_rows_dropped=1,
        duplicates_merged=2,
        new_jobs=20,
        updated_jobs=2,
        reposts_detected=3,
    )
    with JobStore(":memory:") as store:
        store.record_pipeline_run(report)
        runs = store.fetch_recent_runs()
        assert len(runs) == 1
        assert runs[0]["run_id"] == "demo-test-1"
        assert runs[0]["duplicates_merged"] == 2
