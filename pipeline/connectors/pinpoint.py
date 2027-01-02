"""Public PinpointHQ postings JSON feed connector."""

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


class PinpointConnector(BaseConnector):
    """Fetches public postings from https://{slug}.pinpointhq.com/postings.json."""

    name = "pinpoint"

    def _fetch_board(self, board: dict[str, Any]) -> tuple[str, list[dict[str, Any]], str | None]:
        slug = board.get("slug")
        display_name = board.get("name") or slug
        if not slug:
            return "", [], None
        url = f"https://{slug}.pinpointhq.com/postings.json"
        try:
            resp = self.session.get(url, timeout=self.timeout)
            if resp.status_code in (403, 404, 410, 429):
                return slug, [], f"{slug} (HTTP {resp.status_code})"
            resp.raise_for_status()
            payload = resp.json()
            jobs = payload.get("data", []) if isinstance(payload, dict) else (payload or [])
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
                    logger.info("pinpoint/%s skipped", skip_reason)
                elif slug:
                    self.board_stats[slug] = len(jobs)
                    all_jobs.extend(jobs)
                    logger.info("pinpoint/%s fetched %d raw postings", slug, len(jobs))

        return all_jobs

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        slug = item.get("_board_slug") or "pp"
        url = item.get("url")
        title = item.get("title")
        company = item.get("_board_name") or slug
        if not (url and title and company):
            return None

        parts: list[str] = []
        for field in ("description", "key_responsibilities", "skills_knowledge_expertise", "benefits"):
            cleaned = strip_html(item.get(field))
            if cleaned:
                parts.append(cleaned)
        description = "\n\n".join(parts)

        salary_min: float | None = None
        salary_max: float | None = None
        currency = str(item.get("compensation_currency") or "USD")
        freq = str(item.get("compensation_frequency") or "year").lower()
        period = "hour" if "hour" in freq else ("month" if "month" in freq else "year")

        if item.get("compensation_minimum") is not None or item.get("compensation_maximum") is not None:
            try:
                if item.get("compensation_minimum") is not None:
                    salary_min = float(item["compensation_minimum"])
                if item.get("compensation_maximum") is not None:
                    salary_max = float(item["compensation_maximum"])
            except (TypeError, ValueError):
                salary_min, salary_max = None, None
        if salary_min is None and salary_max is None:
            salary_min, salary_max, parsed_curr, parsed_period = parse_salary_text(
                item.get("compensation") or description
            )
            if parsed_curr:
                currency = parsed_curr
            if parsed_period:
                period = parsed_period

        loc_obj = item.get("location") or {}
        if isinstance(loc_obj, dict):
            loc_name = str(loc_obj.get("name") or "").strip()
            city = str(loc_obj.get("city") or "").strip()
            province = str(loc_obj.get("province") or "").strip()
            location = loc_name or ", ".join(p for p in (city, province) if p)
            if loc_name and province and province.lower() not in loc_name.lower() and "remote" not in loc_name.lower():
                location = f"{loc_name}, {province}"
        else:
            location = str(loc_obj)
        workplace = str(item.get("workplace_type") or item.get("workplace_type_text") or "").lower()
        is_remote = "remote" in workplace or "remote" in location.lower()
        if "hybrid" in workplace and "hybrid" not in location.lower():
            location = f"{location} (Hybrid)" if location else "Hybrid"
        location = location or ("Remote" if is_remote else "Unspecified")

        return {
            "source": self.name,
            "source_job_id": f"{slug}:{item.get('id')}" if item.get("id") is not None else None,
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
            "posted_at": parse_datetime(item.get("created_at") or item.get("updated_at")),
            "raw_payload": item,
        }
