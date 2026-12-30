"""Arbeitnow public job-board API connector."""

from __future__ import annotations

import logging
from typing import Any

from pipeline.connectors.base import (
    BaseConnector,
    extract_contact_email,
    parse_datetime,
    parse_salary_text,
    strip_html,
)

logger = logging.getLogger(__name__)


class ArbeitnowConnector(BaseConnector):
    """Fetches postings from https://www.arbeitnow.com/api/job-board-api."""

    name = "arbeitnow"

    def fetch(self) -> list[dict[str, Any]]:
        url = self.config.get("url", "https://www.arbeitnow.com/api/job-board-api")
        max_pages = int(self.config.get("max_pages", 2))
        results: list[dict[str, Any]] = []

        for page in range(1, max_pages + 1):
            resp = self.session.get(url, params={"page": page}, timeout=self.timeout)
            resp.raise_for_status()
            payload = resp.json()
            page_jobs = payload.get("data", [])
            if not page_jobs:
                break
            results.extend(page_jobs)

        logger.info("arbeitnow fetched %d raw postings", len(results))
        return results

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("url")
        title = item.get("title")
        company = item.get("company_name")
        if not (url and title and company):
            return None

        description = strip_html(item.get("description"))
        salary_min, salary_max, currency, period = parse_salary_text(description)
        is_remote = bool(item.get("remote", False))
        location = item.get("location") or ("Remote" if is_remote else "Unspecified")
        if is_remote and "remote" not in location.lower():
            location = f"{location} (Remote)"

        return {
            "source": self.name,
            "source_job_id": item.get("slug") or None,
            "company": company,
            "title": title,
            "location": location,
            "is_remote": is_remote,
            "url": url,
            "description": description,
            "salary_min": salary_min,
            "salary_max": salary_max,
            "salary_currency": currency or "USD",
            "salary_period": period or "year",
            "contact_email": extract_contact_email(description),
            "posted_at": parse_datetime(item.get("created_at")),
            "raw_payload": item,
        }
