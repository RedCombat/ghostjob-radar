"""Jobicy public remote-jobs API connector (attribution: https://jobicy.com)."""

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


class JobicyConnector(BaseConnector):
    """Fetches US remote postings from https://jobicy.com/api/v2/remote-jobs."""

    name = "jobicy"

    def fetch(self) -> list[dict[str, Any]]:
        url = self.config.get("url", "https://jobicy.com/api/v2/remote-jobs")
        count = min(50, max(1, int(self.config.get("count", 50))))
        geo = self.config.get("geo", "usa")
        tags = self.config.get("tags", ["data", "analytics", "python", "sql", "engineer", "qa"])
        delay_sec = float(self.config.get("delay_seconds", 0.35))

        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()

        # Fetch broad US feed first, then targeted skill/role tags
        queries: list[dict[str, Any]] = [{"count": count, "geo": geo}]
        for tag in tags:
            queries.append({"count": count, "geo": geo, "tag": tag})

        for idx, params in enumerate(queries):
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
                if resp.status_code in (403, 404, 429):
                    logger.info("jobicy query %s skipped (HTTP %d)", params, resp.status_code)
                    if resp.status_code in (403, 429):
                        break
                    continue
                resp.raise_for_status()
                payload = resp.json()
                jobs = payload.get("jobs", []) or []
                for job in jobs:
                    jid = str(job.get("id") or job.get("url") or "")
                    if jid and jid in seen_ids:
                        continue
                    if jid:
                        seen_ids.add(jid)
                    items.append(job)
                if delay_sec > 0 and idx + 1 < len(queries):
                    time.sleep(delay_sec)
            except Exception as exc:
                logger.info("jobicy query %s skipped (%s)", params, type(exc).__name__)
                continue

        logger.info("jobicy fetched %d unique raw postings", len(items))
        return items

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        url = item.get("url")
        title = item.get("jobTitle") or item.get("title")
        company = item.get("companyName")
        if not (url and title and company):
            return None

        description = strip_html(item.get("jobDescription") or item.get("jobExcerpt"))

        salary_min: float | None = None
        salary_max: float | None = None
        currency = str(item.get("salaryCurrency") or "USD")
        p_raw = str(item.get("salaryPeriod") or "year").lower()
        period = "hour" if "hour" in p_raw else ("month" if "month" in p_raw else "year")

        try:
            if item.get("salaryMin") not in (None, "", 0):
                salary_min = float(item["salaryMin"])
            if item.get("salaryMax") not in (None, "", 0):
                salary_max = float(item["salaryMax"])
        except (TypeError, ValueError):
            salary_min, salary_max = None, None
        if salary_min is None and salary_max is None:
            salary_min, salary_max, parsed_curr, parsed_period = parse_salary_text(description)
            if parsed_curr:
                currency = parsed_curr
            if parsed_period:
                period = parsed_period

        geo = str(item.get("jobGeo") or "USA").strip()
        location = f"Remote ({geo})" if "remote" not in geo.lower() else geo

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
            "salary_currency": currency,
            "salary_period": period,
            "contact_email": extract_contact_email(description),
            "posted_at": parse_datetime(item.get("pubDate")),
            "raw_payload": item,
        }
