"""Raw JSON snapshot writer and DuckDB incremental upsert storage engine."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from pipeline.connectors.base import compute_annual_salary_mid
from pipeline.models import DataQualityReport, RawJobRecord, compute_sha256, make_job_uid

logger = logging.getLogger(__name__)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS jobs (
    job_uid VARCHAR PRIMARY KEY,
    source VARCHAR NOT NULL,
    source_job_id VARCHAR,
    company VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    role_family VARCHAR NOT NULL,
    location VARCHAR NOT NULL,
    is_remote BOOLEAN NOT NULL DEFAULT FALSE,
    url VARCHAR NOT NULL,
    description VARCHAR NOT NULL,
    description_hash VARCHAR NOT NULL,
    salary_min DOUBLE,
    salary_max DOUBLE,
    salary_currency VARCHAR,
    salary_period VARCHAR,
    annual_salary_mid DOUBLE,
    contact_email VARCHAR,
    posted_at TIMESTAMPTZ,
    first_seen_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    days_open INTEGER NOT NULL DEFAULT 0,
    repost_count INTEGER NOT NULL DEFAULT 0,
    near_dup_similarity DOUBLE NOT NULL DEFAULT 0.0,
    near_dup_of VARCHAR,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    ghost_score INTEGER NOT NULL DEFAULT 0,
    risk_tier VARCHAR NOT NULL DEFAULT 'Low',
    experience_level VARCHAR NOT NULL DEFAULT 'Mid',
    min_years_exp INTEGER,
    preferred_years_exp INTEGER,
    exp_bucket VARCHAR NOT NULL DEFAULT 'Unspecified',
    exp_reason VARCHAR,
    degree_level VARCHAR,
    degree_reason VARCHAR,
    cohort_year VARCHAR,
    internship_eligibility VARCHAR,
    eligibility_reason VARCHAR,
    risk_reasons_json VARCHAR NOT NULL DEFAULT '[]',
    skills_json VARCHAR NOT NULL DEFAULT '[]',
    resume_fit_score INTEGER NOT NULL DEFAULT 0,
    matched_skills_json VARCHAR NOT NULL DEFAULT '[]',
    matched_core_skills_json VARCHAR NOT NULL DEFAULT '[]',
    matched_secondary_skills_json VARCHAR NOT NULL DEFAULT '[]',
    fit_reason VARCHAR NOT NULL DEFAULT '',
    is_support_noise BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS job_sightings (
    sighting_id VARCHAR PRIMARY KEY,
    job_uid VARCHAR NOT NULL,
    run_id VARCHAR NOT NULL,
    seen_at TIMESTAMPTZ NOT NULL,
    description_hash VARCHAR NOT NULL,
    title VARCHAR NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id VARCHAR PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL,
    finished_at TIMESTAMPTZ,
    mode VARCHAR NOT NULL,
    sources_run_json VARCHAR NOT NULL DEFAULT '[]',
    sources_skipped_json VARCHAR NOT NULL DEFAULT '[]',
    rows_fetched INTEGER NOT NULL DEFAULT 0,
    rows_filtered_out INTEGER NOT NULL DEFAULT 0,
    invalid_rows_dropped INTEGER NOT NULL DEFAULT 0,
    duplicates_merged INTEGER NOT NULL DEFAULT 0,
    new_jobs INTEGER NOT NULL DEFAULT 0,
    updated_jobs INTEGER NOT NULL DEFAULT 0,
    reposts_detected INTEGER NOT NULL DEFAULT 0,
    notes VARCHAR DEFAULT ''
);
"""


def _ensure_utc(dt: datetime | None, fallback: datetime) -> datetime:
    if dt is None:
        return fallback
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def save_raw_snapshot(
    raw_dir: Path,
    source_name: str,
    payload: list[dict[str, Any]],
    run_date: datetime | None = None,
) -> Path:
    """Persist raw JSON payload under data/raw/YYYY-MM-DD/<source>.json."""
    dt = run_date or datetime.now(timezone.utc)
    day_dir = raw_dir / dt.strftime("%Y-%m-%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    out_path = day_dir / f"{source_name}.json"
    out_path.write_text(json.dumps(payload, default=str, indent=2), encoding="utf-8")
    return out_path


class JobStore:
    """DuckDB-backed store supporting incremental upserts and repost detection."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = duckdb.connect(str(self.db_path))
        self.conn.execute(SCHEMA_SQL)
        # Lightweight forward migrations for pre-existing DuckDB files
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS experience_level VARCHAR DEFAULT 'Mid'"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS min_years_exp INTEGER"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS preferred_years_exp INTEGER"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS exp_bucket VARCHAR DEFAULT 'Unspecified'"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS exp_reason VARCHAR"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS degree_level VARCHAR"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS degree_reason VARCHAR"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS cohort_year VARCHAR"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS internship_eligibility VARCHAR"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS eligibility_reason VARCHAR"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS resume_fit_score INTEGER DEFAULT 0"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS matched_skills_json VARCHAR DEFAULT '[]'"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS matched_core_skills_json VARCHAR DEFAULT '[]'"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS matched_secondary_skills_json VARCHAR DEFAULT '[]'"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS fit_reason VARCHAR DEFAULT ''"
        )
        self.conn.execute(
            "ALTER TABLE jobs ADD COLUMN IF NOT EXISTS is_support_noise BOOLEAN DEFAULT FALSE"
        )

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "JobStore":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    def _existing_by_uid(self) -> dict[str, dict[str, Any]]:
        rows = self.conn.execute(
            """
            SELECT job_uid, company, description_hash, first_seen_at, posted_at,
                   repost_count, is_active
            FROM jobs
            """
        ).fetchall()
        cols = [
            "job_uid",
            "company",
            "description_hash",
            "first_seen_at",
            "posted_at",
            "repost_count",
            "is_active",
        ]
        return {row[0]: dict(zip(cols, row)) for row in rows}

    @staticmethod
    def _source_priority(source: str) -> int:
        """Higher priority wins when deduplicating identical cross-source reposts (direct ATS > aggregators)."""
        direct = {
            "greenhouse": 3,
            "ashby": 3,
            "lever": 3,
            "smartrecruiters": 3,
            "workable": 3,
            "pinpoint": 3,
            "usajobs": 3,
        }
        return direct.get(source.strip().lower(), 1)

    @staticmethod
    def _norm_title_key(title: str) -> str:
        import re
        t = re.sub(r"[^a-z0-9\s]", " ", (title or "").strip().lower())
        return re.sub(r"\s+", " ", t).strip()

    def deduplicate_batch(
        self,
        records: list[tuple[RawJobRecord, str]],
    ) -> tuple[list[tuple[RawJobRecord, str, str]], int]:
        """Deduplicate records within the current run by job_uid AND cross-source (company, norm_title, desc_hash).

        Same-source distinct job_ids with identical descriptions are preserved so repost detection flags them.
        Cross-source duplicates merge in favor of richer data and direct ATS sources over aggregators.
        """
        seen: dict[str, tuple[RawJobRecord, str, str]] = {}
        cross_key_to_uid: dict[tuple[str, str, str], str] = {}
        duplicates = 0

        def _richness(rec: RawJobRecord) -> tuple[int, int]:
            return (
                len(rec.description) + (150 if rec.salary_min else 0) + (50 if rec.posted_at else 0),
                self._source_priority(rec.source),
            )

        for rec, role_family in records:
            uid = make_job_uid(rec.source, rec.source_job_id, rec.url)
            if uid in seen:
                duplicates += 1
                prev_rec, _, _ = seen[uid]
                if _richness(rec) > _richness(prev_rec):
                    seen[uid] = (rec, role_family, uid)
                continue

            desc_hash = compute_sha256(rec.description)
            co_norm = rec.company.strip().lower()
            title_norm = self._norm_title_key(rec.title)
            cross_key = (co_norm, title_norm, desc_hash) if rec.description.strip() else None

            if cross_key and cross_key in cross_key_to_uid:
                existing_uid = cross_key_to_uid[cross_key]
                prev_rec, prev_role, _ = seen[existing_uid]
                # Only merge cross-source reposts; keep same-source duplicates for repost tracking.
                if prev_rec.source.strip().lower() != rec.source.strip().lower():
                    duplicates += 1
                    if _richness(rec) > _richness(prev_rec):
                        del seen[existing_uid]
                        seen[uid] = (rec, role_family, uid)
                        cross_key_to_uid[cross_key] = uid
                    continue

            seen[uid] = (rec, role_family, uid)
            if cross_key and cross_key not in cross_key_to_uid:
                cross_key_to_uid[cross_key] = uid
        return list(seen.values()), duplicates

    def upsert_jobs(
        self,
        records: list[tuple[RawJobRecord, str]],
        run_id: str,
        now: datetime | None = None,
        mark_absent_inactive: bool = False,
    ) -> dict[str, int]:
        """Incrementally upsert validated jobs and detect exact hash reposts."""
        ref_now = _ensure_utc(now, datetime.now(timezone.utc))
        deduped, batch_dups = self.deduplicate_batch(records)
        existing = self._existing_by_uid()

        # Index historical (normalized_company, description_hash) -> set of job_uids
        company_hash_uids: dict[tuple[str, str], set[str]] = {}
        for uid, row in existing.items():
            key = (row["company"].strip().lower(), row["description_hash"])
            company_hash_uids.setdefault(key, set()).add(uid)

        new_jobs = 0
        updated_jobs = 0
        reposts_detected = 0
        seen_uids: set[str] = set()

        for rec, role_family, uid in deduped:
            seen_uids.add(uid)
            desc_hash = compute_sha256(rec.description)
            co_key = (rec.company.strip().lower(), desc_hash)
            posted_at = _ensure_utc(rec.posted_at, ref_now) if rec.posted_at else None
            annual_mid = compute_annual_salary_mid(
                rec.salary_min, rec.salary_max, rec.salary_period
            )

            if uid in existing:
                prev = existing[uid]
                first_seen = _ensure_utc(prev["first_seen_at"], ref_now)
                eff_posted = posted_at or (
                    _ensure_utc(prev["posted_at"], first_seen) if prev["posted_at"] else None
                )
                repost_count = int(prev["repost_count"] or 0)
                # Reactivated posting counts as a repost
                if not prev["is_active"]:
                    repost_count += 1
                    reposts_detected += 1
                # Different job_uid sharing identical description hash at same company
                other_uids = company_hash_uids.get(co_key, set()) - {uid}
                if other_uids and repost_count == 0:
                    repost_count = len(other_uids)
                    reposts_detected += 1
                anchor = eff_posted or first_seen
                days_open = max(0, (ref_now - anchor).days)

                self.conn.execute(
                    """
                    UPDATE jobs SET
                        company = ?, title = ?, role_family = ?, location = ?,
                        is_remote = ?, url = ?, description = ?, description_hash = ?,
                        salary_min = COALESCE(?, salary_min),
                        salary_max = COALESCE(?, salary_max),
                        salary_currency = COALESCE(?, salary_currency),
                        salary_period = COALESCE(?, salary_period),
                        annual_salary_mid = COALESCE(?, annual_salary_mid),
                        contact_email = COALESCE(?, contact_email),
                        posted_at = COALESCE(?, posted_at),
                        last_seen_at = ?, days_open = ?, repost_count = ?, is_active = TRUE
                    WHERE job_uid = ?
                    """,
                    [
                        rec.company,
                        rec.title,
                        role_family,
                        rec.location,
                        rec.is_remote,
                        rec.url,
                        rec.description,
                        desc_hash,
                        rec.salary_min,
                        rec.salary_max,
                        rec.salary_currency,
                        rec.salary_period,
                        annual_mid,
                        rec.contact_email,
                        eff_posted,
                        ref_now,
                        days_open,
                        repost_count,
                        uid,
                    ],
                )
                updated_jobs += 1
            else:
                other_uids = company_hash_uids.get(co_key, set()) - {uid}
                repost_count = len(other_uids)
                if repost_count > 0:
                    reposts_detected += 1
                first_seen = posted_at or ref_now
                anchor = posted_at or first_seen
                days_open = max(0, (ref_now - anchor).days)

                self.conn.execute(
                    """
                    INSERT INTO jobs (
                        job_uid, source, source_job_id, company, title, role_family,
                        location, is_remote, url, description, description_hash,
                        salary_min, salary_max, salary_currency, salary_period,
                        annual_salary_mid, contact_email, posted_at, first_seen_at,
                        last_seen_at, days_open, repost_count, is_active
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE)
                    """,
                    [
                        uid,
                        rec.source,
                        rec.source_job_id,
                        rec.company,
                        rec.title,
                        role_family,
                        rec.location,
                        rec.is_remote,
                        rec.url,
                        rec.description,
                        desc_hash,
                        rec.salary_min,
                        rec.salary_max,
                        rec.salary_currency,
                        rec.salary_period,
                        annual_mid,
                        rec.contact_email,
                        posted_at,
                        first_seen,
                        ref_now,
                        days_open,
                        repost_count,
                    ],
                )
                new_jobs += 1
                company_hash_uids.setdefault(co_key, set()).add(uid)

            sighting_id = f"{run_id}:{uid}"
            self.conn.execute(
                """
                INSERT OR REPLACE INTO job_sightings (
                    sighting_id, job_uid, run_id, seen_at, description_hash, title
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [sighting_id, uid, run_id, ref_now, desc_hash, rec.title],
            )

        if mark_absent_inactive and seen_uids:
            placeholders = ", ".join("?" for _ in seen_uids)
            self.conn.execute(
                f"UPDATE jobs SET is_active = FALSE WHERE job_uid NOT IN ({placeholders})",
                list(seen_uids),
            )

        return {
            "duplicates_merged": batch_dups,
            "new_jobs": new_jobs,
            "updated_jobs": updated_jobs,
            "reposts_detected": reposts_detected,
        }

    def fetch_all_jobs(self, active_only: bool = True) -> list[dict[str, Any]]:
        """Load jobs from DuckDB as list of dicts."""
        where = "WHERE is_active = TRUE" if active_only else ""
        cursor = self.conn.execute(f"SELECT * FROM jobs {where} ORDER BY ghost_score DESC, days_open DESC")
        cols = [desc[0] for desc in cursor.description]
        results: list[dict[str, Any]] = []
        for row in cursor.fetchall():
            item = dict(zip(cols, row))
            item["risk_reasons"] = json.loads(item.pop("risk_reasons_json", "[]") or "[]")
            item["skills"] = json.loads(item.pop("skills_json", "[]") or "[]")
            item["matched_skills"] = json.loads(item.pop("matched_skills_json", "[]") or "[]")
            item["matched_core_skills"] = json.loads(item.pop("matched_core_skills_json", "[]") or "[]")
            item["matched_secondary_skills"] = json.loads(item.pop("matched_secondary_skills_json", "[]") or "[]")
            results.append(item)
        return results

    def update_enrichments(self, jobs: list[dict[str, Any]]) -> None:
        """Persist computed ghost scores, tiers, experience levels, reasons, extracted skills, and resume fit."""
        for job in jobs:
            self.conn.execute(
                """
                UPDATE jobs SET
                    ghost_score = ?,
                    risk_tier = ?,
                    experience_level = ?,
                    min_years_exp = ?,
                    preferred_years_exp = ?,
                    exp_bucket = ?,
                    exp_reason = ?,
                    degree_level = ?,
                    degree_reason = ?,
                    cohort_year = ?,
                    internship_eligibility = ?,
                    eligibility_reason = ?,
                    risk_reasons_json = ?,
                    near_dup_similarity = ?,
                    near_dup_of = ?,
                    skills_json = ?,
                    resume_fit_score = ?,
                    matched_skills_json = ?,
                    matched_core_skills_json = ?,
                    matched_secondary_skills_json = ?,
                    fit_reason = ?,
                    is_support_noise = ?
                WHERE job_uid = ?
                """,
                [
                    int(job["ghost_score"]),
                    job["risk_tier"],
                    job.get("experience_level", "Mid"),
                    job.get("min_years_exp"),
                    job.get("preferred_years_exp"),
                    job.get("exp_bucket", "Unspecified"),
                    job.get("exp_reason"),
                    job.get("degree_level"),
                    job.get("degree_reason"),
                    job.get("cohort_year"),
                    job.get("internship_eligibility"),
                    job.get("eligibility_reason"),
                    json.dumps(job.get("risk_reasons", [])),
                    float(job.get("near_dup_similarity", 0.0)),
                    job.get("near_dup_of"),
                    json.dumps(job.get("skills", [])),
                    int(job.get("resume_fit_score", 0)),
                    json.dumps(job.get("matched_skills", [])),
                    json.dumps(job.get("matched_core_skills", [])),
                    json.dumps(job.get("matched_secondary_skills", [])),
                    str(job.get("fit_reason") or ""),
                    bool(job.get("is_support_noise", False)),
                    job["job_uid"],
                ],
            )

    def record_pipeline_run(self, report: DataQualityReport) -> None:
        """Insert or update a data quality audit record."""
        self.conn.execute(
            """
            INSERT OR REPLACE INTO pipeline_runs (
                run_id, started_at, finished_at, mode,
                sources_run_json, sources_skipped_json,
                rows_fetched, rows_filtered_out, invalid_rows_dropped,
                duplicates_merged, new_jobs, updated_jobs, reposts_detected, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                report.run_id,
                report.started_at,
                report.finished_at,
                report.mode,
                json.dumps(report.sources_run),
                json.dumps(report.sources_skipped),
                report.rows_fetched,
                report.rows_filtered_out,
                report.invalid_rows_dropped,
                report.duplicates_merged,
                report.new_jobs,
                report.updated_jobs,
                report.reposts_detected,
                report.notes,
            ],
        )

    def fetch_recent_runs(self, limit: int = 10) -> list[dict[str, Any]]:
        cursor = self.conn.execute(
            "SELECT * FROM pipeline_runs ORDER BY started_at DESC LIMIT ?",
            [limit],
        )
        cols = [desc[0] for desc in cursor.description]
        runs: list[dict[str, Any]] = []
        for row in cursor.fetchall():
            item = dict(zip(cols, row))
            item["sources_run"] = json.loads(item.pop("sources_run_json", "[]") or "[]")
            item["sources_skipped"] = json.loads(item.pop("sources_skipped_json", "[]") or "[]")
            runs.append(item)
        return runs
