"""The Muse public jobs API connector (polite rate limiting, graceful skip on 403/429)."""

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


class TheMuseConnector(BaseConnector):
    """Fetches entry-level / internship US postings from https://www.themuse.com/api/public/jobs."""

    name = "themuse"

    def fetch(self) -> list[dict[str, Any]]:
        url = self.config.get("url", "https://www.themuse.com/api/public/jobs")
        categories = self.config.get(
            "categories",
            ["Data and Analytics", "Data Science", "Software Engineering", "IT"],
        )
        levels = self.config.get("levels", ["Entry Level", "Internship"])
        max_pages = max(1, int(self.config.get("max_pages", 2)))
        delay_sec = float(self.config.get("delay_seconds", 0.35))

        items: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        self.skipped_queries: list[str] = []

        for category in categories:
            for level in levels:
                for page in range(max_pages):
                    params: dict[str, Any] = {
                        "category": category,
                        "level": level,
                        "page": page,
                    }
                    try:
                        resp = self.session.get(url, params=params, timeout=self.timeout)
                        if resp.status_code in (401, 403, 404, 429):
                            reason = f"{category}/{level} p{page} (HTTP {resp.status_code})"
                            self.skipped_queries.append(reason)
                            logger.info("themuse skipped %s", reason)
                            # If blocked globally (403/429), stop early instead of hammering the endpoint.
                            if resp.status_code in (403, 429) and not items:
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
                        if page + 1 >= int(payload.get("page_count") or 0):
                            break
                        if delay_sec > 0:
                            time.sleep(delay_sec)
                    except Exception as exc:
                        reason = f"{category}/{level} p{page} ({type(exc).__name__})"
                        self.skipped_queries.append(reason)
                        logger.info("themuse skipped %s", reason)
                        break

        logger.info("themuse fetched %d unique raw postings", len(items))
        return items

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        refs = item.get("refs") or {}
        url = refs.get("landing_page") or item.get("landing_page")
        title = item.get("name")
        company_obj = item.get("company") or {}
        company = company_obj.get("name") if isinstance(company_obj, dict) else str(company_obj or "")
        if not (url and title and company):
            return None

        description = strip_html(item.get("contents"))
        salary_min, salary_max, currency, period = parse_salary_text(description)

        locations = item.get("locations") or []
        loc_names = [
            str(loc.get("name") or "").strip()
            for loc in locations
            if isinstance(loc, dict) and loc.get("name")
        ]
        location = "; ".join(loc_names[:4]) or "Unspecified"
        is_remote = any("remote" in ln.lower() or "flexible" in ln.lower() for ln in loc_names)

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
            "salary_currency": currency or "USD",
            "salary_period": period or "year",
            "contact_email": extract_contact_email(description),
            "posted_at": parse_datetime(item.get("publication_date")),
            "raw_payload": item,
        }
