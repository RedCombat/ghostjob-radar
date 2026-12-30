"""Realistic seed dataset generator for `--demo` mode (no network access required)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def build_demo_records(reference_time: datetime | None = None) -> list[dict[str, Any]]:
    """Return a curated demo set covering clean, aged, reposted, trap, and suspicious jobs."""
    now = reference_time or datetime.now(timezone.utc)

    def days_ago(days: int) -> datetime:
        return now - timedelta(days=days)

    base_evergreen_de = (
        "We are hiring a Data Engineer to architect scalable ETL/ELT pipelines in Snowflake and dbt "
        "orchestrated with Airflow on AWS. You will partner with product analytics and finance "
        "stakeholders to improve data quality using Great Expectations, dimensional modeling, and "
        "CI/CD via GitHub Actions. Requirements: SQL, Python, Spark, Terraform, Docker, PostgreSQL, "
        "and strong Git workflows. Benefits include 401(k) match, health insurance, equity, and PTO."
    )

    near_dup_de_v2 = (
        "We are hiring a Data Engineer to architect scalable ETL/ELT pipelines in Snowflake and dbt "
        "orchestrated with Airflow on AWS. You will partner with product analytics and finance "
        "stakeholders to improve data quality using Great Expectations, dimensional modeling, and "
        "CI/CD via GitHub Actions. Requirements: SQL, Python, Spark, Terraform, Docker, PostgreSQL, "
        "and strong Git workflows. Benefits include 401(k) match, health insurance, and generous PTO."
    )

    records: list[dict[str, Any]] = [
        # --- CLEAN, FRESH, LOW-RISK POSTINGS ---
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-101",
            "company": "Alamo FinTech",
            "title": "Senior Data Engineer",
            "location": "San Antonio, TX",
            "is_remote": False,
            "url": "https://boards.greenhouse.io/alamofintech/jobs/101",
            "salary_min": 142000,
            "salary_max": 172000,
            "salary_currency": "USD",
            "salary_period": "year",
            "contact_email": "talent@alamofintech.com",
            "posted_at": days_ago(4),
            "description": (
                "Join our team of 6 engineers building real-time payment ledger pipelines on AWS using "
                "Python, SQL, dbt, Airflow, Snowflake, and Kafka. You will report to the Director of Data "
                "Platform and deliver core settlement tables within your first 60 days. We rely on "
                "Terraform, Docker, Kubernetes, Data Modeling, and Data Quality checks with Git and CI/CD. "
                "Compensation includes 401k matching, equity, dental, vision, health insurance, and PTO."
            ),
        },
        {
            "source": "remotive",
            "source_job_id": "demo-rm-102",
            "company": "Bexar Cloud Systems",
            "title": "Data Analyst",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://remotive.com/remote-jobs/data/bexar-cloud-da-102",
            "salary_min": 88000,
            "salary_max": 108000,
            "salary_currency": "USD",
            "salary_period": "year",
            "contact_email": "careers@bexarcloud.com",
            "posted_at": days_ago(6),
            "description": (
                "We are looking for a Data Analyst to own retention cohorts, funnel KPI dashboards, and "
                "executive reporting in Power BI, Tableau, and Looker. You will write production SQL against "
                "BigQuery and Snowflake, collaborate with product managers on A/B Testing, and automate "
                "recurring reports with Python, pandas, and Excel. First 90 days include redesigning our "
                "self-serve ARR dashboard. Full benefits: health insurance, 401(k), and flexible PTO."
            ),
        },
        {
            "source": "lever",
            "source_job_id": "demo-lv-103",
            "company": "MedLedger AI",
            "title": "Data Scientist",
            "location": "Austin, TX (Remote)",
            "is_remote": True,
            "url": "https://jobs.lever.co/medledgerai/103",
            "salary_min": 135000,
            "salary_max": 168000,
            "salary_currency": "USD",
            "salary_period": "year",
            "contact_email": "recruiting@medledgerai.com",
            "posted_at": days_ago(3),
            "description": (
                "Build clinical risk and claims forecasting models using Python, SQL, scikit-learn, XGBoost, "
                "LightGBM, and PyTorch. You will partner with a team of 5 scientists and product stakeholders "
                "to design A/B Testing frameworks, evaluate Time Series predictions, and track experiments "
                "in MLflow on Databricks and AWS. Strong foundation in Statistics, pandas, NumPy, and Git "
                "required. Includes 401k, equity, bonus, health insurance, dental, vision, and PTO."
            ),
        },
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-104",
            "company": "Hill Country Health",
            "title": "BI Analyst",
            "location": "San Antonio, TX",
            "is_remote": False,
            "url": "https://boards.greenhouse.io/hillcountryhealth/jobs/104",
            "salary_min": 78000,
            "salary_max": 95000,
            "salary_currency": "USD",
            "salary_period": "year",
            "contact_email": "hr@hillcountryhealth.org",
            "posted_at": days_ago(5),
            "description": (
                "Analyze patient throughput, scheduling utilization, and clinic revenue KPIs using SQL, "
                "Power BI, Excel, and Azure Synapse. You will report to the Analytics Manager, build "
                "automated executive dashboards, and maintain clean dimensional data modeling views. "
                "Exposure to Python and dbt is a plus. Benefits include health insurance, dental, vision, "
                "401k retirement match, and generous PTO."
            ),
        },
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-105",
            "company": "Riverwalk Logistics",
            "title": "Analytics Engineer",
            "location": "San Antonio, TX (Hybrid)",
            "is_remote": False,
            "url": "https://boards.greenhouse.io/riverwalklogistics/jobs/105",
            "salary_min": 115000,
            "salary_max": 138000,
            "salary_currency": "USD",
            "salary_period": "year",
            "contact_email": "jobs@riverwalklogistics.com",
            "posted_at": days_ago(8),
            "description": (
                "Own our semantic layer and star schema warehouse built on Snowflake, dbt Core, SQL, "
                "Python, and Airflow. Collaborate with operations analysts on fleet utilization KPIs, "
                "implement automated Data Quality testing with Soda and CI/CD via GitHub Actions, and "
                "power Tableau and Looker dashboards. Includes 401k, health insurance, bonus, and PTO."
            ),
        },
        {
            "source": "remotive",
            "source_job_id": "demo-rm-106",
            "company": "LoneStar Grid",
            "title": "Staff Data Scientist",
            "location": "Houston, TX",
            "is_remote": False,
            "url": "https://remotive.com/remote-jobs/data/lonestar-grid-106",
            "salary_min": 165000,
            "salary_max": 198000,
            "salary_currency": "USD",
            "salary_period": "year",
            "contact_email": "hiring@lonestargrid.com",
            "posted_at": days_ago(2),
            "description": (
                "Lead energy load forecasting and anomaly detection models across ERCOT nodes using "
                "Python, PyTorch, TensorFlow, Time Series modeling, Statistics, SQL, Spark, and GCP "
                "BigQuery. Mentor a team of 4 data scientists and deploy reproducible pipelines with "
                "Docker, Kubernetes, and MLflow. Full health insurance, 401k, equity, and PTO."
            ),
        },
        {
            "source": "lever",
            "source_job_id": "demo-lv-107",
            "company": "Cartograph Analytics",
            "title": "Product Analyst",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://jobs.lever.co/cartograph/107",
            "salary_min": 96000,
            "salary_max": 118000,
            "salary_currency": "USD",
            "salary_period": "year",
            "contact_email": "people@cartographanalytics.com",
            "posted_at": days_ago(7),
            "description": (
                "Partner with product managers on activation funnels, cohort retention, and A/B Testing "
                "roadmap decisions. Daily stack includes SQL, BigQuery, dbt, Looker, Tableau, Python, "
                "pandas, and Statistics. You will present experiment readouts every quarter and help "
                "define north-star metrics. Benefits: health insurance, dental, vision, 401k, equity."
            ),
        },
        {
            "source": "arbeitnow",
            "source_job_id": "demo-ab-108",
            "company": "DuckScale Labs",
            "title": "Data Platform Engineer",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://www.arbeitnow.com/jobs/duckscale-platform-108",
            "salary_min": 150000,
            "salary_max": 185000,
            "salary_currency": "USD",
            "salary_period": "year",
            "posted_at": days_ago(9),
            "description": (
                "Build low-latency analytical infrastructure combining DuckDB, Apache Iceberg, Python, "
                "Polars, SQL, Dagster, AWS, Docker, Kubernetes, and Terraform. Collaborate directly with "
                "a team of 8 engineers to optimize warehouse costs, query latency, and ETL/ELT reliability. "
                "Benefits include equity, 401(k), health insurance, and PTO."
            ),
        },
        {
            "source": "usajobs",
            "source_job_id": "demo-usa-109",
            "company": "U.S. Air Force - JBSA",
            "title": "Data Scientist",
            "location": "San Antonio, TX",
            "is_remote": False,
            "url": "https://www.usajobs.gov/job/demo-109",
            "salary_min": 108000,
            "salary_max": 139000,
            "salary_currency": "USD",
            "salary_period": "year",
            "posted_at": days_ago(11),
            "description": (
                "Support mission readiness modeling, predictive maintenance Time Series analysis, and "
                "NLP text classification using Python, R, SQL, scikit-learn, Statistics, Databricks, "
                "and Azure. Report findings to senior stakeholders and maintain documented Git repos. "
                "Federal benefits include health insurance, retirement plan, and paid leave."
            ),
        },
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-110",
            "company": "Canyon Commerce",
            "title": "Data Engineer",
            "location": "Dallas, TX",
            "is_remote": False,
            "url": "https://boards.greenhouse.io/canyoncommerce/jobs/110",
            "salary_min": 122000,
            "salary_max": 148000,
            "salary_currency": "USD",
            "salary_period": "year",
            "contact_email": "talent@canyoncommerce.com",
            "posted_at": days_ago(10),
            "description": (
                "Design batch and streaming order pipelines using Python, SQL, Spark, Kafka, Airflow, "
                "Redshift, AWS, and dbt. Maintain Data Modeling standards and automated Data Quality "
                "monitors for finance and marketing teams. First 30 days focused on migrating legacy "
                "PostgreSQL extracts. Full health insurance, dental, vision, 401k, and bonus."
            ),
        },
        {
            "source": "remotive",
            "source_job_id": "demo-rm-111",
            "company": "Pecan Insights",
            "title": "Marketing Analyst",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://remotive.com/remote-jobs/data/pecan-insights-111",
            "salary_min": 82000,
            "salary_max": 99000,
            "salary_currency": "USD",
            "salary_period": "year",
            "posted_at": days_ago(4),
            "description": (
                "Measure paid acquisition ROI, attribution cohorts, and campaign funnel KPIs using SQL, "
                "Tableau, Power BI, Excel, and Python. Collaborate with growth stakeholders on weekly "
                "experiments and A/B Testing readouts. Snowflake and dbt experience is a plus. "
                "Includes 401k, health insurance, dental, and PTO."
            ),
        },
        {
            "source": "lever",
            "source_job_id": "demo-lv-112",
            "company": "VectorBench AI",
            "title": "Applied Scientist",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://jobs.lever.co/vectorbench/112",
            "salary_min": 158000,
            "salary_max": 195000,
            "salary_currency": "USD",
            "salary_period": "year",
            "posted_at": days_ago(12),
            "description": (
                "Train and evaluate LLMs, retrieval-augmented NLP pipelines, and ranking models using "
                "Python, PyTorch, scikit-learn, SQL, GCP, BigQuery, Docker, and Kubernetes. Partner with "
                "engineering on latency benchmarks and offline evaluation datasets in Git and CI/CD. "
                "Includes equity, 401(k), health insurance, and PTO."
            ),
        },
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-113",
            "company": "Bluebonnet Bank",
            "title": "Data Analyst",
            "location": "San Antonio, TX",
            "is_remote": False,
            "url": "https://boards.greenhouse.io/bluebonnetbank/jobs/113",
            "salary_min": 76000,
            "salary_max": 94000,
            "salary_currency": "USD",
            "salary_period": "year",
            "posted_at": days_ago(13),
            "description": (
                "Build credit portfolio monitoring dashboards, variance reports, and SQL queries across "
                "Snowflake and SQL Server. Tools used daily include Power BI, Excel, SQL, Python, and "
                "Tableau. Partner with risk stakeholders and report to the VP of Analytics. Benefits "
                "include 401k match, health insurance, bonus, dental, and vision."
            ),
        },
        # --- MODERATE RISK (missing salary / aged / partial ambiguity) ---
        {
            "source": "arbeitnow",
            "source_job_id": "demo-ab-201",
            "company": "Mesa Retail Group",
            "title": "Business Intelligence Analyst",
            "location": "Dallas, TX",
            "is_remote": False,
            "url": "https://www.arbeitnow.com/jobs/mesa-retail-bi-201",
            "posted_at": days_ago(38),
            "description": (
                "Maintain executive Power BI and Tableau dashboards for merchandising and supply chain "
                "teams. Write SQL queries against Azure SQL and Excel models, coordinate quarterly KPI "
                "reviews with stakeholders, and assist with ETL/ELT documentation. Great team player "
                "needed in a fast-paced environment."
            ),
        },
        {
            "source": "remotive",
            "source_job_id": "demo-rm-202",
            "company": "Sunbelt SaaS",
            "title": "Data Scientist",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://remotive.com/remote-jobs/data/sunbelt-saas-ds-202",
            "posted_at": days_ago(44),
            "description": (
                "Develop churn prediction models and customer segmentation using Python, SQL, pandas, "
                "NumPy, scikit-learn, XGBoost, and Statistics. Deploy models to AWS and communicate "
                "insights via Tableau and Looker. Collaborate with product stakeholders on A/B Testing "
                "and quarterly roadmaps."
            ),
        },
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-203",
            "company": "RedRiver Insurance",
            "title": "Data Engineer",
            "location": "Austin, TX",
            "is_remote": False,
            "url": "https://boards.greenhouse.io/redriverinsurance/jobs/203",
            "salary_min": 65000,
            "salary_max": 195000,
            "salary_currency": "USD",
            "salary_period": "year",
            "posted_at": days_ago(35),
            "description": (
                "Build and optimize policy data pipelines using SQL, Python, Spark, Databricks, Azure, "
                "and Airflow. Work closely with actuarial stakeholders on Data Modeling and ETL/ELT "
                "automation. Maintain CI/CD pipelines in Git and monitor warehouse SLAs."
            ),
        },
        {
            "source": "lever",
            "source_job_id": "demo-lv-204",
            "company": "Frontier BioData",
            "title": "Data Scientist",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://jobs.lever.co/frontierbiodata/204",
            "posted_at": days_ago(24),
            "description": (
                "Apply Statistics, R, Python, SQL, PyTorch, and scikit-learn to genomic and clinical "
                "datasets. Support reproducibility with Docker, Linux, and Git on AWS. Experience with "
                "NLP and pandas is preferred."
            ),
        },
        {
            "source": "arbeitnow",
            "source_job_id": "demo-ab-205",
            "company": "Trinity Logistics",
            "title": "Reporting Analyst",
            "location": "San Antonio, TX",
            "is_remote": False,
            "url": "https://www.arbeitnow.com/jobs/trinity-logistics-205",
            "salary_min": 62000,
            "salary_max": 76000,
            "salary_currency": "USD",
            "salary_period": "year",
            "posted_at": days_ago(41),
            "description": (
                "Create recurring SQL, Excel, and Power BI reports tracking lane profitability and "
                "carrier on-time performance. Support finance stakeholders and identify data quality "
                "issues inside our MySQL and Snowflake databases."
            ),
        },
        # --- ELEVATED / HIGH GHOST RISK: EXACT REPOST + NEAR-DUPLICATE + CHRONIC AGE ---
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-301",
            "company": "Evergreen Cloud Corp",
            "title": "Data Engineer",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://boards.greenhouse.io/evergreencloud/jobs/301",
            "posted_at": days_ago(95),
            "description": base_evergreen_de,
        },
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-302",
            "company": "Evergreen Cloud Corp",
            "title": "Data Engineer (Pipeline)",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://boards.greenhouse.io/evergreencloud/jobs/302",
            "posted_at": days_ago(62),
            "description": base_evergreen_de,  # Exact SHA-256 hash repost!
        },
        {
            "source": "lever",
            "source_job_id": "demo-lv-303",
            "company": "Evergreen Cloud Corp",
            "title": "Data Engineer - Core",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://jobs.lever.co/evergreencloud/303",
            "posted_at": days_ago(33),
            "description": near_dup_de_v2,  # Near-duplicate TF-IDF repost!
        },
        {
            "source": "remotive",
            "source_job_id": "demo-rm-304",
            "company": "Vanguardia Staffing",
            "title": "Junior Data Analyst - Entry Level",
            "location": "San Antonio, TX (Remote)",
            "is_remote": True,
            "url": "https://remotive.com/remote-jobs/data/vanguardia-jr-da-304",
            "posted_at": days_ago(68),
            "description": (
                "Exciting opportunity for a rockstar self-starter to join our dynamic team in a "
                "fast-paced environment! Must wear many hats and hit the ground running with "
                "competitive compensation and other duties as assigned. Candidates must have at least "
                "5+ years of experience with SQL, Tableau, Power BI, Python, Snowflake, and dbt."
            ),
        },
        {
            "source": "arbeitnow",
            "source_job_id": "demo-ab-305",
            "company": "Nexus Horizon LLC",
            "title": "Data Analyst",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://www.arbeitnow.com/jobs/nexus-horizon-305",
            "contact_email": "hiring.nexusteam2026@gmail.com",
            "posted_at": days_ago(72),
            "description": (
                "Looking for a data rockstar and Excel guru to join our dynamic team! Fast-paced "
                "environment, wear many hats, results-driven team player, unlimited earning potential. "
                "Immediate start. Message us on WhatsApp or email hiring.nexusteam2026@gmail.com to apply."
            ),
        },
        {
            "source": "remotive",
            "source_job_id": "demo-rm-306",
            "company": "Apex Synergy Analytics",
            "title": "Data Scientist",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://careers-apexsynergy.xyz/jobs/data-scientist-306",
            "contact_email": "recruit@fast-placement-hub.xyz",
            "posted_at": days_ago(48),
            "description": (
                "Work hard play hard with our synergy-driven unicorn AI squad! No experience needed, "
                "easy money, immediate start, competitive compensation. Send your resume on Telegram "
                "to get fast-tracked. Must be passionate about Python, LLMs, and ML."
            ),
        },
        {
            "source": "greenhouse",
            "source_job_id": "demo-gh-307",
            "company": "LoneStar Talent Solutions",
            "title": "Entry-Level Data Engineer",
            "location": "Austin, TX",
            "is_remote": False,
            "url": "https://boards.greenhouse.io/lonestartalent/jobs/307",
            "posted_at": days_ago(92),
            "contact_email": "recruiter@unrelated-agency.com",
            "description": (
                "Seeking an entry-level data ninja for a fast-paced environment where you wear many hats. "
                "Minimum of 6 years of experience required across AWS, Snowflake, Spark, Kafka, Airflow, "
                "Python, SQL, and Kubernetes. Competitive compensation, other duties as assigned."
            ),
        },
        {
            "source": "lever",
            "source_job_id": "demo-lv-308",
            "company": "Skyline Data Partners",
            "title": "Senior Analytics Engineer",
            "location": "Remote US",
            "is_remote": True,
            "url": "https://jobs.lever.co/skylinedata/308",
            "posted_at": days_ago(112),
            "description": (
                "We are always looking for talented analytics engineers. SQL, dbt, Snowflake, Looker, "
                "and Python experience helpful. Fast-paced environment, dynamic team, competitive "
                "compensation, self-starter attitude."
            ),
        },
    ]

    return records
