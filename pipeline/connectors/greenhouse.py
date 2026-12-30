"""Public Greenhouse board JSON API connector."""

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


class GreenhouseConnector(BaseConnector):
    """Fetches public postings from Greenhouse board JSON endpoints."""

    name = "greenhouse"

    def fetch(self) -> list[dict[str, Any]]:
        boards = self.config.get("boards", [])
        all_jobs: list[dict[str, Any]] = []
        self.board_stats: dict[str, int] = {}
        self.skipped_boards: list[str] = []

        for board in boards:
            slug = board.get("slug")
            display_name = board.get("name") or slug
            if not slug:
                continue
            url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
            try:
                resp = self.session.get(url, params={"content": "true"}, timeout=self.timeout)
                if resp.status_code in (404, 410, 429):
                    self.skipped_boards.append(f"{slug} (HTTP {resp.status_code})")
                    logger.info("greenhouse/%s skipped (HTTP %s)", slug, resp.status_code)
                    continue
                resp.raise_for_status()
                jobs = resp.json().get("jobs", []) or []
                for job in jobs:
                    job["_board_slug"] = slug
                    job["_board_name"] = display_name
                all_jobs.extend(jobs)
                self.board_stats[slug] = len(jobs)
                logger.info("greenhouse/%s fetched %d raw postings", slug, len(jobs))
            except Exception as exc:
                self.skipped_boards.append(f"{slug} ({type(exc).__name__})")
                logger.warning("greenhouse/%s skipped due to error: %s", slug, exc)

        return all_jobs

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("absolute_url")
        title = item.get("title")
        company = item.get("_board_name") or item.get("_board_slug")
        if not (url and title and company):
            return None

        description = strip_html(item.get("content"))
        salary_min, salary_max, currency, period = parse_salary_text(description)
        location_obj = item.get("location") or {}
        location = location_obj.get("name") if isinstance(location_obj, dict) else str(location_obj)
        location = location or "Unspecified"
        is_remote = "remote" in location.lower()

        return {
            "source": self.name,
            "source_job_id": f"{item.get('_board_slug', 'gh')}:{item.get('id')}",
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
            "posted_at": parse_datetime(item.get("updated_at") or item.get("first_published")),
            "raw_payload": item,
        }
