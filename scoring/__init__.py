"""Ghost & Scam Risk Scoring and Skill Extraction package."""

from scoring.ghost_score import detect_near_duplicates, score_job, score_jobs
from scoring.skills import aggregate_skills_by_role, extract_skills

__all__ = [
    "detect_near_duplicates",
    "score_job",
    "score_jobs",
    "extract_skills",
    "aggregate_skills_by_role",
]
