"""Boundary-safe skill extraction and role-family demand aggregation."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from typing import Any

# Canonical skill name -> list of case-insensitive regex patterns.
# Carefully crafted to avoid false positives (e.g., "Go", "R", "C").
SKILL_PATTERNS: dict[str, list[str]] = {
    # Core Languages
    "Python": [r"\bpython\b"],
    "SQL": [r"\bsql\b", r"\bpl/sql\b", r"\bt-sql\b", r"\bpostgres(?:ql)?\b", r"\bmysql\b"],
    "R": [r"(?:^|[\s,;/(\[])R(?:[\s,;/)+\]]|$)"],
    "Scala": [r"\bscala\b"],
    "Go": [r"\b[Gg]olang\b", r"\b(?:Go|go\s+language|Go\s+language)\s+(?:programming|services|apis?|engineers?|developers?|backend)\b", r"(?:,\s*|\band\s+)Go(?:\s*,|\s+or\b|\s+and\b|\s*$)"],
    "TypeScript": [r"\btypescript\b"],
    "Java": [r"\bjava\b(?!script)"],
    "JavaScript": [r"\bjavascript\b", r"\becmascript\b"],
    "C": [
        r"\bC\s*/\s*C\+\+",
        r"(?:^|[\s,;/(\[])C(?:\s*,|\s*/|\s+and\b|\s+or\b|\s*\+|\s+programming\b|\s+language\b)",
    ],
    "HTML/CSS": [r"\bhtml\s*/?\s*css\b", r"\bhtml5?\b", r"\bcss3?\b"],
    "Bash": [r"\bbash\b", r"\bshell\s+script(?:ing)?\b"],
    # APIs & Frameworks
    "FastAPI": [r"\bfastapi\b"],
    "REST API": [r"\brest(?:ful)?\s+apis?\b", r"\brest\s+services?\b", r"\bweb\s+apis?\b"],
    # Transformation & Orchestration
    "dbt": [r"\bdbt(?:\s+core|\s+cloud)?\b"],
    "Airflow": [r"\b(?:apache\s+)?airflow\b"],
    "Dagster": [r"\bdagster\b"],
    "Prefect": [r"\bprefect\b"],
    "ETL/ELT": [r"\betl\b", r"\belt\b"],
    "Data Modeling": [r"\bdata\s+model(?:ing|ling)\b", r"\bdimensional\s+model(?:ing|ling)\b", r"\bstar\s+schema\b"],
    "Data Quality": [r"\bdata\s+quality\b", r"\bgreat\s+expectations\b", r"\bsoda\b", r"\bmonte\s+carlo\b"],
    # Warehouses, Lakes & Databases
    "Snowflake": [r"\bsnowflake\b"],
    "BigQuery": [r"\bbigquery\b"],
    "Redshift": [r"\bredshift\b"],
    "Databricks": [r"\bdatabricks\b"],
    "Spark": [r"\b(?:apache\s+)?spark\b", r"\bpyspark\b"],
    "Kafka": [r"\b(?:apache\s+)?kafka\b"],
    "Flink": [r"\b(?:apache\s+)?flink\b"],
    "DuckDB": [r"\bduckdb\b"],
    "Iceberg": [r"\b(?:apache\s+)?iceberg\b", r"\bdelta\s+lake\b"],
    "PostgreSQL": [r"\bpostgres(?:ql)?\b"],
    "MySQL": [r"\bmysql\b"],
    "MongoDB": [r"\bmongodb\b"],
    # Cloud & DevOps
    "AWS": [r"\baws\b", r"\bamazon\s+web\s+services\b"],
    "Azure": [r"\bazure\b"],
    "GCP": [r"\bgcp\b", r"\bgoogle\s+cloud(?:\s+platform)?\b"],
    "Docker": [r"\bdocker\b"],
    "Kubernetes": [r"\bkubernetes\b", r"\bk8s\b"],
    "Terraform": [r"\bterraform\b"],
    "Git": [r"\bgit\b", r"\bgithub\b", r"\bgitlab\b"],
    "CI/CD": [r"\bci\s*/\s*cd\b", r"\bgithub\s+actions\b"],
    "Linux": [r"\blinux\b"],
    # BI & Analytics
    "Power BI": [r"\bpower\s*bi\b"],
    "Tableau": [r"\btableau\b"],
    "Looker": [r"\blooker(?:\s+studio)?\b"],
    "Excel": [r"\b(?:microsoft\s+)?excel\b"],
    "Data Visualization": [r"\bdata\s+visuali[sz]ation\b", r"\bdata\s+viz\b", r"\bdashboards?\s+and\s+visuali[sz]ations?\b"],
    "Sigma": [r"\bsigma\s+computing\b"],
    "Superset": [r"\b(?:apache\s+)?superset\b"],
    "Metabase": [r"\bmetabase\b"],
    # Data Science & ML
    "pandas": [r"\bpandas\b"],
    "Polars": [r"\bpolars\b"],
    "NumPy": [r"\bnumpy\b"],
    "Matplotlib": [r"\bmatplotlib\b"],
    "Seaborn": [r"\bseaborn\b"],
    "Jupyter": [r"\bjupyter(?:\s+notebooks?|\s+lab)?\b"],
    "scikit-learn": [r"\bscikit[\s-]learn\b", r"\bsklearn\b"],
    "PyTorch": [r"\bpytorch\b"],
    "TensorFlow": [r"\btensorflow\b"],
    "Keras": [r"\bkeras\b"],
    "XGBoost": [r"\bxgboost\b"],
    "LightGBM": [r"\blightgbm\b"],
    "MLflow": [r"\bmlflow\b"],
    "LLMs": [r"\bllms?\b", r"\blarge\s+language\s+models?\b", r"\bgenerative\s+ai\b", r"\bgen\s*ai\b"],
    "NLP": [r"\bnlp\b", r"\bnatural\s+language\s+processing\b"],
    "TF-IDF": [r"\btf[\s-]?idf\b"],
    "K-Means": [r"\bk[\s-]?means\b"],
    "Statistics": [r"\bstatistics\b", r"\bstatistical\s+model(?:ing|ling)\b", r"\bhypothesis\s+testing\b", r"\bregression\b"],
    "A/B Testing": [r"\ba\s*/\s*b\s+test(?:ing|s)?\b", r"\bexperimentation\b"],
    "Time Series": [r"\btime[\s-]series\b", r"\bforecasting\b"],
}

# Skills requiring case-sensitive matching to avoid false positives on plain English words.
_CASE_SENSITIVE_SKILLS = {"R", "Go", "C"}

_COMPILED_PATTERNS: dict[str, list[re.Pattern[str]]] = {
    skill: [
        re.compile(pat, 0 if skill in _CASE_SENSITIVE_SKILLS else re.IGNORECASE)
        for pat in patterns
    ]
    for skill, patterns in SKILL_PATTERNS.items()
}


def extract_skills(text: str) -> list[str]:
    """Return a sorted list of canonical skill names mentioned in job text."""
    if not text:
        return []
    found: set[str] = set()
    for skill, compiled_list in _COMPILED_PATTERNS.items():
        if any(pat.search(text) for pat in compiled_list):
            found.add(skill)
    return sorted(found)


def aggregate_skills_by_role(
    jobs: list[dict[str, Any]],
    top_n: int = 15,
    primary_roles: tuple[str, ...] = ("DA", "DE", "DS"),
) -> list[dict[str, Any]]:
    """Aggregate skill frequencies across role families for dashboard visualization."""
    total_counts: Counter[str] = Counter()
    role_counts: dict[str, Counter[str]] = defaultdict(Counter)
    role_totals: Counter[str] = Counter()

    for job in jobs:
        role = str(job.get("role_family", "")).upper()
        skills = job.get("skills") or []
        role_totals[role] += 1
        for skill in set(skills):
            total_counts[skill] += 1
            role_counts[role][skill] += 1

    results: list[dict[str, Any]] = []
    for skill, total in total_counts.most_common(top_n):
        row: dict[str, Any] = {
            "skill": skill,
            "total": total,
            "counts": {},
            "pct": {},
        }
        for role in (*primary_roles, "AE"):
            count = role_counts[role][skill]
            denom = role_totals[role]
            row["counts"][role] = count
            row["pct"][role] = round((count / denom) * 100, 1) if denom else 0.0
        results.append(row)
    return results
