"""Public Lever postings JSON API connector."""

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


class LeverConnector(BaseConnector):
    """Fetches public postings from Lever JSON board endpoints."""

    name = "lever"

    def _fetch_board(self, board: dict[str, Any]) -> tuple[str, list[dict[str, Any]], str | None]:
        slug = board.get("slug")
        display_name = board.get("name") or slug
        if not slug:
            return "", [], None
        url = f"https://api.lever.co/v0/postings/{slug}"
        try:
            resp = self.session.get(url, params={"mode": "json"}, timeout=self.timeout)
            if resp.status_code in (404, 410, 429):
                return slug, [], f"{slug} (HTTP {resp.status_code})"
            resp.raise_for_status()
            jobs = resp.json()
            if not isinstance(jobs, list):
                return slug, [], f"{slug} (unexpected payload)"
            for job in jobs:
                job["_board_slug"] = slug
                job["_board_name"] = display_name
            return slug, jobs, None
        except Exception as exc:
            return slug, [], f"{slug} ({type(exc).__name__})"

    def fetch(self) -> list[dict[str, Any]]:
        boards = self.config.get("boards", [])
        workers = max(1, int(self.config.get("max_workers", 6)))
        all_jobs: list[dict[str, Any]] = []
        self.board_stats: dict[str, int] = {}
        self.skipped_boards: list[str] = []

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(self._fetch_board, b) for b in boards if b.get("slug")]
            for future in as_completed(futures):
                slug, jobs, skip_reason = future.result()
                if skip_reason:
                    self.skipped_boards.append(skip_reason)
                    logger.info("lever/%s skipped", skip_reason)
                elif slug:
                    self.board_stats[slug] = len(jobs)
                    all_jobs.extend(jobs)
                    logger.info("lever/%s fetched %d raw postings", slug, len(jobs))

        return all_jobs

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("hostedUrl")
        title = item.get("text")
        company = item.get("_board_name") or item.get("_board_slug")
        if not (url and title and company):
            return None

        parts = [strip_html(item.get("descriptionPlain") or item.get("description"))]
        for section in item.get("lists", []) or []:
            header = section.get("text", "")
            content = strip_html(section.get("content", ""))
            if header or content:
                parts.append(f"{header}\n{content}".strip())
        additional = strip_html(item.get("additionalPlain") or item.get("additional"))
        if additional:
            parts.append(additional)
        description = "\n\n".join(p for p in parts if p)

        # Lever sometimes provides structured salaryRange
        sal_range = item.get("salaryRange") or {}
        if sal_range and (sal_range.get("min") or sal_range.get("max")):
            salary_min = float(sal_range["min"]) if sal_range.get("min") else None
            salary_max = float(sal_range["max"]) if sal_range.get("max") else None
            currency = sal_range.get("currency") or "USD"
            interval = str(sal_range.get("interval") or "per-year-salary").lower()
            period = "hour" if "hour" in interval else ("month" if "month" in interval else "year")
        else:
            salary_min, salary_max, currency, period = parse_salary_text(description)

        categories = item.get("categories") or {}
        location = categories.get("location") or "Unspecified"
        workplace = str(item.get("workplaceType") or "").lower()
        is_remote = workplace == "remote" or "remote" in location.lower()

        return {
            "source": self.name,
            "source_job_id": f"{item.get('_board_slug', 'lv')}:{item.get('id')}",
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
            "posted_at": parse_datetime(item.get("createdAt")),
            "raw_payload": item,
        }
