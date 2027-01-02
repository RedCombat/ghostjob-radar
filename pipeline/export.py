"""Export DuckDB analytics and job rows into static dashboard/data.json (+ data.js for file://)."""

from __future__ import annotations

import json
import re
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pipeline.filters import (
    EXP_BUCKET_FIRST_JOB,
    EXP_BUCKET_JUNIOR,
    EXP_BUCKET_MID,
    EXP_BUCKET_SENIOR,
    EXP_BUCKET_UNSPECIFIED,
    INTERN_ELIG_GRAD_ONLY,
    INTERN_ELIG_RECENT_GRAD_OK,
    INTERN_ELIG_REQUIRES_ENROLLMENT,
    INTERN_ELIG_UNCLEAR,
    JobFilter,
    classify_degree_level,
    classify_internship_eligibility,
    classify_work_mode,
    extract_experience_info,
    is_internship_posting,
)
from pipeline.geo import USGeocoder, export_us_cities_js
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
    geocoder: USGeocoder | None = None,
) -> dict[str, Any]:
    """Compute KPIs, skill demand matrix, risk breakdown, geocoded job rows, and config tracks."""
    geo = geocoder or USGeocoder()
    raw_jobs = store.fetch_all_jobs(active_only=True)
    jobs_out: list[dict[str, Any]] = []
    salaries: list[float] = []
    fresh_low_risk = 0
    role_counts: dict[str, int] = {t["id"]: 0 for t in job_filter.tracks}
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

        loc_str = job.get("location", "")
        is_remote_flag = bool(job.get("is_remote", False))
        work_mode = classify_work_mode(loc_str, is_remote_flag)
        lat, lon, city_label, geo_points = geo.geocode_location(loc_str)

        exp_level = job.get("experience_level") or "Mid"
        exp_bucket = job.get("exp_bucket")
        min_years_exp = job.get("min_years_exp")
        preferred_years_exp = job.get("preferred_years_exp")
        exp_reason = job.get("exp_reason")
        cohort_year = job.get("cohort_year")
        if not exp_bucket:
            inferred = extract_experience_info(str(job.get("title") or ""), str(job.get("description") or ""))
            exp_bucket = inferred["exp_bucket"]
            if min_years_exp is None:
                min_years_exp = inferred["min_years_exp"]
            if preferred_years_exp is None:
                preferred_years_exp = inferred["preferred_years_exp"]
            if not exp_reason:
                exp_reason = inferred["exp_reason"]
            if not cohort_year:
                cohort_year = inferred["cohort_year"]
            exp_level = inferred["experience_level"]
        has_disclosed_salary = bool(
            (sal_max_ann is not None and sal_max_ann > 0)
            or (sal_mid is not None and float(sal_mid) > 0)
        )
        title_str = str(job.get("title") or "")
        desc_str = str(job.get("description") or "")
        is_internship = is_internship_posting(title_str)
        internship_eligibility = job.get("internship_eligibility")
        eligibility_reason = job.get("eligibility_reason")
        if is_internship and not internship_eligibility:
            elig = classify_internship_eligibility(title_str, desc_str)
            internship_eligibility = elig["internship_eligibility"]
            eligibility_reason = elig["eligibility_reason"]
        degree_level = job.get("degree_level")
        degree_reason = job.get("degree_reason")
        if degree_level is None and degree_reason is None:
            deg_info = classify_degree_level(title_str, desc_str)
            degree_level = deg_info["degree_level"]
            degree_reason = deg_info["degree_reason"]
        is_grad_degree_only = bool(degree_level)
        is_intern_or_phd = bool(
            _INTERN_OR_GRAD_DEG_RE.search(title_str)
            or is_internship
            or is_grad_degree_only
            or re.search(
                r"\b(?:ph\.?d\.?\s+(?:required|preferred|degree)|currently\s+enrolled\s+in\s+a\s+ph\.?d)\b",
                desc_str,
                re.IGNORECASE,
            )
        )
        is_sales_eng = bool(_SALES_ENG_RE.search(title_str))
        row_obj: dict[str, Any] = {
            "job_uid": job["job_uid"],
            "source": src,
            "company": job["company"],
            "title": title_str,
            "role_family": role,
            "experience_level": exp_level,
            "min_years_exp": min_years_exp,
            "preferred_years_exp": preferred_years_exp,
            "exp_bucket": exp_bucket,
            "exp_reason": exp_reason,
            "degree_level": degree_level,
            "degree_reason": degree_reason,
            "is_grad_degree_only": is_grad_degree_only,
            "cohort_year": cohort_year,
            "is_internship": is_internship,
            "internship_eligibility": internship_eligibility,
            "eligibility_reason": eligibility_reason,
            "is_intern_or_phd": is_intern_or_phd,
            "is_sales_eng": is_sales_eng,
            "has_disclosed_salary": has_disclosed_salary,
            "location": loc_str,
            "work_mode": work_mode,
            "is_remote": is_remote_flag or work_mode == "Remote",
            "lat": lat,
            "lon": lon,
            "city_label": city_label,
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
            "resume_fit_score": int(job.get("resume_fit_score", 0)),
            "matched_skills": job.get("matched_skills", []),
            "matched_core_skills": job.get("matched_core_skills", []),
            "matched_secondary_skills": job.get("matched_secondary_skills", []),
            "fit_reason": str(job.get("fit_reason") or ""),
            "is_support_noise": bool(job.get("is_support_noise", False)),
        }
        if geo_points:
            row_obj["geo_points"] = geo_points
        jobs_out.append(row_obj)

    total = len(jobs_out)
    avg_score = round(sum(j["ghost_score"] for j in jobs_out) / total, 1) if total else 0.0
    fresh_pct = round((fresh_low_risk / total) * 100, 1) if total else 0.0
    median_salary = round(statistics.median(salaries)) if salaries else None

    exp_counts: dict[str, int] = {"Entry / New Grad": 0, "Mid": 0, "Senior": 0}
    exp_bucket_counts: dict[str, int] = {
        EXP_BUCKET_FIRST_JOB: 0,
        EXP_BUCKET_JUNIOR: 0,
        EXP_BUCKET_MID: 0,
        EXP_BUCKET_SENIOR: 0,
        EXP_BUCKET_UNSPECIFIED: 0,
    }
    internship_elig_counts: dict[str, int] = {
        INTERN_ELIG_RECENT_GRAD_OK: 0,
        INTERN_ELIG_UNCLEAR: 0,
        INTERN_ELIG_REQUIRES_ENROLLMENT: 0,
        INTERN_ELIG_GRAD_ONLY: 0,
    }
    work_mode_counts: dict[str, int] = {"Remote": 0, "Hybrid": 0, "On-site": 0}
    geocoded_count = 0
    company_ages: dict[str, list[int]] = {}
    track_exp_matrix: dict[str, dict[str, int]] = {}
    for t in job_filter.tracks:
        track_exp_matrix[t["id"]] = {
            EXP_BUCKET_FIRST_JOB: 0,
            EXP_BUCKET_JUNIOR: 0,
            EXP_BUCKET_MID: 0,
            EXP_BUCKET_SENIOR: 0,
            EXP_BUCKET_UNSPECIFIED: 0,
            "entry_friendly": 0,
            "total": 0,
        }
    for j in jobs_out:
        exp_counts[j["experience_level"]] = exp_counts.get(j["experience_level"], 0) + 1
        eb = j.get("exp_bucket") or EXP_BUCKET_UNSPECIFIED
        exp_bucket_counts[eb] = exp_bucket_counts.get(eb, 0) + 1
        rf = j["role_family"]
        row_m = track_exp_matrix.setdefault(
            rf,
            {
                EXP_BUCKET_FIRST_JOB: 0,
                EXP_BUCKET_JUNIOR: 0,
                EXP_BUCKET_MID: 0,
                EXP_BUCKET_SENIOR: 0,
                EXP_BUCKET_UNSPECIFIED: 0,
                "entry_friendly": 0,
                "total": 0,
            },
        )
        row_m[eb] = row_m.get(eb, 0) + 1
        row_m["total"] += 1
        if eb in (EXP_BUCKET_FIRST_JOB, EXP_BUCKET_JUNIOR):
            row_m["entry_friendly"] += 1
        ie = j.get("internship_eligibility")
        if ie:
            internship_elig_counts[ie] = internship_elig_counts.get(ie, 0) + 1
        wm = j["work_mode"]
        work_mode_counts[wm] = work_mode_counts.get(wm, 0) + 1
        if j.get("lat") is not None and j.get("lon") is not None:
            geocoded_count += 1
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

    # Rank Top 10 diverse (max 1 per company), defaulting to Best Resume Match (0–1 yr, Low Ghost Risk <= 35),
    # excluding Senior/Staff/Principal/Lead/Director, Mid (3+ yr), PhD/Internships, Sales Engineers, and Tier-1 Support noise.
    senior_guard_re = re.compile(
        r"\b(?:staff|principal|lead|director|senior|sr\.?|vp|head\s+of|manager)\b",
        re.IGNORECASE,
    )

    def _select_diverse_top(pool: list[dict[str, Any]], limit: int = 10) -> list[dict[str, Any]]:
        candidates = [
            j
            for j in pool
            if j.get("exp_bucket") == EXP_BUCKET_FIRST_JOB
            and j["experience_level"] != "Senior"
            and (j.get("min_years_exp") is None or int(j["min_years_exp"]) < 3)
            and not senior_guard_re.search(j["title"])
            and not j.get("is_intern_or_phd", False)
            and not j.get("is_grad_degree_only", False)
            and not j.get("is_sales_eng", False)
            and not j.get("is_support_noise", False)
            and int(j.get("ghost_score", 100)) <= 35
        ]
        ordered = sorted(
            candidates,
            key=lambda j: (
                -int(j.get("resume_fit_score", 0)),
                1 if str(j.get("cohort_year") or "") >= "2027" else 0,
                j["ghost_score"],
                j["days_open"],
                0 if j.get("has_disclosed_salary") else 1,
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

    data_tracks = tuple(t["id"] for t in job_filter.tracks if t.get("group") == "data")
    chart_primary = data_tracks[:3] if len(data_tracks) >= 3 else ("DA", "DE", "DS")
    skills_matrix = aggregate_skills_by_role(
        jobs_out,
        top_n=top_skills_n,
        primary_roles=chart_primary,
    )

    runs = store.fetch_recent_runs(limit=5)
    for r in runs:
        r["started_at"] = _serialize_dt(r.get("started_at"))
        r["finished_at"] = _serialize_dt(r.get("finished_at"))

    avg_fit = round(sum(int(j.get("resume_fit_score", 0)) for j in jobs_out) / total, 1) if total else 0.0
    high_fit_count = sum(1 for j in jobs_out if int(j.get("resume_fit_score", 0)) >= 40)

    source_attributions = {
        "himalayas": {"label": "Himalayas", "url": "https://himalayas.app"},
        "jobicy": {"label": "Jobicy", "url": "https://jobicy.com"},
        "remotive": {"label": "Remotive", "url": "https://remotive.com"},
        "arbeitnow": {"label": "Arbeitnow", "url": "https://www.arbeitnow.com"},
        "themuse": {"label": "The Muse", "url": "https://www.themuse.com"},
        "adzuna": {"label": "Adzuna", "url": "https://www.adzuna.com"},
        "usajobs": {"label": "USAJobs", "url": "https://www.usajobs.gov"},
    }

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "tracks": job_filter.tracks,
        "default_location": geo.default_location,
        "source_attributions": source_attributions,
        "kpis": {
            "total_active": total,
            "fresh_low_risk_count": fresh_low_risk,
            "fresh_low_risk_pct": fresh_pct,
            "avg_ghost_score": avg_score,
            "avg_resume_fit": avg_fit,
            "high_fit_count": high_fit_count,
            "median_salary": median_salary,
            "disclosed_salary_count": len(salaries),
            "geocoded_count": geocoded_count,
        },
        "breakdowns": {
            "roles": role_counts,
            "risk_tiers": tier_counts,
            "sources": source_counts,
            "experience_levels": exp_counts,
            "exp_buckets": exp_bucket_counts,
            "track_exp_matrix": track_exp_matrix,
            "internship_eligibility": internship_elig_counts,
            "work_modes": work_mode_counts,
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
    """Write static dashboard/data.json, optional dashboard/data.js, and dashboard/us_cities.js."""
    jpath = Path(json_path)
    jpath.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, indent=2)
    jpath.write_text(serialized, encoding="utf-8")

    out_js: Path | None = None
    if js_path:
        out_js = Path(js_path)
        out_js.parent.mkdir(parents=True, exist_ok=True)
        out_js.write_text(f"window.GHOSTJOB_DATA = {serialized};\n", encoding="utf-8")

    cities_json = jpath.parent / "us_cities.json"
    if cities_json.exists():
        export_us_cities_js(cities_json, jpath.parent / "us_cities.js")

    return jpath, out_js
