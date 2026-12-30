"""Public Greenhouse board JSON API connector."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor, as_completed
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

    def _fetch_board(self, board: dict[str, Any]) -> tuple[str, list[dict[str, Any]], str | None]:
        slug = board.get("slug")
        display_name = board.get("name") or slug
        if not slug:
            return "", [], None
        url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"
        try:
            resp = self.session.get(url, params={"content": "true"}, timeout=self.timeout)
            if resp.status_code in (404, 410, 429):
                return slug, [], f"{slug} (HTTP {resp.status_code})"
            resp.raise_for_status()
            jobs = resp.json().get("jobs", []) or []
            for job in jobs:
                job["_board_slug"] = slug
                job["_board_name"] = display_name
            return slug, jobs, None
        except Exception as exc:
            return slug, [], f"{slug} ({type(exc).__name__})"

    def fetch(self) -> list[dict[str, Any]]:
        boards = self.config.get("boards", [])
        workers = max(1, int(self.config.get("max_workers", 8)))
        all_jobs: list[dict[str, Any]] = []
        self.board_stats: dict[str, int] = {}
        self.skipped_boards: list[str] = []

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(self._fetch_board, b) for b in boards if b.get("slug")]
            for future in as_completed(futures):
                slug, jobs, skip_reason = future.result()
                if skip_reason:
                    self.skipped_boards.append(skip_reason)
                    logger.info("greenhouse/%s skipped", skip_reason)
                elif slug:
                    self.board_stats[slug] = len(jobs)
                    all_jobs.extend(jobs)
                    logger.info("greenhouse/%s fetched %d raw postings", slug, len(jobs))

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
