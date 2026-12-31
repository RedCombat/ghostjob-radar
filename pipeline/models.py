"""Pydantic data models for raw, normalized, scored, and audited pipeline records."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

# Configurable role track ID driven by config/sources.yaml (e.g. DA, DE, DS, AE, CS, IT, PM).
RoleFamily = str
RiskTier = Literal["Low", "Moderate", "Elevated", "High"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def compute_sha256(text: str) -> str:
    """Compute a normalized SHA-256 hash suitable for exact repost detection."""
    normalized = re.sub(r"\s+", " ", (text or "").strip().lower())
    normalized = re.sub(r"[^a-z0-9\s]", "", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def make_job_uid(source: str, source_job_id: str | None, url: str) -> str:
    """Create a deterministic primary key for a posting inside a source."""
    key_material = f"{source.strip().lower()}::{(source_job_id or url).strip().lower()}"
    return hashlib.sha256(key_material.encode("utf-8")).hexdigest()[:24]


class RawJobRecord(BaseModel):
    """Schema-validated record emitted by any ingestion connector or seed generator."""

    source: str = Field(min_length=1)
    source_job_id: str | None = None
    company: str = Field(min_length=1)
    title: str = Field(min_length=1)
    location: str = Field(default="Unspecified")
    is_remote: bool = False
    url: str = Field(min_length=1)
    description: str = Field(default="")
    salary_min: float | None = Field(default=None, ge=0)
    salary_max: float | None = Field(default=None, ge=0)
    salary_currency: str | None = Field(default="USD")
    salary_period: Literal["year", "hour", "month"] | None = Field(default="year")
    contact_email: str | None = None
    posted_at: datetime | None = None
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    @field_validator("source", "company", "title", "location", "url", mode="before")
    @classmethod
    def strip_strings(cls, value: Any) -> str:
        if value is None:
            return ""
        return re.sub(r"\s+", " ", str(value)).strip()

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        if not (value.startswith("http://") or value.startswith("https://")):
            raise ValueError(f"Invalid job URL scheme: {value!r}")
        return value

    @field_validator("posted_at", mode="before")
    @classmethod
    def ensure_tz(cls, value: Any) -> datetime | None:
        if value is None or value == "":
            return None
        if isinstance(value, datetime):
            return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return value


class RiskReason(BaseModel):
    """Single itemized contributor to a job posting's Ghost & Scam Risk Score."""

    code: str
    category: Literal[
        "age",
        "repost",
        "compensation",
        "specificity",
        "experience",
        "domain",
    ]
    points: int = Field(ge=0)
    severity: Literal["low", "medium", "high"]
    explanation: str


class NormalizedJob(BaseModel):
    """Deduplicated, enriched job record persisted in DuckDB."""

    job_uid: str
    source: str
    source_job_id: str | None = None
    company: str
    title: str
    role_family: RoleFamily
    location: str
    is_remote: bool
    url: str
    description: str
    description_hash: str
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = "USD"
    salary_period: str | None = "year"
    annual_salary_mid: float | None = None
    contact_email: str | None = None
    posted_at: datetime | None = None
    first_seen_at: datetime
    last_seen_at: datetime
    days_open: int = Field(ge=0)
    repost_count: int = Field(default=0, ge=0)
    near_dup_similarity: float = Field(default=0.0, ge=0.0, le=1.0)
    near_dup_of: str | None = None
    is_active: bool = True
    ghost_score: int = Field(default=0, ge=0, le=100)
    risk_tier: RiskTier = "Low"
    risk_reasons: list[RiskReason] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)


class DataQualityReport(BaseModel):
    """Summary metrics recorded for every pipeline run."""

    run_id: str
    started_at: datetime
    finished_at: datetime | None = None
    mode: Literal["demo", "live"]
    sources_run: list[str] = Field(default_factory=list)
    sources_skipped: list[str] = Field(default_factory=list)
    rows_fetched: int = 0
    rows_filtered_out: int = 0
    invalid_rows_dropped: int = 0
    duplicates_merged: int = 0
    new_jobs: int = 0
    updated_jobs: int = 0
    reposts_detected: int = 0
    notes: str = ""
