"""Offline US city/state/ZIP geocoder backed by dashboard/us_cities.json."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT_CITIES_PATH = Path(__file__).resolve().parent.parent / "dashboard" / "us_cities.json"

_SPLIT_RE = re.compile(r"\s*(?:;|\||•|\bor\b)\s*", re.IGNORECASE)
_US_PREFIX_RE = re.compile(r"^US-([A-Z]{2})-(.+)$", re.IGNORECASE)
_STATE_PREFIX_RE = re.compile(r"^([A-Z]{2})\s*-\s*(.+)$")
_STRIP_NOISE_RE = re.compile(
    r"\(\s*(?:HQ|remote|hybrid|travel[^\)]*|us|usa|fremont st|first st)\s*\)|"
    r"\b(?:united\s+states\s+of\s+america|united\s+states|u\.s\.a\.?|usa|amer|americas|"
    r"remote(?:-friendly)?|hybrid|office|hq|data\s+center|select\s+locations|travel\s+required)\b",
    re.IGNORECASE,
)
_ZIP_RE = re.compile(r"^\d{5}$")
_NON_US_SEGMENT_RE = re.compile(
    r"\b(?:canada|toronto|vancouver|montreal|ottawa|waterloo|quebec|ontario|british columbia|"
    r"uk|u\.k\.|united kingdom|london(?!,\s*(?:ky|kentucky))|ireland|dublin|belgrade|"
    r"germany|berlin|munich|france|paris|netherlands|amsterdam|spain|sweden|poland|"
    r"czech|india|bengaluru|bangalore|singapore|japan|tokyo|australia|brisbane|sydney|"
    r"mexico|brazil|emea|apac|latam|europe|israel|tel\s+aviv)\b",
    re.IGNORECASE,
)


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower()).strip(" ,.-")


class USGeocoder:
    """Fast offline lookup resolving US job location strings to (lat, lon, label)."""

    def __init__(self, cities_path: str | Path = DEFAULT_CITIES_PATH) -> None:
        self.path = Path(cities_path)
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        self.raw_data: dict[str, Any] = raw
        self.default_location: str = raw.get("default_location", "San Antonio, TX")

        self.city_state: dict[tuple[str, str], tuple[float, float, str]] = {}
        self.city_only: dict[str, tuple[float, float, str]] = {}
        self.state_by_abbr: dict[str, tuple[float, float, str]] = {}
        self.state_name_to_abbr: dict[str, str] = {}
        self.aliases: dict[str, tuple[float, float, str]] = {}
        self.zip_prefixes: dict[str, tuple[float, float, str]] = raw.get("zip_prefixes", {})

        for abbr, info in raw.get("states", {}).items():
            ab = abbr.upper()
            name = str(info["name"])
            lat, lon = float(info["lat"]), float(info["lon"])
            self.state_by_abbr[ab] = (lat, lon, name)
            self.state_name_to_abbr[_norm(name)] = ab

        for city in raw.get("cities", []):
            name = str(city["name"])
            state = str(city["state"]).upper()
            lat, lon = float(city["lat"]), float(city["lon"])
            label = f"{name}, {state}"
            key_cs = (_norm(name), state)
            self.city_state[key_cs] = (lat, lon, label)
            # First occurrence in cities list wins for bare city-name lookups (higher-priority hubs listed first)
            self.city_only.setdefault(_norm(name), (lat, lon, label))

        for alias, target in raw.get("aliases", {}).items():
            resolved = self.resolve_query(target)
            if resolved:
                self.aliases[_norm(alias)] = resolved

    def _state_abbr(self, token: str) -> str | None:
        cleaned = _norm(token).replace(".", "")
        if not cleaned:
            return None
        up = cleaned.upper()
        if up in self.state_by_abbr:
            return up
        if cleaned in self.state_name_to_abbr:
            return self.state_name_to_abbr[cleaned]
        if cleaned == "dc":
            return "DC"
        return None

    def resolve_query(self, query: str) -> tuple[float, float, str] | None:
        """Resolve a user-entered city, 'City, ST', alias, state, or 5-digit ZIP."""
        raw = (query or "").strip()
        if not raw:
            return None

        if _ZIP_RE.match(raw):
            prefix = raw[:3]
            if prefix in self.zip_prefixes:
                lat, lon, label = self.zip_prefixes[prefix]
                return float(lat), float(lon), str(label)
            return None

        n = _norm(raw)
        if n in self.aliases:
            return self.aliases[n]

        parts = [p.strip() for p in raw.split(",") if p.strip()]
        if len(parts) >= 2:
            city_tok = _norm(parts[0])
            st = self._state_abbr(parts[1])
            if st and (city_tok, st) in self.city_state:
                return self.city_state[(city_tok, st)]
            if city_tok in self.aliases:
                return self.aliases[city_tok]
            if st and st in self.state_by_abbr:
                return self.state_by_abbr[st]

        if n in self.city_only:
            return self.city_only[n]
        st = self._state_abbr(n)
        if st and st in self.state_by_abbr:
            return self.state_by_abbr[st]
        return None

    def _resolve_segment(self, segment: str) -> tuple[float, float, str] | None:
        seg = segment.strip()
        if not seg:
            return None

        # Ignore obviously non-US standalone segments (except London, KY)
        if _NON_US_SEGMENT_RE.search(seg):
            return None

        # Handle "US-CA-Menlo Park"
        m = _US_PREFIX_RE.match(seg)
        if m:
            st = m.group(1).upper()
            city = _norm(m.group(2))
            if (city, st) in self.city_state:
                return self.city_state[(city, st)]
            if city in self.aliases:
                return self.aliases[city]
            if st in self.state_by_abbr:
                return self.state_by_abbr[st]

        # Handle "CA - San Francisco"
        m = _STATE_PREFIX_RE.match(seg)
        if m:
            st = m.group(1).upper()
            if st in self.state_by_abbr:
                city = _norm(_STRIP_NOISE_RE.sub(" ", m.group(2)))
                if (city, st) in self.city_state:
                    return self.city_state[(city, st)]
                if city in self.aliases:
                    return self.aliases[city]
                return self.state_by_abbr[st]

        # Strip noise markers like "(HQ)", "United States", "Hybrid", "Remote -", "Office"
        cleaned = _STRIP_NOISE_RE.sub(" ", seg)
        # Handle "Betterment HQ - New York City" or "New York City - US"
        cleaned = re.sub(r"\s*-\s*", ", ", cleaned)
        cleaned = re.sub(r",\s*,+", ", ", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.-:/")
        if not cleaned:
            return None

        # Check direct alias / full match first
        nc = _norm(cleaned)
        if nc in self.aliases:
            return self.aliases[nc]

        parts = [p.strip() for p in cleaned.split(",") if p.strip()]
        # Try consecutive (city, state) pairs inside comma-separated strings
        for idx in range(len(parts) - 1):
            city_tok = _norm(parts[idx])
            st = self._state_abbr(parts[idx + 1])
            if st:
                if (city_tok, st) in self.city_state:
                    return self.city_state[(city_tok, st)]
                if city_tok in self.aliases:
                    return self.aliases[city_tok]
                # Try city only if it matches a city in that state or strip trailing words
                if city_tok in self.city_only:
                    c_lat, c_lon, c_lbl = self.city_only[city_tok]
                    if c_lbl.endswith(f", {st}"):
                        return c_lat, c_lon, c_lbl
                # Fall back to state centroid rather than a wrong-state city
                return self.state_by_abbr[st]

        # Check each token against aliases / cities / states
        for part in parts:
            np = _norm(part)
            if np in self.aliases:
                return self.aliases[np]
            if np in self.city_only:
                return self.city_only[np]

        for alias_key, val in self.aliases.items():
            if len(alias_key) >= 4 and re.search(rf"\b{re.escape(alias_key)}\b", nc):
                return val

        for part in parts:
            st = self._state_abbr(part)
            if st and st in self.state_by_abbr:
                return self.state_by_abbr[st]

        return None

    def geocode_location(
        self, location: str
    ) -> tuple[float | None, float | None, str | None, list[list[float]]]:
        """Return (lat, lon, city_label, extra_points) for a raw ATS location string.

        Handles multi-location strings separated by ';', '|', '•', or ' or '.
        """
        raw = (location or "").strip()
        if not raw:
            return None, None, None, []

        segments = [s.strip() for s in _SPLIT_RE.split(raw) if s.strip()]
        seen_labels: set[str] = set()
        resolved_list: list[tuple[float, float, str]] = []

        for seg in segments:
            hit = self._resolve_segment(seg)
            if hit and hit[2] not in seen_labels:
                seen_labels.add(hit[2])
                resolved_list.append(hit)

        if not resolved_list:
            # One last pass on the whole string (handles comma-joined multi-city strings)
            hit = self._resolve_segment(raw)
            if hit:
                resolved_list.append(hit)

        if not resolved_list:
            return None, None, None, []

        # Prefer city-level coordinates over state-centroid fallbacks when both exist
        resolved_list.sort(key=lambda item: 0 if "," in item[2] else 1)

        primary_lat, primary_lon, primary_label = resolved_list[0]
        extra = [
            [round(lat, 4), round(lon, 4)]
            for lat, lon, _ in resolved_list[:6]
        ]
        # Only attach geo_points array when there are 2+ distinct locations to keep JSON lean
        return (
            round(primary_lat, 4),
            round(primary_lon, 4),
            primary_label,
            extra if len(extra) > 1 else [],
        )


def export_us_cities_js(
    json_path: str | Path = DEFAULT_CITIES_PATH,
    js_path: str | Path | None = None,
) -> Path:
    """Write dashboard/us_cities.js wrapper so file:// browsing works with zero CORS errors."""
    jp = Path(json_path)
    out = Path(js_path) if js_path else jp.with_suffix(".js")
    raw_text = jp.read_text(encoding="utf-8")
    out.write_text(f"window.US_CITIES = {raw_text};\n", encoding="utf-8")
    return out
