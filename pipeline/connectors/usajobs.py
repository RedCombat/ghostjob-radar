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
        keywords = self.config.get(
            "keywords",
            ["data scientist", "data engineer", "data analyst", "computer scientist"],
        )
        job_categories = self.config.get("job_category_codes", ["1560", "1550", "2210"])
        locations = self.config.get("locations", [None])
        remote_indicator = self.config.get("include_remote_search", True)
        per_page = int(self.config.get("results_per_page", 50))
        # Credentials are read directly from environment and never logged.
        headers = {
            "Host": "data.usajobs.gov",
            "User-Agent": os.getenv("USAJOBS_USER_AGENT", "").strip(),
            "Authorization-Key": os.getenv("USAJOBS_API_KEY", "").strip(),
        }

        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        queries: list[dict[str, Any]] = []
        for keyword in keywords:
            for loc in locations:
                params: dict[str, Any] = {"Keyword": keyword, "ResultsPerPage": per_page}
                if loc:
                    params["LocationName"] = loc
                queries.append(params)
            if remote_indicator:
                queries.append({"Keyword": keyword, "RemoteIndicator": "True", "ResultsPerPage": per_page})
        # Also query federal occupational series codes nationwide (1560 DS, 1550 CS, 2210 IT)
        for code in job_categories:
            queries.append({"JobCategoryCode": str(code), "ResultsPerPage": per_page})

        for params in queries:
            try:
                resp = self.session.get(
                    url,
                    headers=headers,
                    params=params,
                    timeout=self.timeout,
                )
                if resp.status_code in (401, 403, 429):
                    logger.warning("usajobs query returned HTTP %s; skipping query", resp.status_code)
                    continue
                resp.raise_for_status()
                payload = resp.json()
                matches = payload.get("SearchResult", {}).get("SearchResultItems", [])
                for match in matches:
                    oid = str(match.get("MatchedObjectId") or "")
                    if oid and oid in seen_ids:
                        continue
                    if oid:
                        seen_ids.add(oid)
                    items.append(match)
            except Exception as exc:
                # Log error class only so no request headers/credentials can leak.
                logger.warning("usajobs query skipped due to %s", type(exc).__name__)

        logger.info("usajobs fetched %d unique raw postings", len(items))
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
        loc_lower = location.lower()
        is_remote = (
            "remote" in loc_lower
            or "anywhere in the u.s." in loc_lower
            or "location negotiable" in loc_lower
            or bool(user_area.get("RemoteIndicator", False))
        )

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
