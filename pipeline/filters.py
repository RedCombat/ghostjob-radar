"""Role family classification and configurable location filtering."""

from __future__ import annotations

import re
from typing import Any

from pipeline.models import RoleFamily


ExperienceLevel = str  # "Entry / New Grad" | "Mid" | "Senior"

_ENTRY_TITLE_RE = re.compile(
    r"\b(?:intern(?:ship)?|co-?op|new\s+grad(?:uate)?|entry[\s-]?level|junior|jr\.?|associate|"
    r"early[\s-]?career|university\s+grad(?:uate)?|campus|apprentice|level\s*i\b|\bengineer\s+i\b|"
    r"\bscientist\s+i\b|\banalyst\s+i\b|\bdeveloper\s+i\b)\b",
    re.IGNORECASE,
)
_MID_LEVEL_NUM_RE = re.compile(r"\b(?:engineer|scientist|analyst|developer)\s+(?:ii|2)\b", re.IGNORECASE)
_SENIOR_TITLE_RE = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|lead|manager|director|vp|vice\s+president|head\s+of|"
    r"architect|distinguished|fellow|executive|chief|team\s+lead|tech\s+lead|iii|iv|v)\b",
    re.IGNORECASE,
)
_YEARS_REQ_RE = re.compile(
    r"\b(\d{1,2})\s*(?:\+|-\s*\d{1,2}|to\s*\d{1,2})?\s*\+?\s*years?(?:\s+of)?\s+"
    r"(?:[\w/+-]+\s+){0,2}experience",
    re.IGNORECASE,
)


def classify_experience_level(title: str, description: str = "") -> ExperienceLevel:
    """Classify a posting as 'Entry / New Grad', 'Mid', or 'Senior'."""
    t = (title or "").strip()
    if _SENIOR_TITLE_RE.search(t):
        return "Senior"
    if _ENTRY_TITLE_RE.search(t):
        return "Entry / New Grad"
    if _MID_LEVEL_NUM_RE.search(t):
        return "Mid"

    # Fall back to explicit minimum years mentioned in the description
    years_found = [int(m.group(1)) for m in _YEARS_REQ_RE.finditer(description or "") if 0 < int(m.group(1)) <= 20]
    if years_found:
        min_years = min(years_found)
        max_years = max(years_found)
        if min_years >= 5 or max_years >= 7:
            return "Senior"
        if min_years <= 2 and max_years <= 2:
            return "Entry / New Grad"
    return "Mid"


class JobFilter:
    """Filters job titles into DA/DE/DS/AE/CS role families and applies location toggles."""

    def __init__(self, config: dict[str, Any]) -> None:
        roles_cfg = config.get("roles", {})
        self.include_families: set[str] = set(
            roles_cfg.get("include_families", ["DA", "DE", "DS", "AE", "CS"])
        )
        self.role_patterns: dict[RoleFamily, list[re.Pattern[str]]] = {}
        for family in ("AE", "DE", "DS", "DA", "CS"):
            patterns = roles_cfg.get("patterns", {}).get(family, [])
            self.role_patterns[family] = [re.compile(p, re.IGNORECASE) for p in patterns]

        self.exclude_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in roles_cfg.get("exclude_title_keywords", [])
        ]

        loc_cfg = config.get("locations", {})
        self.location_filter_enabled: bool = bool(loc_cfg.get("enabled", True))
        self.allow_all_if_empty: bool = bool(loc_cfg.get("allow_all_if_empty", True))
        self.active_location_patterns: list[re.Pattern[str]] = []
        for toggle_cfg in loc_cfg.get("toggles", {}).values():
            if toggle_cfg.get("enabled", False):
                for pat in toggle_cfg.get("patterns", []):
                    self.active_location_patterns.append(re.compile(pat, re.IGNORECASE))

    def classify_role(self, title: str) -> RoleFamily | None:
        """Return the matching role family (DA/DE/DS/AE/CS), or None if not a target role."""
        cleaned = (title or "").strip()
        if not cleaned:
            return None
        for pat in self.exclude_patterns:
            if pat.search(cleaned):
                return None

        # Check specialized data families before general CS/SWE.
        for family in ("AE", "DE", "DS", "DA", "CS"):
            if family not in self.include_families:
                continue
            for pat in self.role_patterns.get(family, []):
                if pat.search(cleaned):
                    return family  # type: ignore[return-value]
        return None

    def matches_location(self, location: str, is_remote: bool = False) -> bool:
        """Return True if posting matches any enabled location toggle."""
        if not self.location_filter_enabled:
            return True
        if not self.active_location_patterns:
            return self.allow_all_if_empty

        text = (location or "").strip()
        if is_remote:
            if text.lower() in {"", "unspecified", "remote"}:
                text = "Remote US"
            elif re.search(r"\b(?:usa|u\.s\.|united states|us|americas|north america|anywhere)\b", text, re.IGNORECASE):
                text = f"Remote {text}"
        elif re.search(r"^(?:us|usa|united states|u\.s\.)$", text, re.IGNORECASE):
            text = f"Remote {text}"

        for pat in self.active_location_patterns:
            if pat.search(text):
                return True
        return False

    def match_location_bucket(self, location: str, is_remote: bool = False) -> str:
        """Bucket location into clean UI filter categories."""
        text = (location or "").lower()
        if re.search(r"san antonio|\bsatx\b|\bjbsa\b|\blackland\b|\bfort sam\b|\brandolph\b", text):
            return "San Antonio, TX"
        if re.search(
            r"\btexas\b|,\s*tx\b|\baustin\b|\bdallas\b|\bhouston\b|\bfort worth\b|\bplano\b|\birving\b|\bfrisco\b",
            text,
        ):
            return "Texas"
        if is_remote or any(k in text for k in ("remote", "anywhere", "worldwide", "location negotiable")):
            return "Remote"
        if re.search(r"^(?:us|usa|united states|u\.s\.)$", text.strip()):
            return "Remote"
        return "Other"
