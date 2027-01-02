"""Role family classification, experience bucketing, and nationwide US location filtering."""

from __future__ import annotations

import re
from typing import Any

from pipeline.models import RoleFamily

ExperienceLevel = str  # "Entry / New Grad" | "Mid" | "Senior"
ExpBucket = str  # "First Job (0–1 yr)" | "Junior (1–2 yr)" | "Mid (3–4 yr)" | "Senior (5+ yr)" | "Unspecified"

EXP_BUCKET_FIRST_JOB = "First Job (0–1 yr)"
EXP_BUCKET_JUNIOR = "Junior (1–2 yr)"
EXP_BUCKET_MID = "Mid (3–4 yr)"
EXP_BUCKET_SENIOR = "Senior (5+ yr)"
EXP_BUCKET_UNSPECIFIED = "Unspecified"

INTERN_ELIG_REQUIRES_ENROLLMENT = "Requires Enrollment"
INTERN_ELIG_GRAD_ONLY = "Grad-Degree Only"
INTERN_ELIG_RECENT_GRAD_OK = "Recent Grad OK"
INTERN_ELIG_UNCLEAR = "Unclear (Check Posting)"

DEGREE_LEVEL_PHD_REQUIRED = "PhD Required"
DEGREE_LEVEL_MASTERS_REQUIRED = "Master's Required"

_INTERN_TITLE_RE = re.compile(
    r"\b(?:intern(?:ship)?|co-?op|apprentice(?:ship)?)\b",
    re.IGNORECASE,
)

# Grad-degree-only internship patterns (checked in title first, then description)
_INTERN_GRAD_ONLY_TITLE_RE = re.compile(
    r"\b(?:ph\.?d\.?|doctorate|master['\u2019]?s|m\.?s\.?\s+(?:intern|only|candidate)|graduate\s+(?:student|intern))\b",
    re.IGNORECASE,
)
_INTERN_GRAD_ONLY_DESC_RE = re.compile(
    r"(?:"
    r"(?:currently\s+)?(?:pursuing|enrolled\s+in)\s+(?:a\s+|an\s+|their\s+|your\s+)?(?:ph\.?d\.?|doctorate|master['\u2019]?s|m\.?s\.?|m\.?a\.?|graduate\s+(?:degree|program))"
    r"|ph\.?d\.?\s+(?:candidate|student|only|required)"
    r"|master['\u2019]?s\s+(?:or\s+ph\.?d\.?\s+)?(?:candidate|student|only|required|machine\s+learning\s+engineering\s+internship)"
    r"|enrolled\s+in\s+(?:a\s+|an\s+)?(?:graduate|master['\u2019]?s|m\.?s\.?|ph\.?d\.?)\s+(?:program|degree)"
    r"|in\s+at\s+least\s+the\s+\w+\s+year\s+of\s+(?:a\s+)?ph\.?d"
    r"|looking\s+for\s+(?:talented\s+)?ph\.?d\.?(?:\s+and\s+master['\u2019]?s)?"
    r"|offer\s+(?:master['\u2019]?s|ph\.?d\.?)\s+[\w\s]{0,30}internship"
    r"|for\s+(?:master['\u2019]?s|ph\.?d\.?)\s+(?:students|candidates)"
    r")",
    re.IGNORECASE,
)
_BACHELORS_ALSO_OK_RE = re.compile(
    r"\b(?:bachelor['\u2019]?s|b\.?s\.?|undergraduate)\s+(?:or|,|/|and)\s+(?:master['\u2019]?s|m\.?s\.?|ph\.?d\.?)",
    re.IGNORECASE,
)

# Current school enrollment required patterns
_INTERN_ENROLLMENT_DESC_RE = re.compile(
    r"(?:"
    r"currently\s+enrolled"
    r"|current\s+enrollment\s+in"
    r"|must\s+be\s+(?:currently\s+)?enrolled"
    r"|enrolled\s+(?:full[\s-]?time|at\s+an\s+accredited|in\s+(?:a|an|your)\s+(?:bachelor['\u2019]?s|undergraduate|master['\u2019]?s|m\.?s\.?|ph\.?d\.?|bs|degree|university|college|accredited))"
    r"|returning\s+to\s+(?:school|your\s+degree|a\s+degree|university|college|full[\s-]?time\s+study|full[\s-]?time\s+education)"
    r"|must\s+return\s+to\s+(?:school|university|college|your\s+degree)"
    r"|currently\s+pursuing\s+(?:a\s+|an\s+|your\s+)?(?:degree|bachelor['\u2019]?s|b\.?s\.?|undergraduate|computer\s+science|data\s+science|stem|certificate)"
    r"|pursuing\s+(?:a\s+|an\s+|your\s+)?(?:bachelor['\u2019]?s|undergraduate|degree|computer\s+science|software\s+engineering|data\s+science|bs|b\.?s\.?)"
    r"|pursuit\s+of\s+(?:a\s+|an\s+)?(?:bachelor['\u2019]?s|master['\u2019]?s|undergraduate|degree|b\.?s\.?)"
    r"|students?\s+pursuing\s+(?:a\s+|an\s+)?[\w\s/,-]{2,35}"
    r"|entering\s+(?:their|your)\s+final\s+year\s+before\s+graduating"
    r"|rising\s+(?:junior|senior)"
    r"|graduating\s+(?:in|between|by|after)\s+(?:(?:spring|summer|fall|winter|may|june|july|august|aug|december|dec)\s+)?(?:2027|2028|2029)"
    r"|expected\s+(?:to\s+graduate|graduation)\s+(?:date\s+)?(?:of\s+|in\s+|between\s+)?(?:(?:spring|summer|fall|winter|may|june|july|august|aug|december|dec)\s+)?(?:2027|2028|2029)"
    r"|(?:must\s+have\s+|with\s+)?at\s+least\s+(?:one|1)\s+(?:semester|quarter|term)\s+remaining"
    r"|demand\s+from\s+undergrads"
    r")",
    re.IGNORECASE,
)

# Recent Bachelor's graduate explicitly welcomed
_INTERN_RECENT_GRAD_RE = re.compile(
    r"(?:"
    r"open\s+to\s+recent\s+grad(?:uate)?s?\b"
    r"|recent\s+grad(?:uate)?s?\s+(?:are\s+)?(?:welcome|encouraged|eligible|may\s+apply)\b"
    r"|graduated\s+within\s+(?:the\s+)?(?:last|past)\s+\d+"
    r"|recent\s+grad(?:uate)?s?\s+with\s+(?:a\s+)?(?:bachelor['\u2019]?s|b\.?s\.?|degree)\b"
    r"|completed\s+(?:a\s+|their\s+|your\s+)?(?:bachelor['\u2019]?s|b\.?s\.?|undergraduate)\s+degree\b"
    r"|new\s+grad(?:uate)?s?\s+(?:are\s+)?(?:welcome|encouraged|eligible)\b"
    r"|graduating\s+between\s+[^.;\n]{0,30}2026\b"
    r"|\brecent\s+(?:college\s+|university\s+)?grad(?:uate)?s?\b(?!\s+and\s+past\s+interns)"
    r")",
    re.IGNORECASE,
)

_ENTRY_TITLE_RE = re.compile(
    r"\b(?:intern(?:ship)?|co-?op|new\s+grad(?:uate)?|entry[\s-]?level|junior|jr\.?|associate|"
    r"early[\s-]?career|university\s+grad(?:uate)?|campus|apprentice|level\s*i\b|\bengineer\s+i\b|"
    r"\bscientist\s+i\b|\banalyst\s+i\b|\bdeveloper\s+i\b)\b",
    re.IGNORECASE,
)
_STRICT_ENTRY_TITLE_RE = re.compile(
    r"\b(?:intern(?:ship)?|co-?op|new\s+grad(?:uate)?|entry[\s-]?level|junior|jr\.?|"
    r"early[\s-]?career|university\s+grad(?:uate)?|campus|apprentice|level\s*i\b|"
    r"\bengineer\s+i\b|\bscientist\s+i\b|\banalyst\s+i\b|\bdeveloper\s+i\b)\b",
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
    r"\b(\d{1,2})\s*(?:\+|[-–—]\s*\d{1,2}|to\s*\d{1,2})?\s*\+?\s*years?(?:\s+of)?\s+"
    r"(?:[\w/+-]+\s+){0,2}experience",
    re.IGNORECASE,
)

# Capture structured years-of-experience requirements (single number, range, "at least X", "minimum of X", "up to X").
_UP_TO_YEARS_RE = re.compile(
    r"\bup\s+to\s+(\d{1,2})\s+years?(?:\s+of)?(?:\s+[^\n.;,]{0,65}?\bexperience\b)?",
    re.IGNORECASE,
)

_STRUCTURED_YEARS_RE = re.compile(
    r"(?<!\w)(?:(up\s+to|at\s+least|minimum\s+of|minimum)\s+)?(\d{1,2})\s*"
    r"(?:(?:-|–|—|to)\s*(\d{1,2}))?\s*(\+)?\s*years?"
    r"(?:"
    r"(?:\s+of)?\s+[^\n.;]{0,75}?\bexperience\b"
    r"|(?:\s+of)?\s+in\s+(?:a\s+|an\s+|the\s+)?(?:software|engineering|data|analytics|ml|security|cybersecurity|grc|compliance|audit|technical|related|similar|production|industry|professional|commercial|full[\s-]?time)"
    r"|\s+for\s+(?:ph\.?d|master|bachelor|bs|ba|ms|m\.?s\.|b\.?s\.)"
    r"|(?:\s+of\s+[\w/+#.-]+)?(?=\s*(?:[,.;:\n()\-–—]|$))"
    r")",
    re.IGNORECASE,
)

# Require an experience/qualifying cue if the bare trailing lookahead branch matched
_QUALIFYING_YEAR_CONTEXT_RE = re.compile(
    r"\b(?:experience|exp\.?|required|must\s+have|minimum|at\s+least|background|working|building|developing|leading|managing|auditing|programming|coding|using|with|in\s+(?:a|an|the|software|engineering|data|analytics|ml|security|cybersecurity|grc|compliance|audit|technical|related|similar|production|industry|professional|commercial|full[\s-]?time)|for\s+(?:ph\.?d|master|bachelor|bs|ba|ms|m\.?s\.|b\.?s\.))\b",
    re.IGNORECASE,
)

# Section heading detectors (applied line-by-line after stripping markdown/bullet punctuation)
_PREFERRED_HEADING_RE = re.compile(
    r"^(?:"
    r"preferred\s+(?:skills|qualifications?|experience|requirements?|background|attributes|credentials|criteria)(?:\s+(?:and|&)\s+[\w\s]+)?|"
    r"(?:additional|bonus|desired|optional)\s+(?:skills|qualifications?|experience|requirements?|credentials)(?:\s+(?:and|&)\s+[\w\s]+)?|"
    r"preferred|"
    r"nice[\s-]to[\s-]haves?(?:\s+(?:skills|qualifications?|experience))?|"
    r"bonus(?:\s+points|\s+skills|\s+qualifications?)?|"
    r"(?:a\s+)?plus(?:es)?|"
    r"desired(?:\s+skills|\s+qualifications?)?|"
    r"what\s+(?:will\s+make\s+you\s+stand\s+out|sets\s+you\s+apart|makes\s+you\s+a\s+great\s+fit|would\s+be\s+a\s+plus)|"
    r"these\s+qualifications?\s+would\s+be\s+nice\s+to\s+have|"
    r"it['\u2019]?s\s+a\s+plus\s+if\b"
    r")$",
    re.IGNORECASE,
)
_OTHER_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:itar|export\s+control|security\s+clearance|clearance|equal\s+opportunity|eeo|accommodations?|disability)\b|"
    r"(?:pay\s+transparency|compensation|salary|benefits|perks|total\s+rewards)\b|"
    r"(?:about|who\s+we\s+are|our\s+(?:mission|team|company|values|culture|benefits|story))\b|"
    r"(?:(?:key\s+|core\s+|primary\s+)?responsibilities|what\s+you(?:['\u2019]ll|\s+will)\s+(?:do|get\s+to\s+do)|job\s+duties|duties|role\s+overview|position\s+summary|overview|the\s+role|in\s+this\s+role|your\s+impact|what\s+to\s+expect)\b|"
    r"(?:how\s+to\s+apply|application\s+process|interview\s+process|hiring\s+process|additional\s+information|important\s+information|work\s+authorization|physical\s+demands|travel|disclaimer)\b"
    r")",
    re.IGNORECASE,
)
_REQUIRED_HEADING_RE = re.compile(
    r"^(?:"
    r"(?:basic|minimum|required|core|essential|key|technical)\s+(?:qualifications?|requirements?|skills|experience|criteria|must[\s-]haves?)(?:\s+(?:and|&)\s+[\w\s]+)?|"
    r"requirements?(?:\s+(?:and|&)\s+qualifications?)?|"
    r"qualifications?(?:\s+(?:and|&)\s+requirements?)?|"
    r"must[\s-]haves?(?:\s+skills|\s+qualifications?)?|"
    r"required|"
    r"what\s+you(?:['\u2019]ll|\s+will|\s+need|\s+must)\s+(?:need|bring(?:\s+these\s+qualifications?)?|have)\b|"
    r"what\s+we(?:['\u2019]re|\s+are)\s+looking\s+for\b|"
    r"who\s+you\s+are\b|"
    r"skills\s+(?:and|&)\s+experience|"
    r"experience\s+(?:and|&)\s+qualifications?"
    r")$",
    re.IGNORECASE,
)

# Match "OR 2+ years ... in lieu of a degree" / "OR 3+ years ... without a degree" so degree-eligible roles aren't bumped up.
_IN_LIEU_OF_DEGREE_RE = re.compile(
    r"(?:;\s*|\b)(?:or\s+)?\d{1,2}\s*(?:[-–—to]+\s*\d{1,2})?\s*\+?\s*years?"
    r"(?:(?!\bor\s+\d)[^.;\n]){0,140}?"
    r"(?:in\s+lieu\s+of\s+(?:a\s+)?|without\s+(?:a\s+)?)(?:bachelor|bs|ba|degree|college|university|education)",
    re.IGNORECASE,
)

# Clauses that describe historical/company age or non-requirement mentions to skip
_NON_REQ_BEFORE_RE = re.compile(
    r"(?:over\s+the\s+past|in\s+the\s+last|past|last|nearly|almost|for\s+over|"
    r"celebrating|founded|history\s+of|serving\s+(?:customers|clients)\s+for)\s*$",
    re.IGNORECASE,
)
_NON_REQ_AFTER_RE = re.compile(
    r"^\s*(?:of\s+)?(?:"
    r"company\s+history|history|in\s+business|serving\s+customers|serving\s+clients|"
    r"of\s+growth|of\s+innovation|of\s+excellence|ago|in\s+the\s+making|of\s+operating"
    r")\b",
    re.IGNORECASE,
)
_NON_REQ_MATCH_RE = re.compile(
    r"\b(?:"
    r"company\s+history|of\s+history|in\s+business|serving\s+customers|serving\s+clients|"
    r"of\s+growth|of\s+innovation|of\s+excellence|ago|in\s+the\s+making|"
    r"operating\s+history|combined\s+experience"
    r")\b",
    re.IGNORECASE,
)
_OPTIONAL_AFTER_RE = re.compile(
    r"^\s*(?:\([^)]*prefer[^)]*\)|is\s+a\s+plus|a\s+plus|preferred|bonus|nice\s+to\s+have|"
    r"ago|in\s+the\s+making|of\s+growth|of\s+innovation|of\s+history)",
    re.IGNORECASE,
)
_OPTIONAL_BEFORE_RE = re.compile(
    r"(?:preferred|bonus|nice\s+to\s+have|plus)\s*[:,-]?\s*$",
    re.IGNORECASE,
)
_ACADEMIC_ONLY_AFTER_RE = re.compile(
    r"^\s*(?:of\s+)?(?:academic|school|college|university|coursework|classroom|student)\b",
    re.IGNORECASE,
)
_ACADEMIC_ONLY_MATCH_RE = re.compile(
    r"\b(?:of\s+)?(?:academic|school|college|university|coursework|classroom|student)\s+(?:projects?|experience|work)\b",
    re.IGNORECASE,
)

# Explicit First-Job / 0-year signals in title or description
_FIRST_JOB_SIGNAL_RE = re.compile(
    r"\b(?:"
    r"0\s*(?:[-–—]|to)\s*1\s*\+?\s*years?|"
    r"0\s*\+?\s*years?(?:\s+of)?\s+(?:[\w/+-]+\s+){0,2}experience|"
    r"zero\s+years?(?:\s+of)?\s+experience|"
    r"no\s+(?:prior|previous|formal|professional|full[\s-]?time|industry)\s+(?:work\s+|industry\s+)?experience|"
    r"no\s+experience\s+(?:required|necessary|needed)|"
    r"new\s+grad(?:uate)?s?|"
    r"university\s+grad(?:uate)?s?|"
    r"recent\s+(?:college\s+|university\s+)?grad(?:uate)?s?|"
    r"early[\s-]?career|"
    r"entry[\s-]?level|"
    r"academic(?:\s+or\s+|\s*/\s*|\s+and\s+)personal\s+projects?|"
    r"personal\s+projects?|"
    r"school\s+projects?|"
    r"class\s+projects?|"
    r"academic\s+projects?|"
    r"capstone\s+projects?|"
    r"relevant\s+coursework|"
    r"internship\s+or\s+research\s+experience"
    r")\b",
    re.IGNORECASE,
)

# Detect 2026 / 2027 new-grad cohort year labels
_COHORT_YEAR_TITLE_RE = re.compile(r"\b(2026|2027)\b")
_COHORT_YEAR_DESC_RE = re.compile(
    r"(?:graduat(?:e|ing)\s+(?:in|by|between|from)\s+(?:(?:spring|summer|fall|winter|may|june|december|dec|august|aug)\s+)?(2026|2027)"
    r"|class\s+of\s+(2026|2027)"
    r"|new\s+grad(?:uate)?\s*[\(\[-–—]?\s*(2026|2027)"
    r"|(2026|2027)\s+new\s+grad(?:uate)?)",
    re.IGNORECASE,
)

# Detect PhD/Master's/Bachelor's tiered statements like "1-4+ years for PhDs or 3-5+ years for Master's"
# or "3+ years of applied ML experience (Master's), OR 1+ year of applied ML experience (PhD)".
_DEGREE_EXPERIENCE_RE = re.compile(
    r"(\d{1,2})\s*(?:(?:[-–—]|to)\s*(\d{1,2}))?\s*\+?\s*years?"
    r"(?:(?![.;,\n]|\bor\b).){0,55}?"
    r"\b(ph\.?d|master|m\.?s\.?|bachelor|b\.?s\.?)\b",
    re.IGNORECASE,
)
_PHD_TIER_AFTER_RE = re.compile(
    r"^\s*(?:\([^)]*ph\.?d[^)]*\)|for\s+(?:a\s+)?ph\.?d|with\s+(?:a\s+)?ph\.?d)",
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


def extract_cohort_year(title: str, description: str = "") -> str | None:
    """Return '2026' or '2027' if the role is explicitly a 2026/2027 new-grad cohort."""
    t = (title or "").strip()
    m = _COHORT_YEAR_TITLE_RE.search(t)
    if m:
        return m.group(1)
    dm = _COHORT_YEAR_DESC_RE.search(description or "")
    if dm:
        for grp in dm.groups():
            if grp:
                return grp
    return None


def _clean_heading_line(line: str) -> str:
    """Strip markdown, bullets, numbering, parenthetical hints, and trailing colons from a heading line."""
    s = line.strip()
    s = re.sub(r"^(?:#+\s*|[-*•–—]+\s*|\d+[\.\)]\s*)", "", s)
    s = s.strip().rstrip(":").strip()
    s = re.sub(r"\s*\([^)]{0,30}\)\s*$", "", s).strip().rstrip(":").strip()
    s = re.sub(r"\s+", " ", s)
    return s


def _classify_section_heading(line: str) -> str | None:
    """Return 'required', 'preferred', 'other', or None if the line is not a section heading."""
    raw = line.strip()
    if not raw:
        return None
    cleaned = _clean_heading_line(raw)
    if not cleaned or len(cleaned) > 75 or len(cleaned.split()) > 10:
        return None
    # Skip normal prose sentences ending in a period (unless clearly a colon heading)
    if raw.endswith(".") and not raw.endswith(":"):
        return None
    # Check Preferred BEFORE Required so "Preferred Qualifications" never lands in Required
    if _PREFERRED_HEADING_RE.match(cleaned):
        return "preferred"
    # Check Other BEFORE Required so "ITAR Requirements" / "Responsibilities" reset the section
    if _OTHER_HEADING_RE.match(cleaned):
        return "other"
    if _REQUIRED_HEADING_RE.match(cleaned):
        return "required"
    return None


def _split_description_sections(description: str) -> dict[str, Any]:
    """Split a job description into Required/Basic, Preferred/Bonus, and Other sections."""
    if not description:
        return {
            "required": "",
            "preferred": "",
            "other": "",
            "has_required_section": False,
            "has_preferred_section": False,
            "has_any_section": False,
        }

    buckets: dict[str, list[str]] = {"required": [], "preferred": [], "other": []}
    current = "other"

    for line in description.splitlines():
        heading_kind = _classify_section_heading(line)
        if heading_kind is not None:
            current = heading_kind
            continue
        if line.strip():
            buckets[current].append(line.strip())

    req_text = "\n".join(buckets["required"]).strip()
    pref_text = "\n".join(buckets["preferred"]).strip()
    other_text = "\n".join(buckets["other"]).strip()
    has_req = bool(req_text)
    has_pref = bool(pref_text)
    return {
        "required": req_text,
        "preferred": pref_text,
        "other": other_text,
        "has_required_section": has_req,
        "has_preferred_section": has_pref,
        "has_any_section": has_req or has_pref,
    }


def _bullet_snippet(text: str, start: int, end: int, max_len: int = 160) -> str:
    """Extract the matched bullet/line cleanly, falling back to a window if the line is huge."""
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    line = text[line_start:line_end].strip()
    line = re.sub(r"^(?:[-*•–—]+\s*)", "", line).strip()
    line = re.sub(r"\s+", " ", line)
    if len(line) <= max_len:
        return line
    return _extract_snippet(text, start, end, pad=50, max_len=max_len)


def _parse_years_entries(
    text: str,
    allow_optional_inline: bool = False,
) -> list[dict[str, Any]]:
    """Return structured year requirement dicts from a single section of text.

    Each entry: {"lo": int, "hi": int | None, "is_phd_tier": bool, "snippet": str}.
    Skips company history, unrelated phrases, "in lieu of a degree" clauses,
    academic-only phrases, and (unless allow_optional_inline=True) inline optional markers.
    """
    if not text:
        return []

    # Strip "OR X+ years ... in lieu of a degree" clauses so Bachelor's grads aren't excluded.
    cleaned = _IN_LIEU_OF_DEGREE_RE.sub(" ", text)
    entries: list[dict[str, Any]] = []
    seen_spans: list[tuple[int, int]] = []

    for m in _STRUCTURED_YEARS_RE.finditer(cleaned):
        start, end = m.span()
        if any(not (end <= s or start >= e) for s, e in seen_spans):
            continue

        matched_text = m.group(0)
        prefix_kw = (m.group(1) or "").lower().strip()
        before = cleaned[max(0, start - 36) : start]
        after = cleaned[end : min(len(cleaned), end + 42)]
        local_context = cleaned[max(0, start - 20) : min(len(cleaned), end + 45)]

        # Skip non-requirement company history / unrelated phrases
        if _NON_REQ_BEFORE_RE.search(before):
            continue
        if _NON_REQ_AFTER_RE.search(after):
            continue
        if _NON_REQ_MATCH_RE.search(matched_text):
            continue
        if _ACADEMIC_ONLY_AFTER_RE.search(after) or _ACADEMIC_ONLY_MATCH_RE.search(matched_text):
            continue

        if not allow_optional_inline:
            if _OPTIONAL_BEFORE_RE.search(before):
                continue
            if _OPTIONAL_AFTER_RE.search(after):
                continue

        # Ensure bare "X+ years" matches actually have an experience/qualifying cue nearby
        if not prefix_kw and not _QUALIFYING_YEAR_CONTEXT_RE.search(local_context):
            continue

        lo = int(m.group(2))
        hi = int(m.group(3)) if m.group(3) else None
        is_up_to = prefix_kw == "up to"

        if lo > 20 or (hi is not None and hi > 25):
            continue

        if is_up_to:
            # "up to 1 year" / "up to 2 years" means 0 years minimum
            hi = lo
            lo = 0
        elif hi is not None and hi < lo:
            lo, hi = hi, lo

        if lo == 0 and hi is None:
            hi = 0

        is_phd_tier = bool(_PHD_TIER_AFTER_RE.search(after))
        if not is_phd_tier:
            # Also check same-clause degree wording like "1-4+ years ... for PhDs"
            clause_after = cleaned[end : min(len(cleaned), end + 55)]
            if re.search(r"^\s*[^.;\n]{0,40}?\bfor\s+(?:a\s+)?ph\.?d\b", clause_after, re.IGNORECASE):
                is_phd_tier = True

        # Check line-level PhD-only tier (e.g. "1+ year of applied ML experience (PhD)")
        line_start = cleaned.rfind("\n", 0, start) + 1
        line_end = cleaned.find("\n", end)
        if line_end == -1:
            line_end = len(cleaned)
        line_text = cleaned[line_start:line_end]
        if re.search(r"\(\s*ph\.?d\.?\s*\)", line_text, re.IGNORECASE) and not re.search(
            r"\b(?:master|m\.?s\.?|bachelor|b\.?s\.?)\b", line_text, re.IGNORECASE
        ):
            is_phd_tier = True

        seen_spans.append((start, end))
        entries.append(
            {
                "lo": lo,
                "hi": hi,
                "is_phd_tier": is_phd_tier,
                "snippet": _bullet_snippet(cleaned, start, end),
            }
        )

    # Prefer non-PhD-only requirements when both exist (e.g. "5+ yrs BS, 3+ yrs MS, 1+ yr PhD")
    non_phd = [e for e in entries if not e["is_phd_tier"]]
    if non_phd:
        entries = non_phd

    # Handle PhD/Master's tiered statements like "1-4+ years for PhDs or 3-5+ years for Master's"
    for dm in _DEGREE_EXPERIENCE_RE.finditer(cleaned):
        deg_tok = dm.group(3).lower()
        if deg_tok.startswith("ph"):
            continue
        lo = int(dm.group(1))
        hi = int(dm.group(2)) if dm.group(2) else None
        if lo > 20 or (hi is not None and hi > 25):
            continue
        if not any(e["lo"] == lo and e["hi"] == hi for e in entries):
            entries.append(
                {
                    "lo": lo,
                    "hi": hi,
                    "is_phd_tier": False,
                    "snippet": _bullet_snippet(cleaned, dm.start(), dm.end()),
                }
            )

    return entries


def _parse_required_years_candidates(description: str) -> list[tuple[int, int | None]]:
    """Return list of (min_years, max_years_or_none) required experience thresholds."""
    sections = _split_description_sections(description)
    if sections["has_required_section"]:
        target = sections["required"]
    elif sections["has_preferred_section"]:
        target = sections["other"]
    else:
        target = description
    return [(e["lo"], e["hi"]) for e in _parse_years_entries(target, allow_optional_inline=False)]


def extract_experience_info(title: str, description: str = "") -> dict[str, Any]:
    """Extract required years of experience, preferred years, exp_reason, exp_bucket, cohort year, and legacy level.

    Rules:
    - Splits description into Required/Basic vs Preferred/Bonus vs Other sections.
    - Extracts min_years_exp ONLY from Required/Basic (or non-Preferred / full text if no Required heading exists),
      taking max() across all qualifying required bullets so "3+ years X AND 1+ years Y" yields 3.
    - Extracts preferred_years_exp separately from Preferred/Bonus sections.
    - Stores exp_reason with the exact matched bullet/snippet driving min_years_exp.
    - Buckets:
      * 'First Job (0–1 yr)': 0 years required, 0–1 / up to 1 year, or explicit new-grad/early-career wording
        with no positive required year count (never standalone '1+ years').
      * 'Junior (1–2 yr)': 1+, 1–2, or 2+ years required.
      * 'Mid (3–4 yr)': 3+ or 4+ years required.
      * 'Senior (5+ yr)': 5+ years required (or Senior/Staff/Principal/etc. in title).
      * 'Unspecified': no clear signal.
    - Never lets new-grad title wording override required years under Basic/Required qualifications.
    """
    t = (title or "").strip()
    desc = description or ""
    cohort_year = extract_cohort_year(t, desc)
    is_senior_title = bool(_SENIOR_TITLE_RE.search(t))
    is_entry_title = bool(_ENTRY_TITLE_RE.search(t))
    is_mid_num_title = bool(_MID_LEVEL_NUM_RE.search(t))

    sections = _split_description_sections(desc)
    if sections["has_required_section"]:
        req_text = sections["required"]
    elif sections["has_preferred_section"]:
        req_text = sections["other"]
    else:
        req_text = desc

    req_entries = _parse_years_entries(req_text, allow_optional_inline=False)
    pref_entries = (
        _parse_years_entries(sections["preferred"], allow_optional_inline=True)
        if sections["has_preferred_section"]
        else []
    )

    # Preferred years (max across Preferred/Bonus bullets)
    pref_positive = [e["lo"] for e in pref_entries if e["lo"] > 0]
    preferred_years_exp: int | None = max(pref_positive) if pref_positive else None

    # Required years (max across non-PhD-only required bullets)
    positive_req = [e for e in req_entries if e["lo"] > 0]
    zero_req = [e for e in req_entries if e["lo"] == 0]

    has_first_job_signal = bool(
        _FIRST_JOB_SIGNAL_RE.search(t) or _FIRST_JOB_SIGNAL_RE.search(req_text)
    )

    min_years_exp: int | None = None
    exp_reason: str | None = None

    if positive_req:
        best_entry = max(positive_req, key=lambda e: (e["lo"], e["hi"] or 0))
        min_years_exp = int(best_entry["lo"])
        exp_reason = best_entry["snippet"]
    elif zero_req:
        min_years_exp = 0
        exp_reason = zero_req[0]["snippet"]
    else:
        zero_phrase_m = re.search(
            r"\b(?:0\s*\+?\s*years?|zero\s+years?|no\s+(?:prior|previous|formal|professional|full[\s-]?time|industry)\s+(?:work\s+|industry\s+)?experience|no\s+experience\s+(?:required|necessary|needed))\b",
            req_text,
            re.IGNORECASE,
        )
        if zero_phrase_m:
            min_years_exp = 0
            exp_reason = _bullet_snippet(req_text, zero_phrase_m.start(), zero_phrase_m.end())
        else:
            min_years_exp = None
            fj_m = _FIRST_JOB_SIGNAL_RE.search(t) or _FIRST_JOB_SIGNAL_RE.search(req_text)
            if fj_m:
                src_text = t if _FIRST_JOB_SIGNAL_RE.search(t) else req_text
                exp_reason = _bullet_snippet(src_text, fj_m.start(), fj_m.end())

    # Compute exp_bucket — never let new-grad title wording override required years
    if min_years_exp is not None and min_years_exp >= 5:
        exp_bucket = EXP_BUCKET_SENIOR
    elif min_years_exp is not None and min_years_exp >= 3:
        exp_bucket = EXP_BUCKET_SENIOR if is_senior_title else EXP_BUCKET_MID
    elif is_senior_title:
        exp_bucket = EXP_BUCKET_SENIOR
    elif min_years_exp is not None:
        if min_years_exp == 0:
            exp_bucket = EXP_BUCKET_FIRST_JOB
        else:  # min_years_exp in (1, 2): 1+, 1–2, or 2+ years -> Junior (1–2 yr)
            exp_bucket = EXP_BUCKET_JUNIOR
    elif is_entry_title or has_first_job_signal:
        exp_bucket = EXP_BUCKET_FIRST_JOB
    elif is_mid_num_title:
        exp_bucket = EXP_BUCKET_MID
    else:
        exp_bucket = EXP_BUCKET_UNSPECIFIED

    # Legacy ExperienceLevel badge aligned with exp_bucket
    if exp_bucket == EXP_BUCKET_SENIOR:
        experience_level: ExperienceLevel = "Senior"
    elif exp_bucket == EXP_BUCKET_MID:
        experience_level = "Mid"
    elif exp_bucket == EXP_BUCKET_FIRST_JOB:
        experience_level = "Entry / New Grad"
    elif exp_bucket == EXP_BUCKET_JUNIOR:
        experience_level = "Mid" if is_mid_num_title else "Entry / New Grad"
    else:
        experience_level = "Entry / New Grad" if is_entry_title else "Mid"

    return {
        "min_years_exp": min_years_exp,
        "preferred_years_exp": preferred_years_exp,
        "exp_bucket": exp_bucket,
        "exp_reason": exp_reason,
        "experience_level": experience_level,
        "cohort_year": cohort_year,
    }


def classify_experience_level(title: str, description: str = "") -> ExperienceLevel:
    """Classify a posting as 'Entry / New Grad', 'Mid', or 'Senior'."""
    return extract_experience_info(title, description)["experience_level"]


def is_internship_posting(title: str) -> bool:
    """Return True if the job title indicates an Intern, Co-op, or Apprenticeship."""
    return bool(_INTERN_TITLE_RE.search(title or ""))


def _extract_snippet(text: str, start: int, end: int, pad: int = 38, max_len: int = 120) -> str:
    """Extract a clean, compact single-line quote around a regex match."""
    raw = text[max(0, start - pad) : min(len(text), end + pad)]
    cleaned = re.sub(r"\s+", " ", raw).strip()
    if start - pad > 0:
        cleaned = f"…{cleaned}"
    if end + pad < len(text):
        cleaned = f"{cleaned}…"
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 1].rstrip() + "…"
    return cleaned


_GRAD_TITLE_PHD_RE = re.compile(r"\b(?:ph\.?d\.?|doctorate)\b", re.IGNORECASE)
_GRAD_TITLE_MASTERS_RE = re.compile(
    r"\b(?:master['\u2019]?s|m\.?s\.?\s+(?:only|grad(?:uate)?|new\s+grad(?:uate)?|intern))\b",
    re.IGNORECASE,
)
_BACHELORS_TOKEN_RE = re.compile(
    r"\b(?:bachelor['\u2019]?s|b\.?s\.?|b\.?a\.?|undergraduate|bs/ms|bs/ms/phd|b\.?s\.?/m\.?s\.?)\b",
    re.IGNORECASE,
)
_REQ_PHD_LINE_RE = re.compile(
    r"(?:\b(?:ph\.?d\.?|doctorate)\b)",
    re.IGNORECASE,
)
_REQ_MASTERS_LINE_RE = re.compile(
    r"(?:\b(?:master['\u2019]?s|m\.?s\.?)\s+(?:degree\s+)?(?:in\b|required\b|only\b|from\b|or\s+ph\.?d\b|or\s+doctorate\b|or\s+higher\b)"
    r"|\bm\.?s\.?\s+degree\b"
    r"|\bmaster['\u2019]?s\s+required\b"
    r"|\bmust\s+hold\s+a\s+master['\u2019]?s\b)",
    re.IGNORECASE,
)
_NON_REQ_DEGREE_LINE_RE = re.compile(
    r"\b(?:preferred|nice\s+to\s+have|bonus|a\s+plus|plus\b|desired|strongly\s+encouraged|optional|"
    r"for\s+ph\.?d|for\s+master|years?\s+of\s+[^.\n]{0,40}\(\s*(?:ph\.?d|master)|"
    r"equivalent\s+(?:work|industry|professional)?\s*experience|in\s+lieu\s+of)\b",
    re.IGNORECASE,
)


def classify_degree_level(title: str, description: str = "") -> dict[str, Any]:
    """Detect full-time roles requiring a PhD or Master's degree (with no Bachelor's equivalent).

    Checks ONLY the job title and Required/Basic Qualifications section (never Preferred),
    so roles accepting a Bachelor's degree (e.g. 'BS/MS' or 'Master's preferred') stay eligible.

    Returns:
      {
        "degree_level": str | None,         # "PhD Required" | "Master's Required" | None
        "is_grad_degree_only": bool,
        "degree_reason": str | None,
      }
    """
    t = (title or "").strip()
    desc = description or ""

    # 1. Title check (skip if title also lists BS/Bachelor's/undergrad)
    if not _BACHELORS_TOKEN_RE.search(t):
        tm_phd = _GRAD_TITLE_PHD_RE.search(t)
        if tm_phd:
            return {
                "degree_level": DEGREE_LEVEL_PHD_REQUIRED,
                "is_grad_degree_only": True,
                "degree_reason": f'Title: "{_extract_snippet(t, tm_phd.start(), tm_phd.end(), pad=28)}"',
            }
        tm_ms = _GRAD_TITLE_MASTERS_RE.search(t)
        if tm_ms:
            return {
                "degree_level": DEGREE_LEVEL_MASTERS_REQUIRED,
                "is_grad_degree_only": True,
                "degree_reason": f'Title: "{_extract_snippet(t, tm_ms.start(), tm_ms.end(), pad=28)}"',
            }

    # 2. Required/Basic Qualifications section check (never scan Preferred!)
    sections = _split_description_sections(desc)
    if sections["has_required_section"]:
        req_text = sections["required"]
    elif sections["has_preferred_section"]:
        req_text = sections["other"]
    else:
        req_text = desc

    req_has_bachelors_line = any(
        _BACHELORS_TOKEN_RE.search(ln)
        and not _NON_REQ_DEGREE_LINE_RE.search(ln)
        and re.search(r"\b(?:degree|bachelor|b\.?s\.?|b\.?a\.?|undergraduate)\b", ln, re.IGNORECASE)
        for ln in req_text.splitlines()
    )

    masters_hit: str | None = None
    for raw_ln in req_text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        if _BACHELORS_TOKEN_RE.search(ln):
            continue
        if _NON_REQ_DEGREE_LINE_RE.search(ln):
            continue
        # Skip PhD/MS experience-tier comparison bullets like "3+ years (Master's), OR 1+ year (PhD)"
        if re.search(r"\b\d{1,2}\s*(?:[-–—to]+\s*\d{1,2})?\s*\+?\s*years?\b", ln, re.IGNORECASE):
            continue
        if _REQ_PHD_LINE_RE.search(ln):
            return {
                "degree_level": DEGREE_LEVEL_PHD_REQUIRED,
                "is_grad_degree_only": True,
                "degree_reason": _bullet_snippet(ln, 0, len(ln)),
            }
        if masters_hit is None and _REQ_MASTERS_LINE_RE.search(ln):
            masters_hit = _bullet_snippet(ln, 0, len(ln))

    if masters_hit and not req_has_bachelors_line:
        return {
            "degree_level": DEGREE_LEVEL_MASTERS_REQUIRED,
            "is_grad_degree_only": True,
            "degree_reason": masters_hit,
        }

    return {
        "degree_level": None,
        "is_grad_degree_only": False,
        "degree_reason": None,
    }


def classify_internship_eligibility(title: str, description: str = "") -> dict[str, Any]:
    """Classify internship eligibility for a recent Bachelor's graduate.

    Returns:
      {
        "is_internship": bool,
        "internship_eligibility": str | None,
        "eligibility_reason": str | None,
      }
    """
    t = (title or "").strip()
    desc = description or ""
    if not is_internship_posting(t):
        return {
            "is_internship": False,
            "internship_eligibility": None,
            "eligibility_reason": None,
        }

    # 1. Grad-Degree Only (title match first, then description match unless BS+MS/PhD are both listed)
    tm = _INTERN_GRAD_ONLY_TITLE_RE.search(t)
    if tm:
        return {
            "is_internship": True,
            "internship_eligibility": INTERN_ELIG_GRAD_ONLY,
            "eligibility_reason": f'Title: "{_extract_snippet(t, tm.start(), tm.end(), pad=28)}"',
        }

    for dm in _INTERN_GRAD_ONLY_DESC_RE.finditer(desc):
        window = desc[max(0, dm.start() - 35) : min(len(desc), dm.end() + 35)]
        if _BACHELORS_ALSO_OK_RE.search(window):
            continue
        return {
            "is_internship": True,
            "internship_eligibility": INTERN_ELIG_GRAD_ONLY,
            "eligibility_reason": _extract_snippet(desc, dm.start(), dm.end()),
        }

    # 2. Recent Grad OK — check explicit recent-grad permission BEFORE loose enrollment text
    #    ONLY if there isn't a mandatory "must be enrolled" / "returning to school" requirement.
    enr_match = _INTERN_ENROLLMENT_DESC_RE.search(desc)
    rg_match = _INTERN_RECENT_GRAD_RE.search(desc)
    rg_title_match = re.search(
        r"\b(?:recent\s+grad(?:uate)?|new\s+grad(?:uate)?)\b", t, re.IGNORECASE
    )

    if enr_match:
        return {
            "is_internship": True,
            "internship_eligibility": INTERN_ELIG_REQUIRES_ENROLLMENT,
            "eligibility_reason": _extract_snippet(desc, enr_match.start(), enr_match.end()),
        }

    if rg_title_match:
        return {
            "is_internship": True,
            "internship_eligibility": INTERN_ELIG_RECENT_GRAD_OK,
            "eligibility_reason": f'Title: "{_extract_snippet(t, rg_title_match.start(), rg_title_match.end(), pad=24)}"',
        }

    if rg_match:
        return {
            "is_internship": True,
            "internship_eligibility": INTERN_ELIG_RECENT_GRAD_OK,
            "eligibility_reason": _extract_snippet(desc, rg_match.start(), rg_match.end()),
        }

    return {
        "is_internship": True,
        "internship_eligibility": INTERN_ELIG_UNCLEAR,
        "eligibility_reason": "No clear enrollment, grad-degree, or recent-grad phrase detected.",
    }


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
