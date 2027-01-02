"""Config-driven Resume Fit scoring (0–100) using config/my_profile.yaml."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from pipeline.filters import (
    EXP_BUCKET_FIRST_JOB,
    EXP_BUCKET_JUNIOR,
    EXP_BUCKET_MID,
    EXP_BUCKET_SENIOR,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PROFILE_PATH = REPO_ROOT / "config" / "my_profile.yaml"

# Normalize profile skill labels and extracted canonical labels to a shared comparison key.
_SKILL_ALIASES: dict[str, str] = {
    "etl": "etl/elt",
    "elt": "etl/elt",
    "sklearn": "scikit-learn",
    "scikit learn": "scikit-learn",
    "postgres": "postgresql",
    "rest apis": "rest api",
    "restful api": "rest api",
    "data viz": "data visualization",
    "html": "html/css",
    "css": "html/css",
    "html5": "html/css",
    "css3": "html/css",
    "tfidf": "tf-idf",
    "kmeans": "k-means",
    "powerbi": "power bi",
}

_FALLBACK_PROFILE: dict[str, Any] = {
    "core_skills": [
        "Python", "SQL", "R", "Pandas", "NumPy", "Scikit-learn",
        "Excel", "Data Visualization", "Statistics", "Git",
    ],
    "anchor_skills": ["Python", "SQL", "R"],
    "secondary_skills": [
        "TensorFlow", "Keras", "Matplotlib", "Seaborn", "NLP", "TF-IDF", "K-Means",
        "Java", "Go", "C", "JavaScript", "HTML/CSS", "MySQL", "FastAPI",
        "REST API", "Linux", "Power BI", "Tableau", "ETL", "Jupyter",
    ],
    "support_noise": {
        "toggle_default_hide": True,
        "exempt_skills": ["Python", "SQL", "R"],
        "title_patterns": [
            r"\bhelp\s*desk\b",
            r"\bservice\s*desk\b",
            r"\bdesktop\s+support\b",
            r"\bcall\s+center\b",
            r"\bgeek\s+squad\b",
            r"\bcustomer\s+support\b(?!.*\bengineer\b)",
        ],
    },
    "weights": {},
}

_TARGET_TITLE_PATTERNS: list[re.Pattern[str]] = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bbusiness\s+analyst\b",
        r"\bbusiness\s+intelligence\b|\bbi\s+(?:analyst|developer|engineer)\b",
        r"\breporting\s+analyst\b",
        r"\boperations\s+analyst\b|\bops\s+analyst\b",
        r"\bdata\s+(?:quality|governance|management|integrity|steward)\b",
        r"\bproduct\s+analyst\b",
        r"\bquantitative\s+(?:analyst|researcher)\b|\bquant\s+analyst\b|\brisk\s+analyst\b",
        r"\b(?:database|sql)\s+(?:analyst|developer|engineer)\b",
        r"\bsystems?\s+analyst\b",
        r"\b(?:junior|jr\.?|associate|entry[\s-]?level|new\s+grad(?:uate)?)\s+(?:software|data|bi|business|qa|test|systems?)\s+(?:developer|engineer|analyst)\b",
        r"\b(?:software|data|analytics|qa|test\s+automation)\s+(?:engineer|developer)\b",
        r"\b(?:technical|solutions?)\s+analyst\b",
        r"\bresearch\s+analyst\b",
        r"\bdata\s+(?:analyst|scientist|engineer)\b",
        r"\banalytics\s+engineer\b",
        r"\binsights\s+analyst\b|\bdecision\s+analyst\b",
    )
]

_SENIOR_TITLE_RE = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|lead|director|vp|vice\s+president|head\s+of|manager|architect)\b",
    re.IGNORECASE,
)


def _norm_skill(label: str) -> str:
    key = re.sub(r"\s+", " ", str(label or "").strip().lower())
    return _SKILL_ALIASES.get(key, key)


def load_profile(profile_path: str | Path | None = None) -> dict[str, Any]:
    """Load config/my_profile.yaml, falling back to built-in defaults if missing."""
    path = Path(profile_path) if profile_path else DEFAULT_PROFILE_PATH
    if not path.exists():
        return dict(_FALLBACK_PROFILE)
    with path.open("r", encoding="utf-8") as fh:
        loaded = yaml.safe_load(fh) or {}
    merged = dict(_FALLBACK_PROFILE)
    merged.update(loaded)
    return merged


class ProfileMatcher:
    """Computes Resume Fit Score (0–100), matched skills, reason string, and support-noise flag."""

    def __init__(self, profile: dict[str, Any] | None = None) -> None:
        cfg = profile if profile is not None else load_profile()
        self.profile = cfg

        self.core_skills: list[tuple[str, str]] = [
            (str(s).strip(), _norm_skill(s))
            for s in cfg.get("core_skills", [])
            if str(s).strip()
        ]
        self.secondary_skills: list[tuple[str, str]] = [
            (str(s).strip(), _norm_skill(s))
            for s in cfg.get("secondary_skills", [])
            if str(s).strip()
        ]
        self.anchor_keys: set[str] = {
            _norm_skill(s) for s in cfg.get("anchor_skills", ["Python", "SQL", "R"])
        }

        noise_cfg = cfg.get("support_noise", {}) or {}
        self.support_exempt_keys: set[str] = {
            _norm_skill(s) for s in noise_cfg.get("exempt_skills", ["Python", "SQL", "R"])
        }
        self.support_patterns: list[re.Pattern[str]] = [
            re.compile(p, re.IGNORECASE)
            for p in noise_cfg.get("title_patterns", _FALLBACK_PROFILE["support_noise"]["title_patterns"])
        ]
        self.weights: dict[str, float] = {
            "core_skill_points": 11,
            "core_skill_cap": 52,
            "anchor_bonus_each": 5,
            "anchor_bonus_cap": 14,
            "secondary_skill_points": 4,
            "secondary_skill_cap": 22,
            "target_title_bonus": 8,
            "first_job_boost": 10,
            "junior_boost": 6,
            "unspecified_exp_adj": 0,
            "mid_exp_penalty": -14,
            "senior_exp_penalty": -26,
            "grad_degree_penalty": -20,
            "support_noise_penalty": -28,
        }
        for k, v in (cfg.get("weights", {}) or {}).items():
            if v is not None:
                self.weights[k] = float(v)

    def _is_support_noise_title(self, title: str, matched_keys: set[str]) -> bool:
        """Return True for Tier-1 IT Help Desk / Desktop / Call Center / non-tech support unless exempted."""
        t = (title or "").strip()
        if not t:
            return False
        if not any(pat.search(t) for pat in self.support_patterns):
            return False
        # Exempt if the posting explicitly mentions Python, SQL, or R
        if matched_keys & self.support_exempt_keys:
            return False
        return True

    def score_job(self, job: dict[str, Any]) -> dict[str, Any]:
        """Score a single job dict against the configured resume profile."""
        title = str(job.get("title") or "")
        raw_skills = job.get("skills") or []
        job_skill_keys = {_norm_skill(s) for s in raw_skills if s}

        matched_core = [label for label, key in self.core_skills if key in job_skill_keys]
        matched_secondary = [label for label, key in self.secondary_skills if key in job_skill_keys]
        matched_keys = {_norm_skill(s) for s in (*matched_core, *matched_secondary)}
        # Include any raw extracted skills when checking anchor/exempt status
        all_matched_keys = matched_keys | job_skill_keys

        # 1. Core skill overlap + anchor boost (Python / SQL / R)
        w = self.weights
        core_pts = min(len(matched_core) * w["core_skill_points"], w["core_skill_cap"])
        anchor_hits = [label for label, key in self.core_skills if key in self.anchor_keys and key in all_matched_keys]
        anchor_pts = min(len(anchor_hits) * w["anchor_bonus_each"], w["anchor_bonus_cap"])

        # 2. Secondary / bonus skill overlap
        sec_pts = min(len(matched_secondary) * w["secondary_skill_points"], w["secondary_skill_cap"])

        # 3. Target role family title bonus
        title_bonus = w["target_title_bonus"] if any(pat.search(title) for pat in _TARGET_TITLE_PATTERNS) else 0.0

        # 4. Experience accessibility boost / penalty
        exp_bucket = str(job.get("exp_bucket") or "Unspecified")
        min_years = job.get("min_years_exp")
        is_senior_title = bool(_SENIOR_TITLE_RE.search(title))
        exp_adj = 0.0
        if exp_bucket == EXP_BUCKET_SENIOR or is_senior_title or (min_years is not None and int(min_years) >= 5):
            exp_adj = w["senior_exp_penalty"]
        elif exp_bucket == EXP_BUCKET_MID or (min_years is not None and int(min_years) >= 3):
            exp_adj = w["mid_exp_penalty"]
        elif exp_bucket == EXP_BUCKET_FIRST_JOB:
            exp_adj = w["first_job_boost"]
        elif exp_bucket == EXP_BUCKET_JUNIOR:
            exp_adj = w["junior_boost"]
        else:
            exp_adj = w["unspecified_exp_adj"]

        # 5. Grad-degree-only penalty (PhD / Master's required without BS option)
        is_grad_only = bool(job.get("is_grad_degree_only") or job.get("degree_level"))
        grad_adj = w["grad_degree_penalty"] if is_grad_only else 0.0

        # 6. Tier-1 Help Desk / non-technical support soft deprioritization
        is_support_noise = self._is_support_noise_title(title, all_matched_keys)
        noise_adj = w["support_noise_penalty"] if is_support_noise else 0.0

        # Base score starts at 8 only if it's a target title; skill overlap drives 0–100.
        raw_score = core_pts + anchor_pts + sec_pts + title_bonus + exp_adj + grad_adj + noise_adj
        final_score = int(max(0, min(100, round(raw_score))))

        # Build concise display reason string (core skills first so SQL/Python/R lead)
        ordered_display = matched_core + [s for s in matched_secondary if s not in matched_core]
        if ordered_display:
            preview = ", ".join(ordered_display[:6])
            extra = len(ordered_display) - 6
            suffix = f" (+{extra} more)" if extra > 0 else ""
            fit_reason = f"Matched: {preview}{suffix}"
        elif title_bonus > 0:
            fit_reason = "Title match · no core skills detected"
        else:
            fit_reason = "No profile skills matched"

        if is_support_noise:
            fit_reason = f"Tier-1 support role · {fit_reason}"

        return {
            "resume_fit_score": final_score,
            "matched_core_skills": matched_core,
            "matched_secondary_skills": matched_secondary,
            "matched_skills": ordered_display,
            "fit_reason": fit_reason,
            "is_support_noise": is_support_noise,
        }


def score_profile_matches(
    jobs: list[dict[str, Any]],
    profile_path: str | Path | None = None,
    profile: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Enrich every job dict in-place with resume_fit_score, matched skills, fit_reason, and is_support_noise."""
    matcher = ProfileMatcher(profile if profile is not None else load_profile(profile_path))
    for job in jobs:
        res = matcher.score_job(job)
        job.update(res)
    return jobs
