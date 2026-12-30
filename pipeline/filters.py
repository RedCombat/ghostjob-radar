"""Role family classification and configurable location filtering."""

from __future__ import annotations

import re
from typing import Any

from pipeline.models import RoleFamily


class JobFilter:
    """Filters job titles into DA/DE/DS/AE role families and applies location toggles."""

    def __init__(self, config: dict[str, Any]) -> None:
        roles_cfg = config.get("roles", {})
        self.include_families: set[str] = set(
            roles_cfg.get("include_families", ["DA", "DE", "DS", "AE"])
        )
        self.role_patterns: dict[RoleFamily, list[re.Pattern[str]]] = {}
        for family in ("AE", "DE", "DS", "DA"):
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
        """Return the matching role family (DA/DE/DS/AE), or None if not a target role."""
        cleaned = (title or "").strip()
        if not cleaned:
            return None
        for pat in self.exclude_patterns:
            if pat.search(cleaned):
                return None

        # Check AE before DE/DA because "analytics engineer" / "data analytics engineer" is specific.
        for family in ("AE", "DE", "DS", "DA"):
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
            elif re.search(r"\b(?:usa|u\.s\.|united states|us|americas|north america)\b", text, re.IGNORECASE):
                text = f"Remote {text}"

        for pat in self.active_location_patterns:
            if pat.search(text):
                return True
        return False

    def match_location_bucket(self, location: str, is_remote: bool = False) -> str:
        """Bucket location into clean UI filter categories."""
        text = (location or "").lower()
        if "san antonio" in text or re.search(r"\bsatx\b", text):
            return "San Antonio, TX"
        if re.search(r"\btexas\b|,\s*tx\b|\baustin\b|\bdallas\b|\bhouston\b|\bfort worth\b|\bplano\b", text):
            return "Texas"
        if is_remote or "remote" in text or "anywhere" in text or "worldwide" in text:
            return "Remote"
        return "Other"
