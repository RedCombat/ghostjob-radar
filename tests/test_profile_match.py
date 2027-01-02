"""Unit tests for Resume Fit matcher, widened roles, new connectors, and cross-source dedup."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import yaml

from pipeline.connectors.adzuna import AdzunaConnector
from pipeline.connectors.himalayas import HimalayasConnector
from pipeline.connectors.jobicy import JobicyConnector
from pipeline.connectors.pinpoint import PinpointConnector
from pipeline.connectors.smartrecruiters import SmartRecruitersConnector
from pipeline.connectors.themuse import TheMuseConnector
from pipeline.connectors.workable import WorkableConnector
from pipeline.filters import EXP_BUCKET_FIRST_JOB, EXP_BUCKET_MID, EXP_BUCKET_SENIOR, JobFilter
from pipeline.models import RawJobRecord
from pipeline.storage import JobStore
from scoring.profile_match import ProfileMatcher, load_profile
from scoring.skills import extract_skills

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_cfg() -> dict:
    return yaml.safe_load((REPO_ROOT / "config" / "sources.yaml").read_text(encoding="utf-8"))


def test_profile_matcher_ranks_python_sql_r_entry_roles_highest():
    matcher = ProfileMatcher(load_profile())

    ops_strong = matcher.score_job(
        {
            "title": "Operations Analyst",
            "skills": ["Python", "SQL", "R", "Excel", "Statistics", "Tableau"],
            "exp_bucket": EXP_BUCKET_FIRST_JOB,
            "min_years_exp": 0,
            "is_grad_degree_only": False,
        }
    )
    senior_similar = matcher.score_job(
        {
            "title": "Senior Operations Analyst",
            "skills": ["Python", "SQL", "R", "Excel", "Statistics", "Tableau"],
            "exp_bucket": EXP_BUCKET_SENIOR,
            "min_years_exp": 6,
            "is_grad_degree_only": False,
        }
    )
    mid_phd = matcher.score_job(
        {
            "title": "Data Scientist",
            "skills": ["Python", "SQL"],
            "exp_bucket": EXP_BUCKET_MID,
            "min_years_exp": 3,
            "is_grad_degree_only": True,
        }
    )

    assert ops_strong["resume_fit_score"] >= 70
    assert ops_strong["resume_fit_score"] > senior_similar["resume_fit_score"]
    assert ops_strong["resume_fit_score"] > mid_phd["resume_fit_score"]
    assert ops_strong["fit_reason"].startswith("Matched: ")
    assert "Python" in ops_strong["fit_reason"]
    assert "SQL" in ops_strong["fit_reason"]
    assert ops_strong["is_support_noise"] is False


def test_support_noise_flagged_unless_python_sql_or_r_present():
    matcher = ProfileMatcher(load_profile())

    pure_hd = matcher.score_job(
        {
            "title": "Tier 1 IT Help Desk Specialist",
            "skills": ["Excel", "Linux"],
            "exp_bucket": EXP_BUCKET_FIRST_JOB,
        }
    )
    assert pure_hd["is_support_noise"] is True

    pure_cs = matcher.score_job(
        {
            "title": "Customer Support Representative",
            "skills": [],
            "exp_bucket": EXP_BUCKET_FIRST_JOB,
        }
    )
    assert pure_cs["is_support_noise"] is True

    tech_hd = matcher.score_job(
        {
            "title": "IT Help Desk Analyst",
            "skills": ["SQL", "Python"],
            "exp_bucket": EXP_BUCKET_FIRST_JOB,
        }
    )
    assert tech_hd["is_support_noise"] is False


def test_widened_role_classifier_matches_business_ops_risk_systems_and_qa():
    jf = JobFilter(_load_cfg())
    assert jf.classify_role("Business Analyst") == "BA"
    assert jf.classify_role("Operations Analyst") == "BA"
    assert jf.classify_role("Risk Analyst") == "BA"
    assert jf.classify_role("Systems Analyst") == "BA"
    assert jf.classify_role("Research Analyst") == "BA"
    assert jf.classify_role("Reporting Analyst") == "DA"
    assert jf.classify_role("Data Quality Analyst") == "DA"
    assert jf.classify_role("Database Analyst") == "DA"
    assert jf.classify_role("QA Automation Engineer") == "CS"
    assert jf.classify_role("Junior Software Developer") == "CS"
    assert jf.classify_role("Help Desk Specialist") == "CS"


def test_new_skill_patterns_avoid_false_positives():
    skills = extract_skills(
        "Hands-on with Keras, Matplotlib, Seaborn, TF-IDF, K-Means, FastAPI, REST API, Jupyter, HTML/CSS, JavaScript, Data Visualization, and C/C++."
    )
    for expected in (
        "Keras", "Matplotlib", "Seaborn", "TF-IDF", "K-Means",
        "FastAPI", "REST API", "Jupyter", "HTML/CSS", "JavaScript",
        "Data Visualization", "C",
    ):
        assert expected in skills

    plain = extract_skills("We care about customer communication and collaboration.")
    assert "C" not in plain


def test_adzuna_skips_gracefully_without_env_keys(monkeypatch):
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    monkeypatch.delenv("ADZUNA_APP_KEY", raising=False)
    conn = AdzunaConnector({"enabled": True})
    available, reason = conn.is_available()
    assert available is False
    assert "not set" in reason.lower()


def test_new_connectors_normalize_sample_items():
    sr = SmartRecruitersConnector({"enabled": True})
    n_sr = sr.normalize_item(
        {
            "id": "12345",
            "_board_slug": "PublicStorage",
            "_board_name": "Public Storage",
            "name": "Data Analyst",
            "postingUrl": "https://jobs.smartrecruiters.com/PublicStorage/12345-data-analyst",
            "releasedDate": "2026-12-31T20:00:00Z",
            "location": {"fullLocation": "Burbank, CA, United States", "remote": False, "hybrid": True},
            "jobAd": {"sections": {"jobDescription": {"title": "Description", "text": "<p>SQL, Python, $80k - $95k</p>"}}},
        }
    )
    assert n_sr is not None and n_sr["company"] == "Public Storage" and n_sr["salary_max"] == 95000.0

    wk = WorkableConnector({"enabled": True})
    n_wk = wk.normalize_item(
        {
            "shortcode": "ABC1",
            "_board_slug": "northramp",
            "_board_name": "Northramp",
            "title": "Business Analyst",
            "url": "https://apply.workable.com/northramp/j/ABC1",
            "city": "Austin",
            "state": "Texas",
            "country": "United States",
            "telecommuting": True,
            "description": "<p>SQL and Excel reporting.</p>",
            "published_on": "2026-12-28",
        }
    )
    assert n_wk is not None and n_wk["is_remote"] is True and "Austin" in n_wk["location"]

    pp = PinpointConnector({"enabled": True})
    n_pp = pp.normalize_item(
        {
            "id": "pp-1",
            "_board_slug": "coforma",
            "_board_name": "Coforma",
            "title": "Systems Analyst",
            "url": "https://coforma.pinpointhq.com/postings/pp-1",
            "workplace_type": "remote",
            "location": {"name": "Remote (select US states)", "province": "Maryland"},
            "compensation_minimum": 90000,
            "compensation_maximum": 110000,
            "description": "<p>Python, REST API, SQL</p>",
        }
    )
    assert n_pp is not None and n_pp["is_remote"] is True and n_pp["salary_min"] == 90000.0

    tm = TheMuseConnector({"enabled": True})
    n_tm = tm.normalize_item(
        {
            "id": 99,
            "name": "Junior Data Analyst",
            "company": {"name": "Acme"},
            "refs": {"landing_page": "https://www.themuse.com/jobs/acme/jr-da"},
            "locations": [{"name": "Flexible / Remote"}],
            "contents": "<p>Excel, SQL, Tableau</p>",
            "publication_date": "2026-12-29T10:00:00Z",
        }
    )
    assert n_tm is not None and n_tm["is_remote"] is True

    hm = HimalayasConnector({"enabled": True})
    n_hm = hm.normalize_item(
        {
            "guid": "https://himalayas.app/companies/acme/jobs/da",
            "applicationLink": "https://himalayas.app/companies/acme/jobs/da",
            "title": "Data Analyst",
            "companyName": "Acme",
            "minSalary": 75000,
            "maxSalary": 90000,
            "salaryPeriod": "annual",
            "currency": "USD",
            "locationRestrictions": ["United States"],
            "description": "<p>Python, SQL, Pandas</p>",
            "pubDate": 1798894804,
        }
    )
    assert n_hm is not None and n_hm["is_remote"] is True and n_hm["salary_max"] == 90000.0

    jc = JobicyConnector({"enabled": True})
    n_jc = jc.normalize_item(
        {
            "id": 555,
            "url": "https://jobicy.com/jobs/555-da",
            "jobTitle": "Reporting Analyst",
            "companyName": "BetaCorp",
            "jobGeo": "USA",
            "salaryMin": 80000,
            "salaryMax": 95000,
            "salaryCurrency": "USD",
            "salaryPeriod": "yearly",
            "jobDescription": "<p>SQL, Power BI, Excel</p>",
            "pubDate": "2027-01-02T10:00:00+00:00",
        }
    )
    assert n_jc is not None and n_jc["is_remote"] is True and n_jc["salary_min"] == 80000.0


def test_cross_source_dedup_prefers_direct_ats_over_aggregator():
    shared_desc = "Build SQL and Python analytics dashboards for US operations teams."
    agg = RawJobRecord(
        source="himalayas",
        source_job_id="hm-1",
        company="Stripe",
        title="Data Analyst",
        location="Remote (United States)",
        is_remote=True,
        url="https://himalayas.app/stripe/da",
        description=shared_desc,
        posted_at=datetime(2027, 1, 1, tzinfo=timezone.utc),
    )
    ats = RawJobRecord(
        source="greenhouse",
        source_job_id="gh-1",
        company="Stripe",
        title="Data Analyst!",
        location="Remote - US",
        is_remote=True,
        url="https://boards.greenhouse.io/stripe/jobs/1",
        description=shared_desc,
        posted_at=datetime(2027, 1, 1, tzinfo=timezone.utc),
    )
    with JobStore(":memory:") as store:
        deduped, dups = store.deduplicate_batch([(agg, "DA"), (ats, "DA")])
        assert dups == 1
        assert len(deduped) == 1
        assert deduped[0][0].source == "greenhouse"
