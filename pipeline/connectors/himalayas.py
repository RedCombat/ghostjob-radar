"""Himalayas public remote-jobs API connector (attribution: https://himalayas.app)."""

from __future__ import annotations

import logging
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


class HimalayasConnector(BaseConnector):
    """Fetches remote postings from https://himalayas.app/jobs/api."""

    name = "himalayas"

    def fetch(self) -> list[dict[str, Any]]:
        url = self.config.get("url", "https://himalayas.app/jobs/api")
        max_pages = max(1, int(self.config.get("max_pages", 3)))
        limit = min(50, max(1, int(self.config.get("limit", 50))))
        delay_sec = float(self.config.get("delay_seconds", 0.3))

        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        cursor: str | None = None

        for page in range(max_pages):
            params: dict[str, Any] = {"limit": limit}
            if cursor:
                params["cursor"] = cursor
            else:
                params["offset"] = page * limit
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
                if resp.status_code in (403, 404, 429):
                    logger.info("himalayas page %d skipped (HTTP %d)", page, resp.status_code)
                    break
                resp.raise_for_status()
                payload = resp.json()
                jobs = payload.get("jobs", []) or []
                if not jobs:
                    break
                for job in jobs:
                    jid = str(job.get("guid") or job.get("applicationLink") or "")
                    if jid and jid in seen_ids:
                        continue
                    if jid:
                        seen_ids.add(jid)
                    items.append(job)
                cursor = payload.get("nextCursor")
                if len(jobs) < limit and not cursor:
                    break
                if delay_sec > 0 and page + 1 < max_pages:
                    time.sleep(delay_sec)
            except Exception as exc:
                logger.info("himalayas page %d skipped (%s)", page, type(exc).__name__)
                break

        logger.info("himalayas fetched %d unique raw postings", len(items))
        return items

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("applicationLink") or item.get("guid")
        title = item.get("title")
        company = item.get("companyName")
        if not (url and title and company):
            return None

        description = strip_html(item.get("description") or item.get("excerpt"))

        salary_min: float | None = None
        salary_max: float | None = None
        currency = str(item.get("currency") or "USD")
        p_raw = str(item.get("salaryPeriod") or "year").lower()
        period = "hour" if "hour" in p_raw else ("month" if "month" in p_raw else "year")

        try:
            if item.get("minSalary") is not None:
                salary_min = float(item["minSalary"])
            if item.get("maxSalary") is not None:
                salary_max = float(item["maxSalary"])
        except (TypeError, ValueError):
            salary_min, salary_max = None, None
        if salary_min is None and salary_max is None:
            salary_min, salary_max, parsed_curr, parsed_period = parse_salary_text(description)
            if parsed_curr:
                currency = parsed_curr
            if parsed_period:
                period = parsed_period

        restrictions = item.get("locationRestrictions") or []
        if isinstance(restrictions, list) and restrictions:
            loc_text = "; ".join(str(r) for r in restrictions if r)
            location = f"Remote ({loc_text})"
        else:
            location = "Remote (Worldwide)"

        return {
            "source": self.name,
            "source_job_id": str(item.get("guid") or url),
            "company": company,
            "title": title,
            "location": location,
            "is_remote": True,
            "url": url,
            "description": description,
            "salary_min": salary_min,
            "salary_max": salary_max,
            "salary_currency": currency,
            "salary_period": period,
            "contact_email": extract_contact_email(description),
            "posted_at": parse_datetime(item.get("pubDate")),
            "raw_payload": item,
        }
