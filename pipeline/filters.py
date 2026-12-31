"""Role family classification, experience bucketing, and nationwide US location filtering."""

from __future__ import annotations

import re
from typing import Any

from pipeline.models import RoleFamily

ExperienceLevel = str  # "Entry / New Grad" | "Mid" | "Senior"

_ENTRY_TITLE_RE = re.compile(
    r"\b(?:intern(?:ship)?|co-?op|new\s+grad(?:uate)?|entry[\s-]?level|junior|jr\.?|associate|"
    r"early[\s-]?career|university\s+grad(?:uate)?|campus|apprentice|level\s*i\b|\bengineer\s+i\b|"
    r"\bscientist\s+i\b|\banalyst\s+i\b|\bdeveloper\s+i\b)\b",
    re.IGNORECASE,
)
_MID_LEVEL_NUM_RE = re.compile(
    r"\b(?:engineer|scientist|analyst|developer)\s+(?:ii|2)\b", re.IGNORECASE
)
_SENIOR_TITLE_RE = re.compile(
    r"\b(?:senior|sr\.?|staff|principal|lead|manager|director|vp|vice\s+president|head\s+of|"
    r"architect|distinguished|fellow|executive|chief|team\s+lead|tech\s+lead|iii|iv|v)\b",
    re.IGNORECASE,
)
_YEARS_REQ_RE = re.compile(
    r"\b(\d{1,2})\s*(?:\+|-\s*\d{1,2}|to\s*\d{1,2})?\s*\+?\s*years?(?:\s+of)?\s+"
    r"(?:[\w/+-]+\s+){0,2}experience",
    re.IGNORECASE,
)

# All 50 US states + DC (full names, excluding ambiguous "in"/"or"/"me"/"hi"/"la"/"id"/"de"/"ok" bare codes)
_US_STATE_NAMES_RE = re.compile(
    r"\b(?:alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|"
    r"district\s+of\s+columbia|florida|georgia|hawaii|idaho|illinois|indiana|iowa|kansas|"
    r"kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|"
    r"missouri|montana|nebraska|nevada|new\s+hampshire|new\s+jersey|new\s+mexico|new\s+york|"
    r"north\s+carolina|north\s+dakota|ohio|oklahoma|oregon|pennsylvania|rhode\s+island|"
    r"south\s+carolina|south\s+dakota|tennessee|texas|utah|vermont|virginia|washington|"
    r"west\s+virginia|wisconsin|wyoming)\b",
    re.IGNORECASE,
)

# Match ", CA" / "US-CA" / "CA;" / "(NY)" state abbreviations cleanly
_US_STATE_ABBR = (
    r"AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|"
    r"NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY"
)
_US_STATE_CODE_RE = re.compile(
    rf"(?:,\s*(?:{_US_STATE_ABBR})\b|\bUS-(?:{_US_STATE_ABBR})\b|\((?:{_US_STATE_ABBR})\))",
)

# Major US cities that ATS boards occasionally list without state suffix
_US_MAJOR_CITIES_RE = re.compile(
    r"\b(?:san\s+francisco|bay\s+area|silicon\s+valley|menlo\s+park|palo\s+alto|mountain\s+view|"
    r"sunnyvale|cupertino|san\s+jose|oakland|los\s+angeles|san\s+diego|irvine|santa\s+monica|"
    r"culver\s+city|new\s+york\s+city|nyc|manhattan|brooklyn|seattle|bellevue|redmond|boston|"
    r"cambridge,\s*ma|chicago|austin|dallas|houston|san\s+antonio|fort\s+worth|plano|irving|"
    r"denver|boulder|atlanta|miami|philadelphia|pittsburgh|washington,?\s*d\.?c\.?|arlington,\s*va|"
    r"reston|mclean|raleigh|durham|charlotte|nashville|salt\s+lake\s+city|phoenix|scottsdale|"
    r"portland|minneapolis|detroit|ann\s+arbor|columbus|cleveland|cincinnati|indianapolis|"
    r"kansas\s+city|st\.?\s*louis|las\s+vegas|tampa|orlando|jacksonville|san\s+mateo|"
    r"redwood\s+city|south\s+san\s+francisco|el\s+segundo|hawthorne|costa\s+mesa|long\s+beach|"
    r"starbase|boca\s+chica|mcgregor|kennedy\s+space\s+center|cape\s+canaveral|huntsville|"
    r"colorado\s+springs|san\s+antonio|jbsa|lackland|randolph|fort\s+sam)\b",
    re.IGNORECASE,
)

_US_COUNTRY_RE = re.compile(
    r"\b(?:united\s+states|u\.s\.a\.?|usa|north\s+america|americas|worldwide|global)\b|"
    r"(?:^|[\s,;/(\-])US(?:$|[\s,;/)\-])",
)

# Clearly non-US-only indicators (only used to reject when NO US indicator is present)
_NON_US_RE = re.compile(
    r"\b(?:uk|u\.k\.|united\s+kingdom|london|england|scotland|ireland|dublin|europe|eu|emea|"
    r"germany|berlin|munich|hamburg|france|paris|netherlands|amsterdam|spain|madrid|barcelona|"
    r"italy|milan|sweden|stockholm|norway|oslo|denmark|copenhagen|finland|helsinki|switzerland|"
    r"zurich|geneva|poland|warsaw|krakow|czech|prague|austria|vienna|belgium|brussels|portugal|"
    r"lisbon|romania|bucharest|hungary|budapest|canada|toronto|vancouver|montreal|ottawa|"
    r"waterloo|calgary|india|bengaluru|bangalore|hyderabad|mumbai|delhi|pune|chennai|gurgaon|"
    r"noida|singapore|japan|tokyo|korea|seoul|china|beijing|shanghai|hong\s+kong|taiwan|taipei|"
    r"australia|sydney|melbourne|new\s+zealand|israel|tel\s+aviv|brazil|sao\s+paulo|mexico|"
    r"mexico\s+city|cdmx|argentina|buenos\s+aires|colombia|bogota|chile|santiago|latam|apac|"
    r"philippines|manila|vietnam|indonesia|jakarta|thailand|bangkok|uae|dubai|south\s+africa|"
    r"nigeria|kenya|egypt|remote\s*-\s*(?:eu|uk|emea|apac|latam|canada|india))\b",
    re.IGNORECASE,
)

_SATX_RE = re.compile(
    r"san\s+antonio|\bsatx\b|\bjbsa\b|\blackland\b|\bfort\s+sam\b|\brandolph\b",
    re.IGNORECASE,
)
_TEXAS_RE = re.compile(
    r"\btexas\b|,\s*tx\b|\bUS-TX\b|\(tx\)|\baustin\b|\bdallas\b|\bhouston\b|\bfort\s+worth\b|"
    r"\bplano\b|\birving\b|\bfrisco\b|\bround\s+rock\b|\bstarbase\b|\bboca\s+chica\b|\bmcgregor\b",
    re.IGNORECASE,
)
_REMOTE_RE = re.compile(
    r"\bremote\b|\banywhere\b|\bwork\s+from\s+home\b|\bworldwide\b|\bdistributed\b|\blocation\s+negotiable\b",
    re.IGNORECASE,
)
_HYBRID_RE = re.compile(r"\bhybrid\b", re.IGNORECASE)

DEFAULT_TRACKS: list[dict[str, str]] = [
    {"id": "CS", "label": "CS / SWE", "short_label": "CS", "color": "#f472b6", "group": "engineering", "group_label": "Software & Systems"},
    {"id": "DA", "label": "DA", "short_label": "DA", "color": "#38bdf8", "group": "data", "group_label": "Data & Analytics"},
    {"id": "DE", "label": "DE", "short_label": "DE", "color": "#34d399", "group": "data", "group_label": "Data & Analytics"},
    {"id": "DS", "label": "DS", "short_label": "DS", "color": "#a78bfa", "group": "data", "group_label": "Data & Analytics"},
    {"id": "AE", "label": "AE", "short_label": "AE", "color": "#fbbf24", "group": "data", "group_label": "Data & Analytics"},
]


def classify_work_mode(location: str, is_remote: bool = False) -> str:
    """Return neutral work mode: 'Remote' | 'Hybrid' | 'On-site'."""
    text = (location or "").strip()
    if _HYBRID_RE.search(text):
        return "Hybrid"
    if is_remote or _REMOTE_RE.search(text):
        return "Remote"
    return "On-site"


def classify_experience_level(title: str, description: str = "") -> ExperienceLevel:
    """Classify a posting as 'Entry / New Grad', 'Mid', or 'Senior'."""
    t = (title or "").strip()
    if _SENIOR_TITLE_RE.search(t):
        return "Senior"
    if _ENTRY_TITLE_RE.search(t):
        return "Entry / New Grad"
    if _MID_LEVEL_NUM_RE.search(t):
        return "Mid"

    years_found = [
        int(m.group(1))
        for m in _YEARS_REQ_RE.finditer(description or "")
        if 0 < int(m.group(1)) <= 20
    ]
    if years_found:
        min_years = min(years_found)
        max_years = max(years_found)
        if min_years >= 5 or max_years >= 7:
            return "Senior"
        if min_years <= 2 and max_years <= 2:
            return "Entry / New Grad"
    return "Mid"


def is_us_location(location: str, is_remote: bool = False) -> bool:
    """Return True for valid US locations (nationwide cities/states + Remote US).

    Rejects clearly non-US-only postings (EU/UK/India/Canada/APAC/LATAM with no US option).
    """
    text = (location or "").strip()
    if not text or text.lower() == "unspecified":
        return bool(is_remote)

    # Check positive US signals first — handles multi-location strings like "Austin, TX; London, UK"
    if (
        _SATX_RE.search(text)
        or _TEXAS_RE.search(text)
        or _US_STATE_NAMES_RE.search(text)
        or _US_STATE_CODE_RE.search(text)
        or _US_MAJOR_CITIES_RE.search(text)
        or _US_COUNTRY_RE.search(text)
    ):
        return True

    # Bare "Remote" with no foreign country restriction counts as Remote US candidate
    if _NON_US_RE.search(text):
        return False

    if is_remote or _REMOTE_RE.search(text):
        return True

    # Ambiguous city string with neither US nor non-US indicator -> reject to stay US-focused
    return False


class JobFilter:
    """Filters job titles into config-driven role tracks and applies nationwide US filtering."""

    def __init__(self, config: dict[str, Any]) -> None:
        roles_cfg = config.get("roles", {})
        patterns_cfg: dict[str, list[str]] = roles_cfg.get("patterns", {})
        raw_tracks = roles_cfg.get("tracks")

        if isinstance(raw_tracks, list) and raw_tracks:
            self.tracks: list[dict[str, str]] = [
                {
                    "id": str(t["id"]),
                    "label": str(t.get("label") or t["id"]),
                    "short_label": str(t.get("short_label") or t["id"]),
                    "color": str(t.get("color") or "#94a3b8"),
                    "group": str(t.get("group") or "other"),
                    "group_label": str(t.get("group_label") or str(t.get("group") or "Other").title()),
                }
                for t in raw_tracks
                if isinstance(t, dict) and t.get("id")
            ]
        else:
            self.tracks = [dict(t) for t in DEFAULT_TRACKS]

        configured_include = roles_cfg.get("include_families")
        if configured_include is not None:
            self.include_families: set[str] = {str(f) for f in configured_include}
        else:
            self.include_families = {t["id"] for t in self.tracks}

        # Preserve YAML order of `patterns` (keeps specific tracks like AE ahead of DE/DA)
        ordered_families: list[str] = list(patterns_cfg.keys())
        for t in self.tracks:
            if t["id"] not in ordered_families:
                ordered_families.append(t["id"])
        self.pattern_order: list[str] = ordered_families

        self.role_patterns: dict[RoleFamily, list[re.Pattern[str]]] = {}
        for family in self.pattern_order:
            patterns = patterns_cfg.get(family, [])
            self.role_patterns[family] = [re.compile(p, re.IGNORECASE) for p in patterns]

        self.exclude_patterns = [
            re.compile(p, re.IGNORECASE)
            for p in roles_cfg.get("exclude_title_keywords", [])
        ]

        loc_cfg = config.get("locations", {})
        self.location_filter_enabled: bool = bool(loc_cfg.get("enabled", True))
        self.mode: str = str(loc_cfg.get("mode", "nationwide_us")).lower()
        self.allow_all_if_empty: bool = bool(loc_cfg.get("allow_all_if_empty", True))
        self.active_location_patterns: list[re.Pattern[str]] = []
        for toggle_cfg in loc_cfg.get("toggles", {}).values():
            if toggle_cfg.get("enabled", False):
                for pat in toggle_cfg.get("patterns", []):
                    self.active_location_patterns.append(re.compile(pat, re.IGNORECASE))

    def classify_role(self, title: str) -> RoleFamily | None:
        """Return the matching configured role track ID, or None if not a target role."""
        cleaned = (title or "").strip()
        if not cleaned:
            return None
        for pat in self.exclude_patterns:
            if pat.search(cleaned):
                return None

        for family in self.pattern_order:
            if family not in self.include_families:
                continue
            for pat in self.role_patterns.get(family, []):
                if pat.search(cleaned):
                    return family
        return None

    def matches_location(self, location: str, is_remote: bool = False) -> bool:
        """Return True if posting matches nationwide US filter (or configured legacy toggles)."""
        if not self.location_filter_enabled:
            return True
        if self.mode == "nationwide_us":
            return is_us_location(location, is_remote=is_remote)

        if not self.active_location_patterns:
            return self.allow_all_if_empty
        text = (location or "").strip()
        if is_remote:
            if text.lower() in {"", "unspecified", "remote"}:
                text = "Remote US"
            elif re.search(
                r"\b(?:usa|u\.s\.|united states|us|americas|north america|anywhere)\b",
                text,
                re.IGNORECASE,
            ):
                text = f"Remote {text}"
        elif re.search(r"^(?:us|usa|united states|u\.s\.)$", text, re.IGNORECASE):
            text = f"Remote {text}"
        return any(pat.search(text) for pat in self.active_location_patterns)

    def match_location_bucket(self, location: str, is_remote: bool = False) -> str:
        """Neutral work-mode bucket: 'Remote' | 'Hybrid' | 'On-site' | 'Other'."""
        text = (location or "").strip()
        if _HYBRID_RE.search(text):
            return "Hybrid"
        if is_remote or _REMOTE_RE.search(text):
            if is_us_location(text, is_remote=True):
                return "Remote"
        if is_us_location(text, is_remote=is_remote):
            return "On-site"
        return "Other"
