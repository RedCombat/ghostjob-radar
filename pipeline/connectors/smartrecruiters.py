"""Public SmartRecruiters postings API connector."""

from __future__ import annotations

import logging
import re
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

# Broad pre-filter so we only hit the detail endpoint for potentially relevant tech/analyst postings.
_RELEVANT_TITLE_RE = re.compile(
    r"\b(?:analyst|analytics|data|scientist|science|engineer|developer|software|programmer|"
    r"bi|business\s+intelligence|reporting|operations|ops|sql|database|systems?|qa|quality|"
    r"test|automation|sdet|solutions?|technical|research|quant(?:itative)?|risk|governance|"
    r"security|cloud|devops|platform|it\b|help\s*desk|service\s*desk|support|intern|new\s+grad)\b",
    re.IGNORECASE,
)


class SmartRecruitersConnector(BaseConnector):
    """Fetches US postings from https://api.smartrecruiters.com/v1/companies/{slug}/postings."""

    name = "smartrecruiters"

    def _fetch_detail(self, slug: str, job_id: str) -> dict[str, Any] | None:
        url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings/{job_id}"
        try:
            resp = self.session.get(url, timeout=self.timeout)
            if resp.status_code != 200:
                return None
            return resp.json()
        except Exception:
            return None

    def _fetch_board(self, board: dict[str, Any]) -> tuple[str, list[dict[str, Any]], str | None]:
        slug = board.get("slug")
        display_name = board.get("name") or slug
        if not slug:
            return "", [], None

        url = f"https://api.smartrecruiters.com/v1/companies/{slug}/postings"
        max_pages = max(1, int(self.config.get("max_pages_per_board", 3)))
        page_size = min(100, max(1, int(self.config.get("page_size", 100))))
        max_details = max(0, int(self.config.get("max_details_per_board", 40)))
        country = self.config.get("country", "us")

        listed: list[dict[str, Any]] = []
        try:
            for page in range(max_pages):
                params: dict[str, Any] = {"limit": page_size, "offset": page * page_size}
                if country:
                    params["country"] = country
                resp = self.session.get(url, params=params, timeout=self.timeout)
                if resp.status_code in (403, 404, 410, 429):
                    if page == 0:
                        return slug, [], f"{slug} (HTTP {resp.status_code})"
                    break
                resp.raise_for_status()
                payload = resp.json()
                content = payload.get("content", []) or []
                if not content:
                    break
                listed.extend(content)
                total_found = int(payload.get("totalFound") or 0)
                if len(listed) >= total_found or len(content) < page_size:
                    break
        except Exception as exc:
            if not listed:
                return slug, [], f"{slug} ({type(exc).__name__})"

        # Keep only broadly relevant titles before making detail requests.
        candidates = [
            it for it in listed if _RELEVANT_TITLE_RE.search(str(it.get("name") or ""))
        ]

        detail_targets = candidates[:max_details]
        details_by_id: dict[str, dict[str, Any]] = {}
        if detail_targets:
            detail_workers = min(4, max(1, int(self.config.get("detail_workers", 4))))
            with ThreadPoolExecutor(max_workers=detail_workers) as pool:
                future_map = {
                    pool.submit(self._fetch_detail, slug, str(it["id"])): str(it["id"])
                    for it in detail_targets
                    if it.get("id")
                }
                for fut in as_completed(future_map):
                    jid = future_map[fut]
                    det = fut.result()
                    if det:
                        details_by_id[jid] = det

        results: list[dict[str, Any]] = []
        for it in candidates:
            jid = str(it.get("id") or "")
            merged = dict(details_by_id.get(jid) or it)
            merged["_board_slug"] = slug
            merged["_board_name"] = display_name
            results.append(merged)
        return slug, results, None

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
                    logger.info("smartrecruiters/%s skipped", skip_reason)
                elif slug:
                    self.board_stats[slug] = len(jobs)
                    all_jobs.extend(jobs)
                    logger.info("smartrecruiters/%s fetched %d candidate postings", slug, len(jobs))

        return all_jobs

    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        slug = item.get("_board_slug") or (item.get("company") or {}).get("identifier") or "sr"
        job_id = str(item.get("id") or "")
        title = item.get("name")
        company = item.get("_board_name") or (item.get("company") or {}).get("name") or slug
        url = (
            item.get("postingUrl")
            or item.get("applyUrl")
            or (f"https://jobs.smartrecruiters.com/{slug}/{job_id}" if job_id else None)
        )
        if not (url and title and company):
            return None

        # Combine HTML sections when detail payload is present.
        sections = ((item.get("jobAd") or {}).get("sections")) or {}
        parts: list[str] = []
        for key in ("jobDescription", "qualifications", "additionalInformation", "companyDescription"):
            sec = sections.get(key)
            if isinstance(sec, dict) and sec.get("text"):
                title_hdr = str(sec.get("title") or "").strip()
                cleaned = strip_html(sec.get("text"))
                if cleaned:
                    parts.append(f"{title_hdr}\n{cleaned}" if title_hdr else cleaned)
        description = "\n\n".join(parts)

        # Structured compensation when present, otherwise parse free text.
        salary_min: float | None = None
        salary_max: float | None = None
        currency = "USD"
        period = "year"
        comp = item.get("compensation") or {}
        if isinstance(comp, dict) and (comp.get("min") or comp.get("max")):
            try:
                salary_min = float(comp["min"]) if comp.get("min") is not None else None
                salary_max = float(comp["max"]) if comp.get("max") is not None else None
                currency = str(comp.get("currency") or "USD")
                p_raw = str(comp.get("period") or "year").lower()
                period = "hour" if "hour" in p_raw else ("month" if "month" in p_raw else "year")
            except (TypeError, ValueError):
                salary_min, salary_max = None, None
        if salary_min is None and salary_max is None:
            salary_min, salary_max, parsed_curr, parsed_period = parse_salary_text(description)
            if parsed_curr:
                currency = parsed_curr
            if parsed_period:
                period = parsed_period

        loc = item.get("location") or {}
        if isinstance(loc, dict):
            location = loc.get("fullLocation") or ", ".join(
                str(p) for p in (loc.get("city"), loc.get("region"), loc.get("country")) if p
            )
            is_remote = bool(loc.get("remote", False)) or "remote" in str(location).lower()
            if loc.get("hybrid") and "hybrid" not in str(location).lower():
                location = f"{location} (Hybrid)" if location else "Hybrid"
        else:
            location = str(loc)
            is_remote = "remote" in location.lower()
        location = location or "United States"

        return {
            "source": self.name,
            "source_job_id": f"{slug}:{job_id}" if job_id else None,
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
            "posted_at": parse_datetime(item.get("releasedDate")),
            "raw_payload": item,
        }
