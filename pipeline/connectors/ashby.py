"""Public AshbyHQ job-board JSON API connector."""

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


class AshbyConnector(BaseConnector):
    """Fetches public postings from AshbyHQ job board JSON endpoints."""

    name = "ashby"

    def _fetch_board(self, board: dict[str, Any]) -> tuple[str, list[dict[str, Any]], str | None]:
        slug = board.get("slug")
        display_name = board.get("name") or slug
        if not slug:
            return "", [], None
        url = f"https://api.ashbyhq.com/posting-api/job-board/{slug}"
        try:
            resp = self.session.get(
                url,
                params={"includeCompensation": "true"},
                timeout=self.timeout,
            )
            if resp.status_code in (404, 410, 429):
                return slug, [], f"{slug} (HTTP {resp.status_code})"
            resp.raise_for_status()
            jobs = resp.json().get("jobs", []) or []
            listed: list[dict[str, Any]] = []
            for job in jobs:
                if job.get("isListed", True) is False:
                    continue
                job["_board_slug"] = slug
                job["_board_name"] = display_name
                listed.append(job)
            return slug, listed, None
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
                    logger.info("ashby/%s skipped", skip_reason)
                elif slug:
                    self.board_stats[slug] = len(jobs)
                    all_jobs.extend(jobs)
                    logger.info("ashby/%s fetched %d raw postings", slug, len(jobs))

        return all_jobs

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("jobUrl") or item.get("applyUrl")
        title = item.get("title")
        company = item.get("_board_name") or item.get("_board_slug")
        if not (url and title and company):
            return None

        description = strip_html(item.get("descriptionPlain") or item.get("descriptionHtml"))

        # Structured compensation parsing when available
        salary_min: float | None = None
        salary_max: float | None = None
        currency = "USD"
        period = "year"
        comp = item.get("compensation") or {}
        if isinstance(comp, dict):
            summary_components = comp.get("summaryComponents") or []
            for component in summary_components:
                if str(component.get("compensationType", "")).lower() == "salary":
                    if component.get("minValue"):
                        salary_min = float(component["minValue"])
                    if component.get("maxValue"):
                        salary_max = float(component["maxValue"])
                    currency = component.get("currencyCode") or "USD"
                    interval = str(component.get("interval") or "1 YEAR").lower()
                    if "hour" in interval:
                        period = "hour"
                    elif "month" in interval:
                        period = "month"
                    else:
                        period = "year"
                    break
            if salary_min is None and salary_max is None:
                salary_min, salary_max, parsed_curr, parsed_period = parse_salary_text(
                    comp.get("compensationTierSummary")
                )
                if parsed_curr:
                    currency = parsed_curr
                if parsed_period:
                    period = parsed_period

        if salary_min is None and salary_max is None:
            salary_min, salary_max, parsed_curr, parsed_period = parse_salary_text(description)
            if parsed_curr:
                currency = parsed_curr
            if parsed_period:
                period = parsed_period

        location = item.get("location") or ""
        secondary = item.get("secondaryLocations") or []
        if secondary and isinstance(secondary, list):
            extra = [s.get("location", "") for s in secondary if isinstance(s, dict) and s.get("location")]
            if extra:
                location = "; ".join([loc for loc in [location, *extra[:3]] if loc])
        location = location or "Unspecified"

        workplace = str(item.get("workplaceType") or "").lower()
        is_remote = bool(item.get("isRemote", False)) or workplace == "remote" or "remote" in location.lower()

        return {
            "source": self.name,
            "source_job_id": f"{item.get('_board_slug', 'ab')}:{item.get('id')}",
            "company": company,
            "title": title,
            "location": location,
            "is_remote": is_remote,
            "url": url,
            "description": description,
            "salary_min": salary_min,
            "salary_max": salary_max,
            "salary_currency": currency,
            "salary_period": period,
            "contact_email": extract_contact_email(description),
            "posted_at": parse_datetime(item.get("publishedAt")),
            "raw_payload": item,
        }
