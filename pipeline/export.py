"""Export DuckDB analytics and job rows into static dashboard/data.json (+ data.js for file://)."""

from __future__ import annotations

import json
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.filters import JobFilter
from pipeline.storage import JobStore
from scoring.skills import aggregate_skills_by_role


def _serialize_dt(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    return str(val)


def _compute_annual_salary_max(
    salary_min: float | None,
    salary_max: float | None,
    salary_period: str | None = "year",
) -> float | None:
    raw = salary_max if (salary_max is not None and salary_max > 0) else salary_min
    if raw is None or raw <= 0:
        return None
    period = (salary_period or "year").lower()
    if period == "hour":
        return round(float(raw) * 2080, 2)
    if period == "month":
        return round(float(raw) * 12, 2)
    return round(float(raw), 2)


def build_dashboard_payload(
    store: JobStore,
    job_filter: JobFilter,
    mode: str = "demo",
    top_skills_n: int = 15,
) -> dict[str, Any]:
    """Compute KPIs, skill demand matrix, risk breakdown, and serialized job rows."""
    raw_jobs = store.fetch_all_jobs(active_only=True)
    jobs_out: list[dict[str, Any]] = []
    salaries: list[float] = []
    fresh_low_risk = 0
    role_counts: dict[str, int] = {"DA": 0, "DE": 0, "DS": 0, "AE": 0, "CS": 0}
    tier_counts: dict[str, int] = {"Low": 0, "Moderate": 0, "Elevated": 0, "High": 0}
    source_counts: dict[str, int] = {}

    _INTERN_OR_GRAD_DEG_RE = re.compile(
        r"\b(?:ph\.?d\.?|doctorate|intern(?:ship)?|co-?op|masters[\s-]only|m\.?s\.?[\s-]only)\b",
        re.IGNORECASE,
    )
    _SALES_ENG_RE = re.compile(r"\b(?:sales|account)\s+engineer\b", re.IGNORECASE)

    for job in raw_jobs:
        role = job["role_family"]
        role_counts[role] = role_counts.get(role, 0) + 1
        tier = job.get("risk_tier", "Low")
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        src = job.get("source", "unknown")
        source_counts[src] = source_counts.get(src, 0) + 1

        score = int(job.get("ghost_score", 0))
        days_open = int(job.get("days_open", 0))
        if days_open < 14 and score <= 24:
            fresh_low_risk += 1

        sal_mid = job.get("annual_salary_mid")
        sal_max_ann = _compute_annual_salary_max(
            job.get("salary_min"), job.get("salary_max"), job.get("salary_period")
        )
        if sal_mid is not None and sal_mid > 0:
            salaries.append(float(sal_mid))

        loc_bucket = job_filter.match_location_bucket(
            job.get("location", ""), bool(job.get("is_remote", False))
        )
        exp_level = job.get("experience_level") or "Mid"
        is_priority = loc_bucket in {"San Antonio, TX", "Remote"}
        is_100k_plus = bool(sal_max_ann is not None and sal_max_ann >= 100_000)
        title_str = str(job.get("title") or "")
        desc_str = str(job.get("description") or "")
        is_intern_or_phd = bool(
            _INTERN_OR_GRAD_DEG_RE.search(title_str)
            or re.search(r"\b(?:ph\.?d\.?\s+(?:required|preferred|degree)|currently\s+enrolled\s+in\s+a\s+ph\.?d)\b", desc_str, re.IGNORECASE)
        )
        is_sales_eng = bool(_SALES_ENG_RE.search(title_str))
        jobs_out.append(
            {
                "job_uid": job["job_uid"],
                "source": src,
                "company": job["company"],
                "title": title_str,
                "role_family": role,
                "experience_level": exp_level,
                "is_intern_or_phd": is_intern_or_phd,
                "is_sales_eng": is_sales_eng,
                "is_100k_plus": is_100k_plus,
                "location": job["location"],
                "location_bucket": loc_bucket,
                "is_priority_location": is_priority,
                "is_remote": bool(job.get("is_remote", False)),
                "url": job["url"],
                "salary_min": job.get("salary_min"),
                "salary_max": job.get("salary_max"),
                "salary_currency": job.get("salary_currency") or "USD",
                "salary_period": job.get("salary_period") or "year",
                "annual_salary_mid": sal_mid,
                "annual_salary_max": sal_max_ann,
                "contact_email": job.get("contact_email"),
                "posted_at": _serialize_dt(job.get("posted_at")),
                "first_seen_at": _serialize_dt(job.get("first_seen_at")),
                "last_seen_at": _serialize_dt(job.get("last_seen_at")),
                "days_open": days_open,
                "repost_count": int(job.get("repost_count", 0)),
                "near_dup_similarity": float(job.get("near_dup_similarity", 0.0)),
                "ghost_score": score,
                "risk_tier": tier,
                "risk_reasons": job.get("risk_reasons", []),
                "skills": job.get("skills", []),
            }
        )

    total = len(jobs_out)
    avg_score = round(sum(j["ghost_score"] for j in jobs_out) / total, 1) if total else 0.0
    fresh_pct = round((fresh_low_risk / total) * 100, 1) if total else 0.0
    median_salary = round(statistics.median(salaries)) if salaries else None

    exp_counts: dict[str, int] = {"Entry / New Grad": 0, "Mid": 0, "Senior": 0}
    loc_counts: dict[str, int] = {
        "San Antonio, TX": 0,
        "Texas": 0,
        "Remote": 0,
        "US Relocation": 0,
        "Other": 0,
    }
    company_ages: dict[str, list[int]] = {}
    count_100k_plus = 0
    for j in jobs_out:
        exp_counts[j["experience_level"]] = exp_counts.get(j["experience_level"], 0) + 1
        loc_counts[j["location_bucket"]] = loc_counts.get(j["location_bucket"], 0) + 1
        if j.get("is_100k_plus"):
            count_100k_plus += 1
        co_key = j["company"].strip()
        company_ages.setdefault(co_key, []).append(int(j["days_open"]))

    company_stats: dict[str, dict[str, Any]] = {}
    for co_name, ages in company_ages.items():
        total_open = len(ages)
        stale_60 = sum(1 for a in ages if a >= 60)
        company_stats[co_name] = {
            "total_open": total_open,
            "median_age_days": round(statistics.median(ages)),
            "stale_60d_count": stale_60,
            "pct_stale_60d": round((stale_60 / total_open) * 100, 1) if total_open else 0.0,
        }

    # Rank Top 10 diverse (max 1 per company), excluding Senior/Staff/Principal/Lead/Director,
    # PhD/Internships, Sales Engineers, and risk > 35.
    # Priority: Entry/New Grad > Mid, $100k+ disclosed bonus, lowest ghost risk, freshest, location.
    loc_rank = {"San Antonio, TX": 0, "Remote": 1, "US Relocation": 2, "Texas": 3, "Other": 4}
    exp_rank = {"Entry / New Grad": 0, "Mid": 1, "Senior": 2}
    senior_guard_re = re.compile(
        r"\b(?:staff|principal|lead|director|senior|sr\.?|vp|head\s+of|manager)\b",
        re.IGNORECASE,
    )

    def _select_diverse_top(pool: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
        candidates = [
            j
            for j in pool
            if j["experience_level"] != "Senior"
            and not senior_guard_re.search(j["title"])
            and not j.get("is_intern_or_phd", False)
            and not j.get("is_sales_eng", False)
            and int(j.get("ghost_score", 100)) <= 35
        ]
        ordered = sorted(
            candidates,
            key=lambda j: (
                exp_rank.get(j["experience_level"], 2),
                0 if j.get("is_100k_plus") else 1,
                j["ghost_score"],
                j["days_open"],
                loc_rank.get(j["location_bucket"], 4),
            ),
        )
        picked: list[dict[str, Any]] = []
        seen_companies: set[str] = set()
        for job in ordered:
            co = job["company"].strip().lower()
            if co in seen_companies:
                continue
            seen_companies.add(co)
            picked.append(job)
            if len(picked) >= limit:
                break
        return picked

    top_picks = _select_diverse_top(jobs_out, limit=10)

    skills_matrix = aggregate_skills_by_role(
        jobs_out,
        top_n=top_skills_n,
        primary_roles=("DA", "DE", "DS"),
    )

    runs = store.fetch_recent_runs(limit=5)
    for r in runs:
        r["started_at"] = _serialize_dt(r.get("started_at"))
        r["finished_at"] = _serialize_dt(r.get("finished_at"))

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "kpis": {
            "total_active": total,
            "fresh_low_risk_count": fresh_low_risk,
            "fresh_low_risk_pct": fresh_pct,
            "avg_ghost_score": avg_score,
            "median_salary": median_salary,
            "disclosed_salary_count": len(salaries),
            "count_100k_plus": count_100k_plus,
        },
        "breakdowns": {
            "roles": role_counts,
            "risk_tiers": tier_counts,
            "sources": source_counts,
            "experience_levels": exp_counts,
            "locations": loc_counts,
        },
        "company_stats": company_stats,
        "top_picks": top_picks,
        "skills": skills_matrix,
        "jobs": jobs_out,
        "recent_runs": runs,
    }


def export_dashboard_data(
    payload: dict[str, Any],
    json_path: str | Path,
    js_path: str | Path | None = None,
) -> tuple[Path, Path | None]:
    """Write static dashboard/data.json and optional dashboard/data.js (for offline file://)."""
    jpath = Path(json_path)
    jpath.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2)
    jpath.write_text(serialized, encoding="utf-8")

    out_js: Path | None = None
    if js_path:
        out_js = Path(js_path)
        out_js.parent.mkdir(parents=True, exist_ok=True)
        out_js.write_text(f"window.GHOSTJOB_DATA = {serialized};\n", encoding="utf-8")

    return jpath, out_js
