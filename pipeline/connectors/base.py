"""Shared connector abstractions, HTML cleaning, and salary/date normalization helpers."""

from __future__ import annotations

import html
import logging
import re
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

_TAG_RE = re.compile(r"<[^>]+>")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_WS_RE = re.compile(r"\s+")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")

# Matches salary ranges like "$120,000 - $155,000", "$95k–$120k", "$45/hr - $60/hr"
_SALARY_RANGE_RE = re.compile(
    r"(?P<currency>[$€£])\s*(?P<min>\d{2,3}(?:,\d{3})*(?:\.\d+)?|\d{2,3}(?:\.\d+)?)\s*(?P<min_k>[kK])?\s*"
    r"(?:-|–|—|to)\s*"
    r"(?:[$€£])?\s*(?P<max>\d{2,3}(?:,\d{3})*(?:\.\d+)?|\d{2,3}(?:\.\d+)?)\s*(?P<max_k>[kK])?\s*"
    r"(?P<period>/\s*hr|per\s+hour|hourly|/\s*year|per\s+year|annually|/\s*month|per\s+month)?",
    re.IGNORECASE,
)

_CURRENCY_MAP = {"$": "USD", "€": "EUR", "£": "GBP"}


def strip_html(raw_html: str | None) -> str:
    """Convert HTML job descriptions into clean plain text."""
    if not raw_html:
        return ""
    text = html.unescape(str(raw_html))
    text = _SCRIPT_STYLE_RE.sub(" ", text)
    text = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", text, flags=re.IGNORECASE)
    text = _TAG_RE.sub(" ", text)
    text = html.unescape(text)
    lines = [_WS_RE.sub(" ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def extract_contact_email(text: str) -> str | None:
    """Extract the first recruiting/contact email address if present."""
    if not text:
        return None
    match = _EMAIL_RE.search(text)
    return match.group(0).lower() if match else None


def parse_salary_text(text: str | None) -> tuple[float | None, float | None, str | None, str | None]:
    """Parse a free-text salary string into (min, max, currency, period)."""
    if not text:
        return None, None, None, None
    match = _SALARY_RANGE_RE.search(text)
    if not match:
        return None, None, None, None

    currency = _CURRENCY_MAP.get(match.group("currency"), "USD")
    min_val = float(match.group("min").replace(",", ""))
    max_val = float(match.group("max").replace(",", ""))

    if match.group("min_k") or (match.group("max_k") and min_val < 1000):
        min_val *= 1000
    if match.group("max_k"):
        max_val *= 1000

    period_raw = (match.group("period") or "").lower()
    if "hr" in period_raw or "hour" in period_raw:
        period = "hour"
    elif "month" in period_raw:
        period = "month"
    else:
        period = "hour" if max_val < 300 else "year"

    if max_val < min_val:
        min_val, max_val = max_val, min_val
    return min_val, max_val, currency, period


def compute_annual_salary_mid(
    salary_min: float | None,
    salary_max: float | None,
    salary_period: str | None = "year",
) -> float | None:
    """Normalize disclosed salary band midpoint to an annualized amount."""
    values = [v for v in (salary_min, salary_max) if v is not None and v > 0]
    if not values:
        return None
    mid = sum(values) / len(values)
    period = (salary_period or "year").lower()
    if period == "hour":
        return round(mid * 2080, 2)
    if period == "month":
        return round(mid * 12, 2)
    return round(mid, 2)


def parse_datetime(value: Any) -> datetime | None:
    """Parse ISO strings, epoch timestamps (seconds or ms), or RFC dates to UTC datetime."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        ts = float(value)
        if ts > 1e12:  # milliseconds (e.g., Lever createdAt)
            ts /= 1000.0
        try:
            return datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OSError, OverflowError, ValueError):
            return None

    raw = str(value).strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass

    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw[:19], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def build_http_session() -> requests.Session:
    """Create a requests.Session with conservative retries and transparent User-Agent."""
    session = requests.Session()
    retries = Retry(
        total=2,
        backoff_factor=0.6,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retries)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(
        {
            "User-Agent": "ghostjob-radar/0.1 (portfolio data-engineering pipeline)",
            "Accept": "application/json",
        }
    )
    return session


class BaseConnector(ABC):
    """Abstract base class for public job feed connectors."""

    name: str = "base"

    def __init__(
        self,
        config: dict[str, Any],
        session: requests.Session | None = None,
    ) -> None:
        self.config = config
        self.timeout = int(config.get("timeout_seconds", 20))
        self.session = session or build_http_session()

    def is_available(self) -> tuple[bool, str]:
        """Return (available, reason). Override to skip gracefully if credentials missing."""
        if not self.config.get("enabled", True):
            return False, "disabled in config"
        return True, "ok"

    @abstractmethod
    def fetch(self) -> list[dict[str, Any]]:
        """Fetch raw job dicts from the public API endpoint."""

    @abstractmethod
    def normalize_item(self, item: dict[str, Any]) -> dict[str, Any] | None:
        """Transform one raw API item into a RawJobRecord-compatible dict."""
