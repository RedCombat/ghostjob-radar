"""Unit tests for role classifier, location toggles, and connector parsing/graceful skips."""

from __future__ import annotations

from pathlib import Path

import yaml

from pipeline.connectors.ashby import AshbyConnector
from pipeline.connectors.base import compute_annual_salary_mid, parse_salary_text, strip_html
from pipeline.connectors.greenhouse import GreenhouseConnector
from pipeline.connectors.lever import LeverConnector
from pipeline.connectors.remotive import RemotiveConnector
from pipeline.connectors.usajobs import USAJobsConnector
from pipeline.filters import (
    EXP_BUCKET_FIRST_JOB,
    EXP_BUCKET_JUNIOR,
    EXP_BUCKET_MID,
    EXP_BUCKET_SENIOR,
    EXP_BUCKET_UNSPECIFIED,
    DEGREE_LEVEL_MASTERS_REQUIRED,
    DEGREE_LEVEL_PHD_REQUIRED,
    INTERN_ELIG_GRAD_ONLY,
    INTERN_ELIG_RECENT_GRAD_OK,
    INTERN_ELIG_REQUIRES_ENROLLMENT,
    INTERN_ELIG_UNCLEAR,
    JobFilter,
    classify_degree_level,
    classify_experience_level,
    classify_internship_eligibility,
    extract_experience_info,
)
from pipeline.run import parse_args

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_cfg() -> dict:
    return yaml.safe_load((REPO_ROOT / "config" / "sources.yaml").read_text(encoding="utf-8"))


def test_role_classifier_maps_target_families_and_excludes_noise():
    jf = JobFilter(_load_cfg())
    assert jf.classify_role("Senior Data Engineer") == "DE"
    assert jf.classify_role("Data Scientist, Pricing") == "DS"
    assert jf.classify_role("Product Analyst") == "DA"
    assert jf.classify_role("Business Intelligence Analyst") == "DA"
    assert jf.classify_role("Analytics Engineer") == "AE"
    assert jf.classify_role("Software Engineer, Backend") == "CS"
    assert jf.classify_role("Full-Stack Developer") == "CS"
    assert jf.classify_role("Site Reliability Engineer") == "CS"
    assert jf.classify_role("Cybersecurity Analyst") == "CS"
    assert jf.classify_role("QA Automation Engineer") == "CS"
    assert jf.classify_role("Solutions Engineer") == "CS"
    assert jf.classify_role("Data Entry Clerk") is None
    assert jf.classify_role("Enterprise Account Executive") is None


def test_location_toggles_match_satx_texas_and_remote_us():
    jf = JobFilter(_load_cfg())
    assert jf.matches_location("San Antonio, TX", False) is True
    assert jf.matches_location("Austin, TX", False) is True
    assert jf.matches_location("San Francisco, CA", False) is True
    assert jf.matches_location("New York, NY", False) is True
    assert jf.matches_location("Seattle, Washington", False) is True
    assert jf.matches_location("Remote (US)", True) is True
    assert jf.matches_location("USA", True) is True
    assert jf.matches_location("Berlin, Germany", False) is False
    assert jf.matches_location("London, United Kingdom", False) is False
    assert jf.matches_location("Toronto, Canada", False) is False
    assert jf.matches_location("Bengaluru, India", False) is False

    assert jf.match_location_bucket("San Antonio, TX", False) == "On-site"
    assert jf.match_location_bucket("Dallas, TX", False) == "On-site"
    assert jf.match_location_bucket("San Francisco, CA", False) == "On-site"
    assert jf.match_location_bucket("New York, NY - Hybrid", False) == "Hybrid"
    assert jf.match_location_bucket("Remote US", True) == "Remote"


def test_geocoder_resolves_cities_aliases_zips_and_multi_locations():
    from pipeline.geo import USGeocoder

    geo = USGeocoder()
    lat, lon, lbl, extra = geo.geocode_location("San Antonio, TX")
    assert lbl == "San Antonio, TX"
    assert lat is not None and abs(lat - 29.4241) < 0.05
    assert lon is not None and abs(lon - (-98.4936)) < 0.05
    assert extra == []

    # Handles US-ST-City prefixes and prefers real city coords over state centroids
    lat2, lon2, lbl2, extra2 = geo.geocode_location("US-IL-Remote; Dallas, TX; US-CO-Denver")
    assert lbl2 == "Dallas, TX"
    assert len(extra2) >= 2

    # Handles non-US strings safely (does NOT map "Tel Aviv, IL" to Illinois)
    assert geo.geocode_location("Tel Aviv, IL")[0] is None
    assert geo.geocode_location("Toronto, ON, CA")[0] is None

    # Resolves user queries for city/state, alias, and 5-digit ZIP
    assert geo.resolve_query("78205")[2] == "San Antonio, TX"
    assert geo.resolve_query("NYC")[2] == "New York, NY"
    assert geo.resolve_query("Austin, TX")[2] == "Austin, TX"
    assert geo.resolve_query("Bay Area")[2] == "San Francisco, CA"


def test_config_driven_custom_track_without_code_changes():
    custom_cfg = {
        "roles": {
            "include_families": ["PM", "FIN"],
            "tracks": [
                {"id": "PM", "label": "Product", "short_label": "PM", "color": "#22d3ee", "group": "business"},
                {"id": "FIN", "label": "Finance", "short_label": "FIN", "color": "#a3e635", "group": "business"},
            ],
            "patterns": {
                "PM": [r"\bproduct\s+manager\b"],
                "FIN": [r"\bfinancial\s+analyst\b"],
            },
            "exclude_title_keywords": [],
        },
        "locations": {"enabled": True, "mode": "nationwide_us"},
    }
    jf = JobFilter(custom_cfg)
    assert jf.classify_role("Associate Product Manager") == "PM"
    assert jf.classify_role("Financial Analyst") == "FIN"
    assert jf.classify_role("Software Engineer") is None
    assert [t["id"] for t in jf.tracks] == ["PM", "FIN"]


def test_salary_parsing_and_annualization():
    smin, smax, curr, period = parse_salary_text("Salary range: $110k - $140k per year")
    assert (smin, smax, curr, period) == (110000.0, 140000.0, "USD", "year")
    assert compute_annual_salary_mid(50.0, 60.0, "hour") == 114400.0


def test_strip_html_cleans_tags_and_entities():
    cleaned = strip_html("<p>SQL &amp; Python</p><script>bad()</script><li>dbt</li>")
    assert "SQL & Python" in cleaned
    assert "dbt" in cleaned
    assert "bad()" not in cleaned


def test_usajobs_skips_gracefully_without_env_keys(monkeypatch):
    monkeypatch.delenv("USAJOBS_API_KEY", raising=False)
    monkeypatch.delenv("USAJOBS_USER_AGENT", raising=False)
    conn = USAJobsConnector({"enabled": True})
    available, reason = conn.is_available()
    assert available is False
    assert "not set" in reason.lower()


def test_remotive_greenhouse_lever_normalize_sample_items():
    rm = RemotiveConnector({"enabled": True})
    norm_rm = rm.normalize_item(
        {
            "id": 42,
            "url": "https://remotive.com/remote-jobs/data/42",
            "title": "Data Analyst",
            "company_name": "TestCo",
            "candidate_required_location": "USA",
            "salary": "$90,000 - $115,000",
            "description": "<p>SQL, Tableau, Python</p>",
            "publication_date": "2026-12-20T12:00:00",
        }
    )
    assert norm_rm is not None
    assert norm_rm["is_remote"] is True
    assert norm_rm["salary_min"] == 90000.0

    gh = GreenhouseConnector({"enabled": True})
    norm_gh = gh.normalize_item(
        {
            "id": 77,
            "_board_slug": "stripe",
            "_board_name": "Stripe",
            "absolute_url": "https://boards.greenhouse.io/stripe/jobs/77",
            "title": "Data Engineer",
            "location": {"name": "Remote - US"},
            "content": "<p>dbt and Snowflake. $150k - $180k</p>",
            "updated_at": "2026-12-19T00:00:00Z",
        }
    )
    assert norm_gh is not None
    assert norm_gh["company"] == "Stripe"
    assert norm_gh["salary_max"] == 180000.0

    lv = LeverConnector({"enabled": True})
    norm_lv = lv.normalize_item(
        {
            "id": "abc",
            "_board_slug": "plaid",
            "_board_name": "Plaid",
            "hostedUrl": "https://jobs.lever.co/plaid/abc",
            "text": "Data Scientist",
            "workplaceType": "remote",
            "categories": {"location": "San Francisco, CA"},
            "descriptionPlain": "Python, PyTorch, SQL",
            "createdAt": 1766000000000,
        }
    )
    assert norm_lv is not None
    assert norm_lv["is_remote"] is True
    assert norm_lv["posted_at"] is not None


def test_ashby_normalizes_structured_compensation_and_location():
    ab = AshbyConnector({"enabled": True})
    norm_ab = ab.normalize_item(
        {
            "id": "ash-1",
            "_board_slug": "ramp",
            "_board_name": "Ramp",
            "jobUrl": "https://jobs.ashbyhq.com/ramp/ash-1",
            "title": "Analytics Engineer",
            "location": "Remote - US",
            "isRemote": True,
            "publishedAt": "2026-12-22T15:00:00Z",
            "descriptionPlain": "Own dbt, Snowflake, SQL, and Python pipelines.",
            "compensation": {
                "summaryComponents": [
                    {
                        "compensationType": "Salary",
                        "minValue": 140000,
                        "maxValue": 175000,
                        "currencyCode": "USD",
                        "interval": "1 YEAR",
                    }
                ]
            },
        }
    )
    assert norm_ab is not None
    assert norm_ab["company"] == "Ramp"
    assert norm_ab["is_remote"] is True
    assert norm_ab["salary_min"] == 140000.0
    assert norm_ab["salary_max"] == 175000.0


def test_classify_experience_level_buckets():
    assert classify_experience_level("Data Analyst Intern") == "Entry / New Grad"
    assert classify_experience_level("New Grad Data Scientist") == "Entry / New Grad"
    assert classify_experience_level("Senior Data Engineer") == "Senior"
    assert classify_experience_level("Staff Machine Learning Engineer") == "Senior"
    assert classify_experience_level("Data Analyst", "Requires 6+ years of experience.") == "Senior"
    assert classify_experience_level("Data Analyst", "Requires 1-2 years of SQL experience.") == "Entry / New Grad"
    assert classify_experience_level("Machine Learning Engineer II, Responsible AI", "Requires 2+ years experience.") == "Mid"
    assert classify_experience_level("Data Engineer", "Requires 3+ years of Python and SQL.") == "Mid"


def test_extract_experience_info_real_world_edge_cases():
    # True 0-year / new grad / academic projects
    ng = extract_experience_info("AI FDE - New Grad (2027)", "You will graduate by Spring 2027 with a CS degree.")
    assert ng["exp_bucket"] == EXP_BUCKET_FIRST_JOB
    assert ng["min_years_exp"] is None
    assert ng["cohort_year"] == "2027"

    z = extract_experience_info("Software Engineer", "0 years of experience required. Academic or personal projects welcome.")
    assert z["exp_bucket"] == EXP_BUCKET_FIRST_JOB
    assert z["min_years_exp"] == 0

    np_exp = extract_experience_info("Data Analyst", "No prior experience needed; university graduate role.")
    assert np_exp["exp_bucket"] == EXP_BUCKET_FIRST_JOB
    assert np_exp["min_years_exp"] == 0

    # Title says Entry/New Grad, description demands 3+ or 5+ years -> MUST override!
    trap3 = extract_experience_info(
        "Entry Level Software Engineer",
        "Must have 3+ years of full-time industry experience building APIs.",
    )
    assert trap3["min_years_exp"] == 3
    assert trap3["exp_bucket"] == EXP_BUCKET_MID
    assert trap3["experience_level"] == "Mid"

    trap5 = extract_experience_info(
        "Junior Data Scientist",
        "Requires minimum 5+ years of professional experience in ML.",
    )
    assert trap5["min_years_exp"] == 5
    assert trap5["exp_bucket"] == EXP_BUCKET_SENIOR
    assert trap5["experience_level"] == "Senior"

    # Junior 2+ years bucketed distinctly from First Job (0–1 yr)
    jr = extract_experience_info("Backend Software Engineer", "2+ years of experience building backend systems.")
    assert jr["min_years_exp"] == 2
    assert jr["exp_bucket"] == EXP_BUCKET_JUNIOR

    # Degree-eligible "in lieu of a degree" clause doesn't inflate min_years_exp
    lieu = extract_experience_info(
        "Software Engineer, Hardware Test",
        "Bachelor's degree in CS; OR 2+ years of professional experience in software development in lieu of a degree.",
    )
    assert lieu["min_years_exp"] is None
    assert lieu["exp_bucket"] == EXP_BUCKET_UNSPECIFIED

    # PhD/Master's tiered experience traps don't masquerade as 1 yr First Job
    lyft = extract_experience_info(
        "Data Scientist, Algorithms",
        "1-4+ years of professional experience for PhDs or 3-5+ years for Master's in a Data Science role.",
    )
    assert lyft["min_years_exp"] == 3
    assert lyft["exp_bucket"] == EXP_BUCKET_MID

    twitch = extract_experience_info(
        "Applied Scientist II, Community",
        "5+ years of hands-on industry experience with applied ML\n3+ years of applied ML experience (Master's), OR\n1+ year of applied ML experience (PhD)",
    )
    assert twitch["min_years_exp"] is not None and twitch["min_years_exp"] >= 3
    assert twitch["exp_bucket"] in {EXP_BUCKET_MID, EXP_BUCKET_SENIOR}


def test_spacex_grc_required_max_and_preferred_section():
    desc = """\
SpaceX was founded over 20 years ago with 20+ years serving customers.
RESPONSIBILITIES:
Execute security compliance implementation and audits.
BASIC QUALIFICATIONS:
Bachelor's degree in computer science, information security, cybersecurity, or in an engineering/STEM discipline
3+ years of experience in governance, risk management, compliance, or technology audit roles
1+ years of experience with FedRAMP/IL5 compliance, vulnerability management, and continuous monitoring
PREFERRED SKILLS AND EXPERIENCE:
5+ years of security compliance or technology audit-related experience
Active Top Secret (TS) clearance
ITAR REQUIREMENTS:
Applicant must be a U.S. citizen or lawful permanent resident.
"""
    info = extract_experience_info("Security Engineer, GRC Federal Frameworks", desc)
    assert info["min_years_exp"] == 3
    assert info["exp_bucket"] == EXP_BUCKET_MID
    assert info["experience_level"] == "Mid"
    assert info["preferred_years_exp"] == 5
    assert info["exp_reason"] is not None
    assert "3+ years of experience in governance" in info["exp_reason"]


def test_first_job_ignores_preferred_years_and_handles_one_plus_strictly():
    # True 0-1 yr role with 2+ years ONLY in Preferred Qualifications stays First Job
    pref_only_desc = """\
MINIMUM QUALIFICATIONS:
Bachelor's degree in Computer Science or related field
0–1 years of experience with Python and SQL
PREFERRED QUALIFICATIONS:
2+ years of experience with Kubernetes and Terraform
"""
    info_pref = extract_experience_info("Software Engineer", pref_only_desc)
    assert info_pref["min_years_exp"] == 0
    assert info_pref["exp_bucket"] == EXP_BUCKET_FIRST_JOB
    assert info_pref["preferred_years_exp"] == 2

    # Standalone "1+ years of experience" classifies as Junior (1-2 yr), NOT First Job (0-1 yr)
    one_plus = extract_experience_info(
        "Data Analyst",
        "Requirements:\n1+ years of experience writing SQL queries and building dashboards.",
    )
    assert one_plus["min_years_exp"] == 1
    assert one_plus["exp_bucket"] == EXP_BUCKET_JUNIOR

    # "up to 1 year" stays First Job (0-1 yr)
    up_to = extract_experience_info(
        "Associate Analyst",
        "Requirements:\nUp to 1 year of experience in data analysis.",
    )
    assert up_to["min_years_exp"] == 0
    assert up_to["exp_bucket"] == EXP_BUCKET_FIRST_JOB

    # New-grad title NEVER overrides a required 3+ years under Basic Qualifications
    ng_override = extract_experience_info(
        "New Grad Security Engineer",
        "Basic Qualifications:\n3+ years of experience in security engineering.\nPreferred Qualifications:\n5+ years of cloud security experience.",
    )
    assert ng_override["min_years_exp"] == 3
    assert ng_override["exp_bucket"] == EXP_BUCKET_MID
    assert ng_override["preferred_years_exp"] == 5

    # New-grad title CAN apply when years only appear in Preferred Qualifications
    ng_pref = extract_experience_info(
        "New Grad Software Engineer",
        "Basic Qualifications:\nBachelor's degree in Computer Science.\nPreferred Qualifications:\n2+ years of industry experience.",
    )
    assert ng_pref["min_years_exp"] is None
    assert ng_pref["preferred_years_exp"] == 2
    assert ng_pref["exp_bucket"] == EXP_BUCKET_FIRST_JOB

    # Company history phrases are ignored
    history = extract_experience_info(
        "Software Engineer",
        "With 10+ years of company history and 20+ years serving customers, we build reliable software.",
    )
    assert history["min_years_exp"] is None
    assert history["exp_bucket"] == EXP_BUCKET_UNSPECIFIED


def test_top_picks_enforces_company_diversity_and_excludes_senior():
    from pipeline.export import build_dashboard_payload
    from pipeline.models import RawJobRecord
    from pipeline.storage import JobStore
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    records = [
        (RawJobRecord(source="greenhouse", source_job_id="r1", company="Reddit", title="Data Engineer", location="Remote US", is_remote=True, url="https://ex.com/r1", description="3+ years of experience required.", posted_at=now - timedelta(days=2)), "DE"),
        (RawJobRecord(source="greenhouse", source_job_id="r2", company="Reddit", title="Software Engineer", location="Remote US", is_remote=True, url="https://ex.com/r2", description="2+ years of experience required.", posted_at=now - timedelta(days=1)), "CS"),
        (RawJobRecord(source="greenhouse", source_job_id="s1", company="Stripe", title="Staff Data Scientist", location="Remote US", is_remote=True, url="https://ex.com/s1", posted_at=now), "DS"),
        (RawJobRecord(source="greenhouse", source_job_id="i1", company="Instacart", title="ML Engineer, PhD Intern", location="Remote US", is_remote=True, url="https://ex.com/i1", posted_at=now), "DS"),
        (RawJobRecord(source="greenhouse", source_job_id="se1", company="DoorDash", title="Sales Engineer", location="Remote US", is_remote=True, url="https://ex.com/se1", posted_at=now), "CS"),
        (RawJobRecord(source="ashby", source_job_id="stale1", company="OldCo", title="Junior Software Engineer", location="Remote US", is_remote=True, url="https://ex.com/stale1", posted_at=now), "CS"),
        (RawJobRecord(source="ashby", source_job_id="a1", company="Ramp", title="New Grad Software Engineer", location="New York, NY", is_remote=False, url="https://ex.com/a1", salary_min=85000, salary_max=95000, posted_at=now - timedelta(days=1)), "CS"),
        (RawJobRecord(source="ashby", source_job_id="a2", company="Linear", title="New Grad Data Engineer", location="San Francisco, CA", is_remote=False, url="https://ex.com/a2", salary_min=130000, salary_max=150000, posted_at=now - timedelta(days=4)), "DE"),
        (RawJobRecord(source="ashby", source_job_id="a3", company="Databricks", title="New Grad Software Engineer (2027)", location="San Francisco, CA", is_remote=False, url="https://ex.com/a3", salary_min=140000, salary_max=160000, posted_at=now), "CS"),
        (RawJobRecord(source="usajobs", source_job_id="u1", company="Air Force", title="Data Analyst", location="San Antonio, TX", is_remote=False, url="https://ex.com/u1", posted_at=now - timedelta(days=5)), "DA"),
    ]
    jf = JobFilter(_load_cfg())
    with JobStore(":memory:") as store:
        store.upsert_jobs(records, run_id="t1", now=now)
        all_jobs = store.fetch_all_jobs()
        for j in all_jobs:
            info = extract_experience_info(j["title"], j["description"])
            j["experience_level"] = info["experience_level"]
            j["min_years_exp"] = info["min_years_exp"]
            j["preferred_years_exp"] = info["preferred_years_exp"]
            j["exp_bucket"] = info["exp_bucket"]
            j["exp_reason"] = info["exp_reason"]
            j["cohort_year"] = info["cohort_year"]
            if j["company"] == "OldCo":
                j["ghost_score"] = 52
                j["risk_tier"] = "Elevated"
            else:
                j["ghost_score"] = 0
                j["risk_tier"] = "Low"
            j["risk_reasons"] = []
            j["skills"] = []
        store.update_enrichments(all_jobs)
        payload = build_dashboard_payload(store, jf, mode="live")

    picks = payload["top_picks"]
    companies = [p["company"] for p in picks]
    assert len(companies) == len(set(companies))  # max 1 per company
    assert all(p["exp_bucket"] == EXP_BUCKET_FIRST_JOB for p in picks)
    assert all("Staff" not in p["title"] for p in picks)
    assert all("PhD Intern" not in p["title"] for p in picks)
    assert all("Sales Engineer" not in p["title"] for p in picks)
    assert all(p["ghost_score"] <= 35 for p in picks)
    # Immediate-start New Grad roles rank ahead of future 2027 New Grad cohort;
    # no $100k relocation cliff so fresher Ramp ($85k-$95k NY) ranks ahead of Linear ($130k-$150k SF).
    assert picks[0]["company"] == "Ramp"
    assert picks[1]["company"] == "Linear"
    assert picks[2]["company"] == "Databricks"
    assert picks[2]["cohort_year"] == "2027"
    assert picks[0]["city_label"] == "New York, NY"
    assert picks[0]["lat"] is not None and picks[0]["lon"] is not None
    # Tracks, exp_buckets, and neutral work_modes are exported
    assert "count_100k_plus" not in payload["kpis"]
    assert "work_modes" in payload["breakdowns"]
    assert "exp_buckets" in payload["breakdowns"]
    assert "locations" not in payload["breakdowns"]
    assert len(payload["tracks"]) == 6
    assert "company_stats" in payload
    assert payload["company_stats"]["Reddit"]["total_open"] == 2


def test_classify_internship_eligibility_all_four_states():
    # Non-internship returns None
    non_intern = classify_internship_eligibility("Data Engineer", "Currently enrolled in nothing.")
    assert non_intern["is_internship"] is False
    assert non_intern["internship_eligibility"] is None
    assert non_intern["eligibility_reason"] is None

    # 1. Requires Enrollment (various realistic phrasings)
    e1 = classify_internship_eligibility(
        "Software Engineer Intern (Summer 2027)",
        "Must be currently enrolled in a Bachelor's degree in CS and returning to school after the internship.",
    )
    assert e1["is_internship"] is True
    assert e1["internship_eligibility"] == INTERN_ELIG_REQUIRES_ENROLLMENT
    assert "enrolled" in (e1["eligibility_reason"] or "").lower()

    e2 = classify_internship_eligibility(
        "Data Science Co-op",
        "Ideal for rising juniors or rising seniors with at least one semester remaining before graduation.",
    )
    assert e2["internship_eligibility"] == INTERN_ELIG_REQUIRES_ENROLLMENT

    e3 = classify_internship_eligibility(
        "Android Engineer Intern",
        "Currently pursuing a Bachelor’s or Master’s degree in Computer Science or a related field.",
    )
    assert e3["internship_eligibility"] == INTERN_ELIG_REQUIRES_ENROLLMENT

    e4 = classify_internship_eligibility(
        "Software Engineer, Intern (Summer 2027)",
        "Expected to graduate between Fall 2027 and Summer 2028, and enrolled at an accredited university.",
    )
    assert e4["internship_eligibility"] == INTERN_ELIG_REQUIRES_ENROLLMENT

    # 2. Grad-Degree Only (title and description)
    g1 = classify_internship_eligibility(
        "Machine Learning Engineer, PhD Intern",
        "Work on large-scale recommender systems with our applied research team.",
    )
    assert g1["internship_eligibility"] == INTERN_ELIG_GRAD_ONLY
    assert "PhD" in (g1["eligibility_reason"] or "")

    g2 = classify_internship_eligibility(
        "Data Scientist Intern",
        "Qualifications: Currently enrolled in a Master's program in Statistics, CS, or Data Science.",
    )
    assert g2["internship_eligibility"] == INTERN_ELIG_GRAD_ONLY
    assert "Master" in (g2["eligibility_reason"] or "")

    g3 = classify_internship_eligibility(
        "Applied Scientist Intern",
        "Currently pursuing a Ph.D. with published research in NLP or computer vision.",
    )
    assert g3["internship_eligibility"] == INTERN_ELIG_GRAD_ONLY

    # 3. Recent Grad OK
    r1 = classify_internship_eligibility(
        "Data Analyst Apprenticeship",
        "Open to recent graduates who have completed a Bachelor's degree in a quantitative field.",
    )
    assert r1["internship_eligibility"] == INTERN_ELIG_RECENT_GRAD_OK
    assert "recent graduate" in (r1["eligibility_reason"] or "").lower()

    r2 = classify_internship_eligibility(
        "Software Engineer Intern",
        "Recent grads welcome! Graduated within the last 12 months with Python and SQL skills.",
    )
    assert r2["internship_eligibility"] == INTERN_ELIG_RECENT_GRAD_OK

    # 4. Unclear (Check Posting) — also verifies "Recent grads and past interns" isn't falsely treated as OK
    u1 = classify_internship_eligibility(
        "Software Engineer Intern",
        "Build backend APIs in Go and PostgreSQL alongside senior mentors for 12 weeks.",
    )
    assert u1["internship_eligibility"] == INTERN_ELIG_UNCLEAR
    assert u1["eligibility_reason"]

    u2 = classify_internship_eligibility(
        "IT Engineer Intern (Summer 2027), Early Career",
        "Recent grads and past interns have built a real-time alerting service during their rotation.",
    )
    assert u2["internship_eligibility"] == INTERN_ELIG_UNCLEAR


def test_classify_degree_level_excludes_phd_and_masters_only_from_bachelors():
    # DoorDash PhD-only full-time role
    dd = classify_degree_level(
        "Applied Scientist, Experimentation — New Graduate PhD",
        "BASIC QUALIFICATIONS:\nPhD, or foreign equivalent, in mathematics, statistics, econometrics, computer science, or a related field, completed by the start date.\nPREFERRED QUALIFICATIONS:\nResearch experience in causal inference.",
    )
    assert dd["is_grad_degree_only"] is True
    assert dd["degree_level"] == DEGREE_LEVEL_PHD_REQUIRED
    assert "PhD" in (dd["degree_reason"] or "")

    # Master's-only full-time role (no Bachelor's option)
    ms = classify_degree_level(
        "Research Scientist, Forecasting",
        "Minimum Qualifications:\nMaster's degree in Statistics, Computer Science, or a quantitative field.\nPython and SQL proficiency.",
    )
    assert ms["is_grad_degree_only"] is True
    assert ms["degree_level"] == DEGREE_LEVEL_MASTERS_REQUIRED

    # Bachelor's OR Master's stays eligible
    bs_ms = classify_degree_level(
        "Software Engineer, New Grad",
        "Requirements:\nA Bachelor's or Master's degree in computer science or a directly related field.",
    )
    assert bs_ms["is_grad_degree_only"] is False
    assert bs_ms["degree_level"] is None

    # Rocket Lab heading style: Master's/PhD only in Preferred stays eligible
    rl = classify_degree_level(
        "Spacecraft Propulsion Systems Engineer I",
        "YOU’LL BRING THESE QUALIFICATIONS:\nBachelor’s degree in an engineering discipline.\nTHESE QUALIFICATIONS WOULD BE NICE TO HAVE:\nMaster's or PhD in engineering.",
    )
    assert rl["is_grad_degree_only"] is False
    assert rl["degree_level"] is None

    # Anduril style: Master's only in Preferred stays eligible
    an = classify_degree_level(
        "Mission Systems Engineer, Early Career",
        "Basic Qualifications:\nBachelor's Degree in STEM.\nPreferred Qualifications:\nMasters Degree in STEM.",
    )
    assert an["is_grad_degree_only"] is False
    assert an["degree_level"] is None


def test_cli_defaults_to_live_mode():
    args_default = parse_args([])
    assert args_default.demo is False
    args_demo = parse_args(["--demo"])
    assert args_demo.demo is True
