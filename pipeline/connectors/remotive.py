"""Remotive public remote-jobs API connector."""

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


class RemotiveConnector(BaseConnector):
    """Fetches remote data roles from https://remotive.com/api/remote-jobs."""

    name = "remotive"

    def fetch(self) -> list[dict[str, Any]]:
        url = self.config.get("url", "https://remotive.com/api/remote-jobs")
        params = self.config.get("params", {"category": "data"})
        resp = self.session.get(url, params=params, timeout=self.timeout)
        resp.raise_for_status()
        payload = resp.json()
        jobs = payload.get("jobs", [])
        logger.info("remotive fetched %d raw postings", len(jobs))
        return jobs

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("url")
        title = item.get("title")
        company = item.get("company_name")
        if not (url and title and company):
            return None

        description = strip_html(item.get("description"))
        salary_min, salary_max, currency, period = parse_salary_text(item.get("salary"))
        if salary_min is None and salary_max is None:
            salary_min, salary_max, currency, period = parse_salary_text(description)

        location = item.get("candidate_required_location") or "Remote"
        return {
            "source": self.name,
            "source_job_id": str(item.get("id")) if item.get("id") is not None else None,
            "company": company,
            "title": title,
            "location": location,
            "is_remote": True,
            "url": url,
            "description": description,
            "salary_min": salary_min,
            "salary_max": salary_max,
            "salary_currency": currency or "USD",
            "salary_period": period or "year",
            "contact_email": extract_contact_email(description),
            "posted_at": parse_datetime(item.get("publication_date")),
            "raw_payload": item,
        }
