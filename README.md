# ghostjob-radar

![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)
![DuckDB](https://img.shields.io/badge/Storage-DuckDB-FFF000?logo=duckdb&logoColor=black)
![scikit-learn](https://img.shields.io/badge/NLP-TF--IDF%20Cosine-F7931E?logo=scikitlearn&logoColor=white)
![Tests](https://img.shields.io/badge/Tests-pytest-0A9EDC?logo=pytest&logoColor=white)
![Dashboard](https://img.shields.io/badge/UI-Zero--Backend%20Static-38BDF8)

> **Stop applying to evergreen ghost jobs.** An end-to-end Data Engineering, Data Science, and Analytics pipeline that ingests real Data Analyst, Data Engineer, Data Scientist, and Analytics Engineer postings from **free, legal public APIs**, persists deduplicated history in **DuckDB**, flags likely ghost/reposted/suspicious roles with an **explainable 0–100 risk score**, tracks **skill demand** across role families, and renders a **zero-backend static dashboard**.

---

## Why I Built This

Modern job boards are flooded with stale postings kept open for optics, recycled descriptions reposted under new IDs, "entry-level" roles asking for 6+ years of experience, and recruiting scams using webmail or messaging apps. `ghostjob-radar` turns that messy market noise into a measurable, auditable data product—demonstrating:

- **Data Engineering:** Modular API connectors, raw bronze JSON snapshots, Pydantic schema validation, incremental DuckDB upserts, sighting audit logs, and data-quality reporting.
- **Data Science / Applied NLP:** Deterministic + explainable **0–100 Ghost & Scam Risk Scoring**, SHA-256 exact hash repost tracking, **TF-IDF cosine similarity** near-duplicate detection, and boundary-safe skill taxonomy extraction.
- **Data Analytics & Visualization:** Role-level skill demand matrix (`DA` vs `DE` vs `DS`), dynamic KPI recalculation, risk-tier distributions, and an interactive static dashboard with zero external CDN or server dependencies.

---

## Architecture

```mermaid
flowchart LR
    subgraph Sources["Public APIs & ATS Feeds (No Scraping)"]
        RM["Remotive API"]
        AB["Arbeitnow API"]
        USA["USAJobs API (Optional Key)"]
        GH["Greenhouse Board JSON"]
        LV["Lever Board JSON"]
    end

    subgraph Pipeline["pipeline/ (Bronze → Silver)"]
        CONN["Modular Connectors"]
        RAW["data/raw/YYYY-MM-DD/*.json"]
        VAL["Pydantic Validation & Role/Location Filters"]
        DDB[("DuckDB: data/ghostjob.duckdb\njobs | job_sightings | pipeline_runs")]
    end

    subgraph Scoring["scoring/ (Gold Enrichment)"]
        HASH["Exact Hash + TF-IDF\nNear-Duplicate Detector"]
        RISK["Explainable 0–100\nGhost & Scam Scorer"]
        SKILL["Boundary-Safe\nSkill Extractor"]
    end

    subgraph Presentation["dashboard/ (Zero-Backend Static UI)"]
        EXP["dashboard/data.json\n(+ data.js for file://)"]
        UI["index.html + app.js\nKPI Strip | Skill Chart | Explorer"]
    end

    RM & AB & USA & GH & LV --> CONN
    CONN --> RAW
    CONN --> VAL
    VAL --> DDB
    DDB --> HASH & RISK & SKILL
    HASH & RISK & SKILL --> DDB
    DDB --> EXP --> UI
```

---

## Project Layout

```text
ghostjob-radar/
├── config/
│   └── sources.yaml            # Role regexes, location toggles, ATS boards, scoring weights
├── pipeline/
│   ├── connectors/             # Remotive, Arbeitnow, USAJobs, Greenhouse, Lever + base helpers
│   ├── models.py               # Pydantic schemas (RawJobRecord, NormalizedJob, DataQualityReport)
│   ├── filters.py              # DA/DE/DS/AE classifier + San Antonio/Texas/Remote US toggles
│   ├── quality.py              # Schema validation & quality audit summary formatter
│   ├── storage.py              # Raw JSON snapshot writer + DuckDB incremental upsert engine
│   ├── seed.py                 # Realistic bundled dataset for `--demo` mode
│   ├── export.py               # Exports analytics payload -> dashboard/data.json & data.js
│   └── run.py                  # CLI entrypoint (`--demo` | `--live`)
├── scoring/
│   ├── ghost_score.py          # Explainable 0–100 risk scorer + TF-IDF cosine similarity
│   └── skills.py               # 50+ skill taxonomy & role-family frequency aggregator
├── dashboard/
│   ├── index.html              # Static dashboard (works offline via file:// or HTTP)
│   ├── styles.css              # Dark radar-themed responsive layout
│   ├── app.js                  # Interactive filters, sorting, expandable risk breakdown, SVG chart
│   ├── data.json               # Exported dataset consumed over HTTP
│   └── data.js                 # Offline-friendly global wrapper for file:// browsing
├── tests/
│   ├── test_dedup_and_storage.py
│   ├── test_ghost_score.py
│   ├── test_skills.py
│   └── test_connectors_and_filters.py
├── .env.example                # Optional USAJOBS_API_KEY & USAJOBS_USER_AGENT
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## Quickstart

### 1. Install Dependencies

```bash
git clone https://github.com/RedCombat/ghostjob-radar.git
cd ghostjob-radar
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS/Linux:        source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Run in Demo Mode (Instant, No Network Required)

```bash
python -m pipeline.run --demo
```

This creates a realistic 26-posting dataset covering clean roles, stale evergreen roles, exact hash reposts, TF-IDF near-duplicates, entry-level traps, boilerplate spam, and suspicious domains, loads it into `data/ghostjob.duckdb`, and exports `dashboard/data.json` + `dashboard/data.js`.

### 3. Run Against Live Public Feeds

```bash
# Run all enabled public feeds (USAJobs skips gracefully if unset in .env)
python -m pipeline.run --live

# Run specific connectors only
python -m pipeline.run --live --sources remotive,greenhouse

# Disable San Antonio / Texas / Remote US location filter to inspect all US/global roles
python -m pipeline.run --live --sources remotive --all-locations
```

Optional USAJobs credentials: copy `.env.example` to `.env` and fill in `USAJOBS_API_KEY` and `USAJOBS_USER_AGENT`.

### 4. Open the Dashboard

- **Instant offline viewing:** Open `dashboard/index.html` directly in any browser (works with zero CORS errors thanks to `dashboard/data.js`).
- **Or serve locally:**
  ```bash
  python -m http.server 8000 --directory dashboard
  # Visit http://localhost:8000
  ```

### 5. Run the Test Suite

```bash
pytest
```

---

## Ghost & Scam Risk Scoring Rubric (0–100)

Every posting starts at `0` and accumulates itemized, auditable risk penalties (capped at `100`):

| Category | Signal | Points | Severity |
| --- | --- | :---: | :---: |
| **Age / Staleness** | Open `> 30` / `> 60` / `> 90` days | `+18` / `+28` / `+35` | Medium / High |
| **Exact Repost** | Identical SHA-256 `description_hash` reposted or reactivated | `+18` each (cap `+36`) | Medium / High |
| **Near-Duplicate Repost** | TF-IDF cosine similarity `≥ 0.85` (same company) / `≥ 0.92` (cross-company) | `+20` / `+14` | High / Medium |
| **Compensation** | Missing salary band / spread `> 2.2×` (`max > 2.2 * min`) | `+12` / `+10` | Low / Medium |
| **Specificity** | `< 80` words or high boilerplate-to-concrete-signal ratio | `+10` / `+8` / `+16` | Medium / High |
| **Experience Trap** | Entry-level / junior title requiring `≥ 4+` years experience | `+18` | High |
| **Domain & Contact** | Free webmail (`gmail`, etc.), suspicious TLD (`.xyz`, `.top`), domain mismatch, or Telegram/WhatsApp solicitation | `+16` to `+25` | Medium / High |

**Risk Tiers:**
- **0–24 (`Low`):** Fresh, specific, transparent posting.
- **25–49 (`Moderate`):** Missing details or aging; worth verifying before deep tailoring.
- **50–74 (`Elevated`):** Strong stale, repost, or vagueness signals.
- **75–100 (`High`):** Chronic evergreen, recycled template, or scam-like red flags.

All thresholds and weights are configurable in [`config/sources.yaml`](config/sources.yaml).

---

## Querying DuckDB Directly (Analytics Examples)

```sql
-- Top riskiest companies by average ghost score
SELECT company,
       COUNT(*) AS postings,
       ROUND(AVG(ghost_score), 1) AS avg_score,
       MAX(days_open) AS oldest_days,
       SUM(repost_count) AS total_reposts
FROM jobs
WHERE is_active = TRUE
GROUP BY company
ORDER BY avg_score DESC
LIMIT 10;

-- Median disclosed annualized salary by role family
SELECT role_family,
       COUNT(*) AS disclosed_roles,
       MEDIAN(annual_salary_mid) AS median_salary
FROM jobs
WHERE annual_salary_mid IS NOT NULL
GROUP BY role_family
ORDER BY median_salary DESC;

-- Pipeline data-quality audit history
SELECT run_id, mode, rows_fetched, invalid_rows_dropped,
       duplicates_merged, new_jobs, reposts_detected
FROM pipeline_runs
ORDER BY started_at DESC
LIMIT 5;
```

---

## Automating Daily Runs (GitHub Actions Example)

Want a self-updating dashboard on GitHub Pages? Add `.github/workflows/daily_radar.yml`:

```yaml
name: Daily GhostJob Radar
on:
  schedule:
    - cron: "0 13 * * *"  # 07:00 CST daily
  workflow_dispatch:

jobs:
  run-pipeline:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - run: pip install -r requirements.txt
      - run: python -m pipeline.run --live
        env:
          USAJOBS_API_KEY: ${{ secrets.USAJOBS_API_KEY }}
          USAJOBS_USER_AGENT: ${{ secrets.USAJOBS_USER_AGENT }}
      - uses: stefanzweifel/git-auto-commit-action@v5
        with:
          commit_message: "chore: daily dashboard data refresh"
          file_pattern: "dashboard/data.json dashboard/data.js"
```

---

## Data Ethics & Limitations

- **Public APIs only:** No LinkedIn/Indeed scraping, no CAPTCHA bypassing, and no Terms-of-Service circumvention.
- **Probabilistic signals, not accusations:** A high Ghost Score means *objective metadata signals* (age, reposting, vagueness, missing salary, contact red flags) correlate with low hiring responsiveness—not proof of bad faith. A company with a legitimate hard-to-fill niche role can still age past 60 days.
- **Salary bias:** Disclosed salary medians reflect jurisdictions/employers that publish pay bands and may skew higher than undisclosed postings.

---

## Roadmap

- [ ] Historical trend chart tracking skill demand delta week-over-week from `job_sightings`.
- [ ] Optional GitHub Pages auto-publish workflow + Slack/Discord digest for fresh low-risk roles (`score <= 20`, `days_open <= 3`).
- [ ] Company responsiveness benchmarks (median days-open & repost rate per ATS board).
- [ ] Export filtered table view to CSV straight from the dashboard UI.

---

## License

MIT — built as an open portfolio project.
