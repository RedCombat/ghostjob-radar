"""Public Workable widget API connector."""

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


class WorkableConnector(BaseConnector):
    """Fetches public postings from https://apply.workable.com/api/v1/widget/accounts/{slug}?details=true."""

    name = "workable"

    def _fetch_board(self, board: dict[str, Any]) -> tuple[str, list[dict[str, Any]], str | None]:
        slug = board.get("slug")
        display_name = board.get("name") or slug
        if not slug:
            return "", [], None
        url = f"https://apply.workable.com/api/v1/widget/accounts/{slug}"
        try:
            resp = self.session.get(url, params={"details": "true"}, timeout=self.timeout)
            if resp.status_code in (403, 404, 410, 429):
                return slug, [], f"{slug} (HTTP {resp.status_code})"
            resp.raise_for_status()
            payload = resp.json()
            jobs = payload.get("jobs", []) or []
            company_name = payload.get("name") or display_name
            for job in jobs:
                job["_board_slug"] = slug
                job["_board_name"] = company_name
            return slug, jobs, None
        except Exception as exc:
            return slug, [], f"{slug} ({type(exc).__name__})"

    def fetch(self) -> list[dict[str, Any]]:
        boards = self.config.get("boards", [])
        workers = max(1, int(self.config.get("max_workers", 4)))
        all_jobs: list[dict[str, Any]] = []
        self.board_stats: dict[str, int] = {}
        self.skipped_boards: list[str] = []

        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(self._fetch_board, b) for b in boards if b.get("slug")]
            for future in as_completed(futures):
                slug, jobs, skip_reason = future.result()
                if skip_reason:
                    self.skipped_boards.append(skip_reason)
                    logger.info("workable/%s skipped", skip_reason)
                elif slug:
                    self.board_stats[slug] = len(jobs)
                    all_jobs.extend(jobs)
                    logger.info("workable/%s fetched %d raw postings", slug, len(jobs))

        return all_jobs

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        slug = item.get("_board_slug") or "wk"
        url = item.get("url") or item.get("application_url") or item.get("shortlink")
        title = item.get("title")
        company = item.get("_board_name") or slug
        if not (url and title and company):
            return None

        description = strip_html(item.get("description"))
        salary_min, salary_max, currency, period = parse_salary_text(description)

        loc_parts: list[str] = []
        if isinstance(item.get("locations"), list) and item["locations"]:
            first = item["locations"][0]
            if isinstance(first, dict):
                loc_parts = [
                    str(first.get(k) or "").strip()
                    for k in ("city", "region", "country")
                    if first.get(k)
                ]
        if not loc_parts:
            loc_parts = [
                str(item.get(k) or "").strip()
                for k in ("city", "state", "country")
                if item.get(k)
            ]
        location = ", ".join(loc_parts) or "Unspecified"
        is_remote = bool(item.get("telecommuting", False)) or "remote" in location.lower()
        if is_remote and "remote" not in location.lower():
            location = f"Remote — {location}" if location != "Unspecified" else "Remote"

        shortcode = item.get("shortcode") or item.get("id")
        return {
            "source": self.name,
            "source_job_id": f"{slug}:{shortcode}" if shortcode else None,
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
            "posted_at": parse_datetime(item.get("published_on") or item.get("created_at")),
            "raw_payload": item,
        }
