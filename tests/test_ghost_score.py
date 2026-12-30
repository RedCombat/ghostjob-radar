"""Unit tests for Ghost & Scam Risk Scoring and TF-IDF near-duplicate detection."""

from __future__ import annotations

from scoring.ghost_score import detect_near_duplicates, score_job, score_jobs


def test_fresh_specific_disclosed_posting_scores_low():
    job = {
        "job_uid": "clean-1",
        "title": "Data Engineer",
        "company": "Alamo FinTech",
        "url": "https://boards.greenhouse.io/alamofintech/jobs/1",
        "contact_email": "talent@alamofintech.com",
        "days_open": 5,
        "repost_count": 0,
        "salary_min": 130000,
        "salary_max": 155000,
        "description": (
            "Join our team of 6 engineers building real-time payment ledger pipelines on AWS using "
            "Python, SQL, dbt, Airflow, Snowflake, and Kafka. You will report to the Director of Data "
            "Platform and deliver core settlement tables in your first 60 days. We use Terraform, "
            "Docker, Data Modeling, Data Quality monitoring, Git, and CI/CD. Benefits include 401k, "
            "equity, health insurance, dental, vision, bonus, and generous PTO. Collaborating with "
            "product stakeholders, you will track latency KPIs and quarterly roadmap deliverables "
            "across PostgreSQL replicas and BigQuery reporting marts."
        ),
    }
    score, tier, reasons = score_job(job)
    assert score == 0
    assert tier == "Low"
    assert reasons == []


def test_stale_reposted_missing_salary_accumulates_expected_points():
    job = {
        "job_uid": "stale-1",
        "title": "Data Analyst",
        "company": "Evergreen Corp",
        "url": "https://boards.greenhouse.io/evergreen/jobs/1",
        "days_open": 95,
        "repost_count": 2,
        "salary_min": None,
        "salary_max": None,
        "description": (
            "Support dashboards and reporting using SQL, Excel, Tableau, and Power BI across "
            "multiple business units. Collaborate with finance and operations stakeholders to "
            "maintain KPI definitions, automate weekly warehouse refreshes, validate metric accuracy, "
            "and document analytical models in Git. Benefits include 401k, health insurance, dental, "
            "vision, bonus, and flexible PTO for a team of 5 analysts reporting to the VP of Data. "
            "First 60 days focused on auditing revenue cohorts, churn models, and executive decks "
            "with Python and pandas inside Snowflake."
        ),
    }
    score, tier, reasons = score_job(job)
    codes = {r.code for r in reasons}
    assert {"age_chronic", "exact_repost", "missing_salary"}.issubset(codes)
    # 38 (age 90-179d) + 36 (2 * 18 repost) + 12 (missing salary) = 86
    assert score == 86
    assert tier == "High"


def test_aging_tiers_evergreen_60_90_180():
    base = {
        "job_uid": "age-test",
        "title": "Data Scientist",
        "company": "Snowflake",
        "url": "https://jobs.ashbyhq.com/snowflake/1",
        "repost_count": 0,
        "salary_min": 180000,
        "salary_max": 220000,
        "description": (
            "Join our team of 6 scientists building forecasting models in Python, SQL, PyTorch, "
            "Snowflake, and dbt on AWS. Report to the Director of Data Science and collaborate with "
            "product stakeholders on A/B testing, KPI dashboards, and quarterly roadmap reviews. "
            "Strong foundation in statistics, Docker, Git, CI/CD, and data quality monitoring. "
            "First 60 days focused on pipeline latency benchmarks and experiment tooling across "
            "BigQuery and PostgreSQL. Strong documentation skills and cross-functional mentorship "
            "habits are valued across our distributed engineering team. Benefits include 401k, "
            "equity, bonus, health insurance, dental, vision, and generous PTO."
        ),
    }

    s65, t65, r65 = score_job({**base, "days_open": 65})
    assert s65 == 28
    assert t65 == "Moderate"
    assert any("Evergreen Risk (60d+)" in r.explanation for r in r65)

    s120, t120, r120 = score_job({**base, "days_open": 120})
    assert s120 == 38
    assert t120 == "Moderate"
    assert any("Stale / Likely Evergreen (90d+)" in r.explanation for r in r120)

    s278, t278, r278 = score_job({**base, "days_open": 278})
    assert s278 == 52
    assert t278 == "Elevated"
    assert any("Chronic Evergreen (180d+)" in r.explanation for r in r278)

    s1959, t1959, r1959 = score_job({**base, "days_open": 1959})
    assert s1959 >= 75
    assert t1959 == "High"
    assert any("Zombie / Multi-Year Evergreen (365d+)" in r.explanation for r in r1959)
    assert s1959 > s278


def test_entry_level_trap_and_boilerplate_detected():
    job = {
        "job_uid": "trap-1",
        "title": "Junior Data Analyst - Entry Level",
        "company": "Vanguardia Corp",
        "url": "https://example.com/jobs/trap-1",
        "days_open": 10,
        "repost_count": 0,
        "salary_min": 55000,
        "salary_max": 70000,
        "description": (
            "Exciting opportunity for a rockstar self-starter to join our dynamic team in a "
            "fast-paced environment! Must wear many hats and hit the ground running with "
            "competitive compensation. Minimum of 5+ years of experience required."
        ),
    }
    score, tier, reasons = score_job(job)
    codes = {r.code for r in reasons}
    assert "entry_level_trap" in codes
    assert "short_description" in codes
    assert "vague_text_high" in codes
    assert score >= 44
    assert tier in {"Moderate", "Elevated", "High"}


def test_domain_email_and_messaging_red_flags_capped_at_100():
    job = {
        "job_uid": "scam-1",
        "title": "Entry-Level Data Scientist",
        "company": "Apex Global",
        "url": "https://fast-jobs-board.xyz/apply/99",
        "contact_email": "hiring.team99@gmail.com",
        "days_open": 70,
        "repost_count": 2,
        "salary_min": None,
        "salary_max": None,
        "description": (
            "Immediate start! Rockstar ninja needed, no experience needed, easy money, "
            "work hard play hard, synergy, unlimited earning potential. Requires 6 years "
            "experience. Message us on WhatsApp or Telegram right now."
        ),
    }
    score, tier, reasons = score_job(job)
    codes = {r.code for r in reasons}
    assert "free_email_domain" in codes
    assert "suspicious_url_tld" in codes
    assert "messaging_app_red_flag" in codes
    assert score == 100
    assert tier == "High"


def test_domain_mismatch_flagged_for_corporate_non_matching_email():
    job = {
        "job_uid": "mismatch-1",
        "title": "Data Engineer",
        "company": "LoneStar Grid",
        "url": "https://boards.greenhouse.io/lonestargrid/jobs/1",
        "contact_email": "recruiter@unrelated-staffing.com",
        "days_open": 3,
        "repost_count": 0,
        "salary_min": 120000,
        "salary_max": 145000,
        "description": (
            "Build Python, SQL, dbt, Airflow, and Snowflake pipelines on AWS for our team of 6 "
            "engineers reporting to the Head of Data. Deliver reliable KPI tables in your first 60 "
            "days with Docker, Terraform, CI/CD, Git, and Data Quality monitoring. You will also "
            "partner with analytics stakeholders on dimensional data modeling, query cost tuning, "
            "automated alerting, and quarterly warehouse roadmap reviews across BigQuery and "
            "PostgreSQL replicas. Strong documentation habits and experience mentoring junior "
            "engineers are valued across our distributed engineering group. Benefits include 401k, "
            "health insurance, dental, vision, equity, bonus, and generous PTO."
        ),
    }
    score, _, reasons = score_job(job)
    codes = {r.code for r in reasons}
    assert "domain_mismatch" in codes
    assert score == 16


def test_tfidf_detects_near_duplicate_same_company_repost():
    desc_v1 = (
        "We are hiring a Data Engineer to build scalable ETL and ELT pipelines in Snowflake and dbt "
        "orchestrated with Airflow on AWS. Partner with analytics and finance stakeholders on data "
        "quality, dimensional modeling, CI/CD with GitHub Actions, SQL, Python, Spark, and Terraform. "
        "Full benefits include 401k matching, health insurance, equity, and generous PTO."
    )
    desc_v2 = (
        "We are hiring a Data Engineer to build scalable ETL and ELT pipelines in Snowflake and dbt "
        "orchestrated with Airflow on AWS. Partner with analytics and finance stakeholders on data "
        "quality, dimensional modeling, CI/CD with GitHub Actions, SQL, Python, Spark, and Terraform. "
        "Full benefits include 401k matching, health insurance, and flexible PTO."
    )
    jobs = [
        {
            "job_uid": "u1",
            "company": "Evergreen Corp",
            "title": "Data Engineer",
            "description": desc_v1,
            "description_hash": "hash1",
            "days_open": 5,
            "repost_count": 0,
            "salary_min": 120000,
            "salary_max": 150000,
            "url": "https://example.com/1",
        },
        {
            "job_uid": "u2",
            "company": "Evergreen Corp",
            "title": "Data Engineer II",
            "description": desc_v2,
            "description_hash": "hash2",
            "days_open": 5,
            "repost_count": 0,
            "salary_min": 120000,
            "salary_max": 150000,
            "url": "https://example.com/2",
        },
    ]
    matches = detect_near_duplicates(jobs, same_company_threshold=0.85)
    assert "u1" in matches and "u2" in matches
    assert matches["u1"]["similarity"] >= 0.85
    assert matches["u1"]["same_company"] is True

    scored = score_jobs(jobs)
    assert any(r["code"] == "near_dup_same_company" for r in scored[0]["risk_reasons"])


def test_tfidf_ignores_same_company_sibling_roles_with_boilerplate():
    shared_boilerplate = (
        "About Acme Tech: We are building the fastest financial operating system for modern "
        "businesses worldwide. Our offices span San Francisco, New York, Miami, and Austin with "
        "comprehensive medical, dental, vision, 401k matching, parental leave, wellness stipend, "
        "and unlimited PTO. Acme Tech is an equal opportunity employer committed to building an "
        "inclusive, diverse team regardless of race, color, religion, gender, or veteran status."
    )
    jobs = [
        {
            "job_uid": "sib-1",
            "company": "Acme Tech",
            "title": "Software Engineer, Android",
            "description": f"Build Kotlin and Jetpack Compose mobile apps with offline caching.\n{shared_boilerplate}",
            "description_hash": "hash-android",
            "days_open": 5,
            "repost_count": 0,
            "salary_min": 150000,
            "salary_max": 190000,
            "url": "https://example.com/android",
        },
        {
            "job_uid": "sib-2",
            "company": "Acme Tech",
            "title": "Software Engineer, iOS",
            "description": f"Build Swift and SwiftUI mobile apps with Core Data synchronization.\n{shared_boilerplate}",
            "description_hash": "hash-ios",
            "days_open": 5,
            "repost_count": 0,
            "salary_min": 150000,
            "salary_max": 190000,
            "url": "https://example.com/ios",
        },
    ]
    matches = detect_near_duplicates(jobs, same_company_threshold=0.85)
    assert matches == {}
