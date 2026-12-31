"""Deterministic, explainable Ghost & Scam Risk Scoring (0-100) with TF-IDF repost detection."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from pipeline.filters import extract_experience_info
from pipeline.models import NormalizedJob, RiskReason, RiskTier

FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "yahoo.com",
    "hotmail.com",
    "outlook.com",
    "protonmail.com",
    "proton.me",
    "aol.com",
    "icloud.com",
    "mail.com",
    "gmx.com",
    "ymail.com",
}

SUSPICIOUS_TLDS = {
    ".xyz",
    ".top",
    ".click",
    ".loan",
    ".work",
    ".zip",
    ".gq",
    ".tk",
    ".ml",
    ".cf",
    ".buzz",
    ".rest",
}

BOILERPLATE_PHRASES = (
    "fast-paced environment",
    "fast paced environment",
    "wear many hats",
    "rockstar",
    "ninja",
    "guru",
    "wizard",
    "self-starter",
    "self starter",
    "hit the ground running",
    "synergy",
    "dynamic team",
    "work hard play hard",
    "unlimited earning potential",
    "immediate start",
    "competitive compensation",
    "other duties as assigned",
    "must be passionate",
    "results-driven",
    "team player",
    "unicorn",
    "exciting opportunity",
    "no experience needed",
    "easy money",
)

CONCRETE_SIGNAL_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(?:sql|python|dbt|airflow|snowflake|bigquery|redshift|spark|kafka|duckdb|tableau|power\s*bi|looker|pytorch|tensorflow|scikit[\s-]learn)\b",
        r"\b(?:pipeline|warehouse|dashboard|forecast|experiment|a/b test|etl|elt|stakeholder|kpi|metric|model|schema|cohort|retention)\b",
        r"\b(?:team of \d+|report(?:s|ing)? to|collaborat\w+ with|first \d+ days|quarter|roadmap)\b",
        r"\b(?:401k|401\(k\)|equity|bonus|pto|health insurance|dental|vision)\b",
    )
]

ENTRY_LEVEL_TITLE_RE = re.compile(
    r"\b(?:entry[\s-]?level|junior|jr\.?|associate|new\s+grad(?:uate)?|intern|early[\s-]?career|graduate)\b",
    re.IGNORECASE,
)

YEARS_EXPERIENCE_RE = re.compile(
    r"(?:minimum(?:\s+of)?|at\s+least|require[sd]?\s*)?\b(\d{1,2})\s*(?:\+|to\s*\d{1,2}|-\s*\d{1,2})?\s*\+?\s*years?(?:\s+of)?\s+(?:professional\s+|relevant\s+|hands[\s-]on\s+|industry\s+)?experience",
    re.IGNORECASE,
)

MESSAGING_APP_RE = re.compile(
    r"\b(?:telegram|whatsapp|signal\s+app|text\s+(?:us|me)\s+(?:at|on)|dm\s+(?:us|me)\s+(?:on|for))\b",
    re.IGNORECASE,
)

COMPANY_STOP_TOKENS = {
    "inc",
    "incorporated",
    "llc",
    "ltd",
    "limited",
    "corp",
    "corporation",
    "co",
    "company",
    "group",
    "holdings",
    "technologies",
    "technology",
    "tech",
    "labs",
    "systems",
    "solutions",
    "analytics",
    "data",
    "ai",
    "io",
    "the",
    "and",
    "of",
}


def _normalize_company_tokens(company: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", (company or "").lower())
    filtered = {t for t in tokens if len(t) >= 3 and t not in COMPANY_STOP_TOKENS}
    return filtered if filtered else {t for t in tokens if len(t) >= 3}


def _extract_domain(url_or_email: str, is_email: bool = False) -> str:
    if not url_or_email:
        return ""
    if is_email:
        return url_or_email.split("@", 1)[1].strip().lower() if "@" in url_or_email else ""
    parsed = urlparse(url_or_email)
    return (parsed.hostname or "").lower().removeprefix("www.")


def _has_suspicious_tld(domain: str) -> bool:
    return any(domain.endswith(tld) for tld in SUSPICIOUS_TLDS)


def _extract_max_required_years(text: str) -> int:
    max_years = 0
    for match in YEARS_EXPERIENCE_RE.finditer(text or ""):
        years = int(match.group(1))
        if 0 < years <= 20:
            max_years = max(max_years, years)
    return max_years


def _tier_from_score(score: int, config: dict[str, Any]) -> RiskTier:
    tiers = config.get("tiers", {})
    low_max = int(tiers.get("low_max", 24))
    mod_max = int(tiers.get("moderate_max", 49))
    elev_max = int(tiers.get("elevated_max", 74))
    if score <= low_max:
        return "Low"
    if score <= mod_max:
        return "Moderate"
    if score <= elev_max:
        return "Elevated"
    return "High"


def _title_tokens(title: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", (title or "").lower()))


_GENERIC_ROLE_WORDS = {
    "software",
    "engineer",
    "engineering",
    "developer",
    "data",
    "scientist",
    "science",
    "analyst",
    "analytics",
    "senior",
    "sr",
    "staff",
    "principal",
    "lead",
    "manager",
    "director",
    "associate",
    "junior",
    "jr",
    "intern",
    "internship",
    "remote",
    "us",
    "usa",
    "the",
    "and",
    "for",
    "of",
    "in",
    "to",
    "i",
    "ii",
    "iii",
    "iv",
    "v",
    "1",
    "2",
    "3",
    "4",
}


def _titles_match_closely(title_a: str, title_b: str, min_jaccard: float = 0.55) -> bool:
    """Return True only if two titles represent closely matching roles (not Android vs iOS)."""
    ta = _title_tokens(title_a)
    tb = _title_tokens(title_b)
    if not ta or not tb:
        return False
    if ta == tb:
        return True

    # Check distinguishing domain words (e.g., "android" vs "ios", "security" vs "payments").
    da = ta - _GENERIC_ROLE_WORDS
    db = tb - _GENERIC_ROLE_WORDS
    if da and db and da.isdisjoint(db):
        return False

    jaccard = len(ta & tb) / len(ta | tb)
    return jaccard >= min_jaccard


def _strip_company_boilerplate(jobs: list[dict[str, Any]]) -> list[str]:
    """Remove lines/paragraphs repeated across multiple postings from the same company."""
    by_company_lines: dict[str, dict[str, int]] = {}
    split_descs: list[list[str]] = []

    for job in jobs:
        company = (job.get("company") or "").strip().lower()
        lines = [
            ln.strip()
            for ln in (job.get("description") or "").splitlines()
            if ln.strip()
        ]
        split_descs.append(lines)
        counts = by_company_lines.setdefault(company, {})
        for norm in {re.sub(r"\s+", " ", ln.lower()) for ln in lines if len(ln) >= 40}:
            counts[norm] = counts.get(norm, 0) + 1

    cleaned: list[str] = []
    for job, lines in zip(jobs, split_descs):
        company = (job.get("company") or "").strip().lower()
        counts = by_company_lines.get(company, {})
        # Only strip lines repeated in >=2 postings when company actually has multiple postings.
        kept = [
            ln
            for ln in lines
            if not (len(ln) >= 40 and counts.get(re.sub(r"\s+", " ", ln.lower()), 0) >= 2)
        ]
        # Fall back to original description if stripping removed almost everything (true exact repost!)
        text = "\n".join(kept).strip()
        if len(text.split()) < 15:
            text = job.get("description") or ""
        cleaned.append(text)
    return cleaned


def detect_near_duplicates(
    jobs: list[dict[str, Any]],
    same_company_threshold: float = 0.85,
    cross_company_threshold: float = 0.92,
    max_features: int = 2500,
) -> dict[str, dict[str, Any]]:
    """Detect near-identical descriptions via TF-IDF cosine similarity.

    For same-company postings, strips repeated company boilerplate and requires
    close title similarity so sibling roles (e.g., Android vs iOS) aren't false-flagged.

    Returns a mapping: job_uid -> {"similarity": float, "matched_uid": str,
    "matched_company": str, "same_company": bool}.
    """
    candidates = [j for j in jobs if len((j.get("description") or "").split()) >= 20]
    if len(candidates) < 2:
        return {}

    texts = _strip_company_boilerplate(candidates)
    try:
        vectorizer = TfidfVectorizer(
            stop_words="english",
            max_features=max_features,
            ngram_range=(1, 2),
            sublinear_tf=True,
        )
        matrix = vectorizer.fit_transform(texts)
    except ValueError:
        return {}

    matches: dict[str, dict[str, Any]] = {}

    # Compute similarities per-company (fast and memory-safe even at 5,000+ postings).
    by_company: dict[str, list[int]] = {}
    for idx, job in enumerate(candidates):
        co = (job.get("company") or "").strip().lower()
        by_company.setdefault(co, []).append(idx)

    for co, idxs in by_company.items():
        if len(idxs) < 2:
            continue
        sub_sim = cosine_similarity(matrix[idxs])
        for a_pos, i in enumerate(idxs):
            job = candidates[i]
            uid_i = job["job_uid"]
            hash_i = job.get("description_hash")
            title_i = job.get("title") or ""
            best: dict[str, Any] | None = None
            for b_pos, j in enumerate(idxs):
                if a_pos == b_pos:
                    continue
                other = candidates[j]
                exact_hash = bool(hash_i and hash_i == other.get("description_hash"))
                if not exact_hash and not _titles_match_closely(title_i, other.get("title") or ""):
                    continue
                sim = float(sub_sim[a_pos, b_pos])
                if sim < same_company_threshold:
                    continue
                candidate_info = {
                    "similarity": round(sim, 3),
                    "matched_uid": other["job_uid"],
                    "matched_company": other.get("company", ""),
                    "same_company": True,
                    "exact_hash_match": exact_hash,
                }
                if best is None or sim > best["similarity"]:
                    best = candidate_info
            if best is not None:
                matches[uid_i] = best

    # Light cross-company check only for small batches (<= 400) to avoid giant dense matrices.
    if len(candidates) <= 400:
        full_sim = cosine_similarity(matrix)
        for i, job in enumerate(candidates):
            uid_i = job["job_uid"]
            if uid_i in matches:
                continue
            co_i = (job.get("company") or "").strip().lower()
            hash_i = job.get("description_hash")
            best = None
            for j, other in enumerate(candidates):
                if i == j:
                    continue
                if co_i == (other.get("company") or "").strip().lower():
                    continue
                sim = float(full_sim[i, j])
                if sim < cross_company_threshold:
                    continue
                candidate_info = {
                    "similarity": round(sim, 3),
                    "matched_uid": other["job_uid"],
                    "matched_company": other.get("company", ""),
                    "same_company": False,
                    "exact_hash_match": bool(hash_i and hash_i == other.get("description_hash")),
                }
                if best is None or sim > best["similarity"]:
                    best = candidate_info
            if best is not None:
                matches[uid_i] = best

    return matches


def score_job(
    job: dict[str, Any] | NormalizedJob,
    scoring_config: dict[str, Any] | None = None,
    near_dup_info: dict[str, Any] | None = None,
) -> tuple[int, RiskTier, list[RiskReason]]:
    """Compute a deterministic 0-100 Ghost & Scam Risk Score with itemized reasons."""
    cfg = scoring_config or {}
    age_cfg = cfg.get("age_thresholds", {})
    w = cfg.get("weights", {})

    data = job.model_dump() if isinstance(job, NormalizedJob) else job
    reasons: list[RiskReason] = []

    title = str(data.get("title") or "")
    company = str(data.get("company") or "")
    description = str(data.get("description") or "")
    desc_lower = description.lower()
    words = description.split()
    word_count = len(words)
    days_open = int(data.get("days_open") or 0)
    repost_count = int(data.get("repost_count") or 0)
    salary_min = data.get("salary_min")
    salary_max = data.get("salary_max")
    url = str(data.get("url") or "")
    contact_email = str(data.get("contact_email") or "").strip().lower()

    # 1. Age / staleness / evergreen / multi-year zombie tiers
    stale_days = int(age_cfg.get("stale_days", 30))
    very_stale_days = int(age_cfg.get("very_stale_days", 60))
    chronic_days = int(age_cfg.get("chronic_days", 90))
    evergreen_180_days = int(age_cfg.get("evergreen_180_days", 180))
    zombie_365_days = int(age_cfg.get("zombie_365_days", 365))
    if days_open >= zombie_365_days:
        years = days_open // 365
        reasons.append(
            RiskReason(
                code="age_zombie_365",
                category="age",
                points=int(w.get("age_zombie_365", 76)),
                severity="high",
                explanation=(
                    f"Zombie / Multi-Year Evergreen (365d+): Open for {days_open:,} days "
                    f"({years}y+); likely abandoned, evergreen, or continuously backfilled."
                ),
            )
        )
    elif days_open >= evergreen_180_days:
        reasons.append(
            RiskReason(
                code="age_evergreen_180",
                category="age",
                points=int(w.get("age_evergreen_180", 52)),
                severity="high",
                explanation=(
                    f"Chronic Evergreen (180d+): Open for {days_open} days; may be evergreen or "
                    f"backfilled rather than actively urgent."
                ),
            )
        )
    elif days_open >= chronic_days:
        reasons.append(
            RiskReason(
                code="age_chronic",
                category="age",
                points=int(w.get("age_chronic", 38)),
                severity="high",
                explanation=(
                    f"Stale / Likely Evergreen (90d+): Open for {days_open} days; strong "
                    f"evergreen/ghost signal."
                ),
            )
        )
    elif days_open >= very_stale_days:
        reasons.append(
            RiskReason(
                code="age_very_stale",
                category="age",
                points=int(w.get("age_very_stale", 28)),
                severity="high",
                explanation=(
                    f"Evergreen Risk (60d+): Open for {days_open} days; likely slow backfill or "
                    f"evergreen pipeline."
                ),
            )
        )
    elif days_open > stale_days:
        reasons.append(
            RiskReason(
                code="age_stale",
                category="age",
                points=int(w.get("age_stale", 18)),
                severity="medium",
                explanation=f"Open for {days_open} days (>{stale_days}d threshold).",
            )
        )

    # 2. Reposting & near-duplicate TF-IDF recycling
    if repost_count > 0:
        per_count = int(w.get("exact_repost_per_count", 18))
        cap = int(w.get("exact_repost_cap", 36))
        pts = min(repost_count * per_count, cap)
        reasons.append(
            RiskReason(
                code="exact_repost",
                category="repost",
                points=pts,
                severity="high" if repost_count >= 2 else "medium",
                explanation=f"Identical description hash reposted {repost_count} time(s).",
            )
        )
    if near_dup_info:
        sim = float(near_dup_info.get("similarity", 0.0))
        same_company = bool(near_dup_info.get("same_company", False))
        exact_hash = bool(near_dup_info.get("exact_hash_match", False))
        # Avoid double-penalizing exact same-company hash repost already counted above.
        if same_company and not (exact_hash and repost_count > 0):
            reasons.append(
                RiskReason(
                    code="near_dup_same_company",
                    category="repost",
                    points=int(w.get("near_dup_same_company", 20)),
                    severity="high",
                    explanation=(
                        f"Near-identical description (TF-IDF cosine {sim:.2f}) matches another "
                        f"posting by {company}."
                    ),
                )
            )
        elif not same_company:
            other_co = near_dup_info.get("matched_company") or "another company"
            reasons.append(
                RiskReason(
                    code="near_dup_cross_company",
                    category="repost",
                    points=int(w.get("near_dup_cross_company", 14)),
                    severity="medium",
                    explanation=(
                        f"Template text closely matches a posting from {other_co} "
                        f"(TF-IDF cosine {sim:.2f})."
                    ),
                )
            )

    # 3. Compensation transparency
    if salary_min is None and salary_max is None:
        reasons.append(
            RiskReason(
                code="missing_salary",
                category="compensation",
                points=int(w.get("missing_salary", 12)),
                severity="low",
                explanation="No salary range disclosed in posting.",
            )
        )
    elif salary_min and salary_max and salary_min > 0 and salary_max > salary_min * 2.2:
        reasons.append(
            RiskReason(
                code="wide_salary_band",
                category="compensation",
                points=int(w.get("wide_salary_band", 10)),
                severity="medium",
                explanation=(
                    f"Unusually wide salary band (${salary_min:,.0f}–${salary_max:,.0f}); "
                    f"range exceeds 2.2x spread."
                ),
            )
        )

    # 4. Specificity / boilerplate ratio
    if 0 < word_count < 80:
        reasons.append(
            RiskReason(
                code="short_description",
                category="specificity",
                points=int(w.get("short_description", 10)),
                severity="medium",
                explanation=f"Very short description ({word_count} words); lacks concrete role scope.",
            )
        )

    boilerplate_hits = [p for p in BOILERPLATE_PHRASES if p in desc_lower]
    concrete_hits = sum(len(pat.findall(description)) for pat in CONCRETE_SIGNAL_PATTERNS)
    if len(boilerplate_hits) >= 4 or (len(boilerplate_hits) >= 3 and concrete_hits <= 3):
        sample = ", ".join(boilerplate_hits[:3])
        reasons.append(
            RiskReason(
                code="vague_text_high",
                category="specificity",
                points=int(w.get("vague_text_high", 16)),
                severity="high",
                explanation=(
                    f"High boilerplate-to-detail ratio ({len(boilerplate_hits)} vague phrases, "
                    f"{concrete_hits} concrete signals; e.g. '{sample}')."
                ),
            )
        )
    elif len(boilerplate_hits) >= 2 and concrete_hits <= 4:
        sample = ", ".join(boilerplate_hits[:2])
        reasons.append(
            RiskReason(
                code="vague_text_medium",
                category="specificity",
                points=int(w.get("vague_text_medium", 8)),
                severity="medium",
                explanation=f"Elevated generic/boilerplate phrasing (e.g. '{sample}').",
            )
        )

    # 5. Unrealistic experience vs entry-level title
    if ENTRY_LEVEL_TITLE_RE.search(title) and not re.search(
        r"\b(?:senior|sr\.?|staff|principal|lead|director|manager)\b", title, re.IGNORECASE
    ):
        exp_info = extract_experience_info(title, description)
        parsed_min = exp_info["min_years_exp"]
        req_years = max(parsed_min or 0, _extract_max_required_years(description))
        if (parsed_min is not None and parsed_min >= 3) or req_years >= 4:
            display_years = parsed_min if (parsed_min is not None and parsed_min >= 3) else req_years
            reasons.append(
                RiskReason(
                    code="entry_level_trap",
                    category="experience",
                    points=int(w.get("entry_level_trap", 18)),
                    severity="high",
                    explanation=(
                        f"Title signals entry-level/junior, but description requires {display_years}+ "
                        f"years of experience."
                    ),
                )
            )

    # 6. Domain / email red flags
    email_domain = _extract_domain(contact_email, is_email=True)
    url_domain = _extract_domain(url, is_email=False)
    company_tokens = _normalize_company_tokens(company)

    if email_domain:
        if email_domain in FREE_EMAIL_DOMAINS:
            reasons.append(
                RiskReason(
                    code="free_email_domain",
                    category="domain",
                    points=int(w.get("free_email_domain", 22)),
                    severity="high",
                    explanation=f"Recruiting contact uses free webmail domain ({email_domain}).",
                )
            )
        elif _has_suspicious_tld(email_domain):
            reasons.append(
                RiskReason(
                    code="suspicious_email_tld",
                    category="domain",
                    points=int(w.get("suspicious_tld", 25)),
                    severity="high",
                    explanation=f"Contact email uses high-risk TLD ({email_domain}).",
                )
            )
        elif company_tokens and not any(tok in email_domain for tok in company_tokens):
            reasons.append(
                RiskReason(
                    code="domain_mismatch",
                    category="domain",
                    points=int(w.get("domain_mismatch", 16)),
                    severity="medium",
                    explanation=(
                        f"Contact email domain ({email_domain}) does not match company name ({company})."
                    ),
                )
            )

    if url_domain and _has_suspicious_tld(url_domain):
        reasons.append(
            RiskReason(
                code="suspicious_url_tld",
                category="domain",
                points=int(w.get("suspicious_tld", 25)),
                severity="high",
                explanation=f"Posting URL uses high-risk TLD ({url_domain}).",
            )
        )

    if MESSAGING_APP_RE.search(description):
        reasons.append(
            RiskReason(
                code="messaging_app_red_flag",
                category="domain",
                points=int(w.get("messaging_app_red_flag", 20)),
                severity="high",
                explanation="Asks candidates to contact recruiters via Telegram/WhatsApp/SMS.",
            )
        )

    total = min(100, sum(r.points for r in reasons))
    tier = _tier_from_score(total, cfg)
    reasons.sort(key=lambda r: r.points, reverse=True)
    return total, tier, reasons


def score_jobs(
    jobs: list[dict[str, Any]],
    scoring_config: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Run TF-IDF near-duplicate detection + ghost scoring over a batch of job dicts."""
    cfg = scoring_config or {}
    repost_cfg = cfg.get("repost", {})
    near_dups = detect_near_duplicates(
        jobs,
        same_company_threshold=float(repost_cfg.get("tfidf_same_company_threshold", 0.85)),
        cross_company_threshold=float(repost_cfg.get("tfidf_cross_company_threshold", 0.92)),
        max_features=int(repost_cfg.get("max_features", 2500)),
    )

    for job in jobs:
        dup_info = near_dups.get(job["job_uid"])
        score, tier, reasons = score_job(job, cfg, near_dup_info=dup_info)
        job["ghost_score"] = score
        job["risk_tier"] = tier
        job["risk_reasons"] = [r.model_dump() for r in reasons]
        job["near_dup_similarity"] = dup_info["similarity"] if dup_info else 0.0
        job["near_dup_of"] = dup_info["matched_uid"] if dup_info else None

    return jobs
