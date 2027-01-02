"""Adzuna public Jobs API connector (optional credentials via .env)."""

from __future__ import annotations

import logging
import os
import time
from typing import Any

from pipeline.connectors.base import (
    BaseConnector,
    extract_contact_email,
    parse_datetime,
    parse_salary_text,
    strip_html,
)

logger = logging.getLogger(__name__)


class AdzunaConnector(BaseConnector):
    """Fetches US postings from Adzuna API if ADZUNA_APP_ID / ADZUNA_APP_KEY are set."""

    name = "adzuna"

    def is_available(self) -> tuple[bool, str]:
        ok, reason = super().is_available()
        if not ok:
            return False, reason
        app_id = os.getenv("ADZUNA_APP_ID", "").strip()
        app_key = os.getenv("ADZUNA_APP_KEY", "").strip()
        if not app_id or not app_key:
            return False, "ADZUNA_APP_ID / ADZUNA_APP_KEY not set in environment"
        return True, "ok"

    def fetch(self) -> list[dict[str, Any]]:
        country = str(self.config.get("country", "us")).lower()
        base_url = self.config.get(
            "url",
            f"https://api.adzuna.com/v1/api/jobs/{country}/search",
        )
        queries = self.config.get(
            "queries",
            [
                "data analyst",
                "business analyst",
                "business intelligence analyst",
                "operations analyst",
                "junior software engineer",
                "python sql",
            ],
        )
        results_per_page = min(50, max(1, int(self.config.get("results_per_page", 50))))
        max_pages = max(1, int(self.config.get("max_pages", 1)))
        delay_sec = float(self.config.get("delay_seconds", 0.35))

        # Credentials read directly from env and never logged.
        app_id = os.getenv("ADZUNA_APP_ID", "").strip()
        app_key = os.getenv("ADZUNA_APP_KEY", "").strip()

        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        for what in queries:
            for page in range(1, max_pages + 1):
                url = f"{base_url.rstrip('/')}/{page}"
                params = {
                    "app_id": app_id,
                    "app_key": app_key,
                    "results_per_page": results_per_page,
                    "what": what,
                    "content-type": "application/json",
                }
                try:
                    resp = self.session.get(url, params=params, timeout=self.timeout)
                    if resp.status_code in (401, 403, 429):
                        logger.warning("adzuna query returned HTTP %s; skipping", resp.status_code)
                        if resp.status_code in (401, 403):
                            return items
                        break
                    resp.raise_for_status()
                    payload = resp.json()
                    results = payload.get("results", []) or []
                    if not results:
                        break
                    for job in results:
                        jid = str(job.get("id") or "")
                        if jid and jid in seen_ids:
                            continue
                        if jid:
                            seen_ids.add(jid)
                        items.append(job)
                    if delay_sec > 0:
                        time.sleep(delay_sec)
                except Exception as exc:
                    # Log exception type only so API keys cannot leak into logs.
                    logger.warning("adzuna query skipped due to %s", type(exc).__name__)
                    break

        logger.info("adzuna fetched %d unique raw postings", len(items))
        return items

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("redirect_url") or item.get("url")
        title = item.get("title")
        company_obj = item.get("company") or {}
        company = company_obj.get("display_name") if isinstance(company_obj, dict) else str(company_obj or "")
        if not (url and title and company):
            return None

        description = strip_html(item.get("description"))

        salary_min: float | None = None
        salary_max: float | None = None
        currency = "USD"
        period = "year"
        try:
            if item.get("salary_min") is not None:
                salary_min = float(item["salary_min"])
            if item.get("salary_max") is not None:
                salary_max = float(item["salary_max"])
        except (TypeError, ValueError):
            salary_min, salary_max = None, None
        if salary_min is None and salary_max is None:
            salary_min, salary_max, parsed_curr, parsed_period = parse_salary_text(description)
            if parsed_curr:
                currency = parsed_curr
            if parsed_period:
                period = parsed_period

        loc_obj = item.get("location") or {}
        if isinstance(loc_obj, dict):
            location = str(loc_obj.get("display_name") or "").strip()
            if not location and isinstance(loc_obj.get("area"), list):
                location = ", ".join(str(a) for a in loc_obj["area"] if a)
        else:
            location = str(loc_obj)
        location = location or "United States"
        is_remote = "remote" in title.lower() or "remote" in location.lower()

        return {
            "source": self.name,
            "source_job_id": str(item.get("id")) if item.get("id") is not None else None,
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
            "posted_at": parse_datetime(item.get("created")),
            "raw_payload": item,
        }
