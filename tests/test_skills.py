"""Unit tests for Skill Extractor accuracy and role-family aggregation."""

from __future__ import annotations

from scoring.skills import aggregate_skills_by_role, extract_skills


def test_extract_skills_matches_core_data_stack():
    text = (
        "Experience with Python, SQL, dbt Core, Apache Airflow, Snowflake, BigQuery, "
        "PySpark, AWS, Azure, Power BI, Tableau, scikit-learn, PyTorch, CI/CD, and A/B testing."
    )
    skills = extract_skills(text)
    expected = {
        "Python",
        "SQL",
        "dbt",
        "Airflow",
        "Snowflake",
        "BigQuery",
        "Spark",
        "AWS",
        "Azure",
        "Power BI",
        "Tableau",
        "scikit-learn",
        "PyTorch",
        "CI/CD",
        "A/B Testing",
    }
    assert expected.issubset(set(skills))


def test_extract_skills_avoids_false_positives_for_r_and_go():
    plain_english = (
        "We are good at running regular reviews and want to go further with our growth goals. "
        "Reach out for reliable roles where you read reports regularly."
    )
    skills = extract_skills(plain_english)
    assert "R" not in skills
    assert "Go" not in skills


def test_extract_skills_detects_real_r_and_go():
    tech_text = "Strong proficiency in Python, R, and Go services for backend analytics pipelines."
    skills = extract_skills(tech_text)
    assert "Python" in skills
    assert "R" in skills
    assert "Go" in skills


def test_aggregate_skills_by_role_computes_counts_and_percentages():
    jobs = [
        {"role_family": "DA", "skills": ["SQL", "Tableau", "Excel"]},
        {"role_family": "DA", "skills": ["SQL", "Power BI"]},
        {"role_family": "DE", "skills": ["SQL", "Python", "dbt", "Snowflake"]},
        {"role_family": "DS", "skills": ["Python", "PyTorch", "SQL"]},
    ]
    agg = aggregate_skills_by_role(jobs, top_n=5)
    by_skill = {row["skill"]: row for row in agg}

    assert by_skill["SQL"]["total"] == 4
    assert by_skill["SQL"]["counts"]["DA"] == 2
    assert by_skill["SQL"]["pct"]["DA"] == 100.0
    assert by_skill["Python"]["total"] == 2
    assert by_skill["Python"]["counts"]["DE"] == 1
    assert by_skill["Python"]["pct"]["DS"] == 100.0
