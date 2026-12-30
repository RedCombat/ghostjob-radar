"""USAJobs public API connector (optional API key via .env)."""

from __future__ import annotations

import logging
import os
from typing import Any

from pipeline.connectors.base import (
    BaseConnector,
    extract_contact_email,
    parse_datetime,
    strip_html,
)

logger = logging.getLogger(__name__)


class USAJobsConnector(BaseConnector):
    """Fetches federal data job postings from USAJobs if API credentials are configured."""

    name = "usajobs"

    def is_available(self) -> tuple[bool, str]:
        ok, reason = super().is_available()
        if not ok:
            return False, reason
        api_key = os.getenv("USAJOBS_API_KEY", "").strip()
        user_agent = os.getenv("USAJOBS_USER_AGENT", "").strip()
        if not api_key or not user_agent:
            return False, "USAJOBS_API_KEY / USAJOBS_USER_AGENT not set in environment"
        return True, "ok"

    def fetch(self) -> list[dict[str, Any]]:
        url = self.config.get("url", "https://data.usajobs.gov/api/search")
        keywords = self.config.get("keywords", ["data analyst", "data engineer", "data scientist"])
        per_page = int(self.config.get("results_per_page", 25))
        headers = {
            "Host": "data.usajobs.gov",
            "User-Agent": os.getenv("USAJOBS_USER_AGENT", "").strip(),
            "Authorization-Key": os.getenv("USAJOBS_API_KEY", "").strip(),
        }

        items: list[dict[str, Any]] = []
        for keyword in keywords:
            resp = self.session.get(
                url,
                headers=headers,
                params={"Keyword": keyword, "ResultsPerPage": per_page},
                timeout=self.timeout,
            )
            resp.raise_for_status()
            payload = resp.json()
            matches = payload.get("SearchResult", {}).get("SearchResultItems", [])
            items.extend(matches)

        logger.info("usajobs fetched %d raw postings", len(items))
        return items

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        desc_obj = item.get("MatchedObjectDescriptor", item)
        title = desc_obj.get("PositionTitle")
        url = desc_obj.get("PositionURI")
        company = desc_obj.get("OrganizationName") or desc_obj.get("DepartmentName")
        if not (title and url and company):
            return None

        user_area = desc_obj.get("UserArea", {}).get("Details", {})
        summary = strip_html(user_area.get("JobSummary") or desc_obj.get("QualificationSummary"))
        duties = strip_html(user_area.get("MajorDuties"))
        description = "\n".join(part for part in (summary, duties) if part)

        locations = [loc.get("LocationName", "") for loc in desc_obj.get("PositionLocation", [])]
        location = "; ".join(loc for loc in locations if loc) or "United States"
        is_remote = bool(user_area.get("TeleworkEligible", False)) and "remote" in location.lower()

        remuneration = desc_obj.get("PositionRemuneration", [])
        salary_min: float | None = None
        salary_max: float | None = None
        period = "year"
        if remuneration:
            band = remuneration[0]
            try:
                salary_min = float(band.get("MinimumRange")) if band.get("MinimumRange") else None
                salary_max = float(band.get("MaximumRange")) if band.get("MaximumRange") else None
            except (TypeError, ValueError):
                salary_min, salary_max = None, None
            rate_desc = str(band.get("Description", "")).lower()
            if "hour" in rate_desc:
                period = "hour"
            elif "month" in rate_desc:
                period = "month"

        return {
            "source": self.name,
            "source_job_id": str(item.get("MatchedObjectId")) if item.get("MatchedObjectId") else None,
            "company": company,
            "title": title,
            "location": location,
            "is_remote": is_remote,
            "url": url,
            "description": description,
            "salary_min": salary_min,
            "salary_max": salary_max,
            "salary_currency": "USD",
            "salary_period": period,
            "contact_email": extract_contact_email(description),
            "posted_at": parse_datetime(desc_obj.get("PublicationStartDate")),
            "raw_payload": item,
        }
