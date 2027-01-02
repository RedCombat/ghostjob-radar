"""CLI entrypoint for ghostjob-radar: `python -m pipeline.run` (live by default, `--demo` opt-in)."""

from __future__ import annotations

import argparse
import logging
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv

from pipeline.connectors import build_connectors
from pipeline.export import build_dashboard_payload, export_dashboard_data
from pipeline.filters import (
    EXP_BUCKET_FIRST_JOB,
    EXP_BUCKET_JUNIOR,
    EXP_BUCKET_MID,
    EXP_BUCKET_SENIOR,
    EXP_BUCKET_UNSPECIFIED,
    INTERN_ELIG_GRAD_ONLY,
    INTERN_ELIG_RECENT_GRAD_OK,
    INTERN_ELIG_REQUIRES_ENROLLMENT,
    INTERN_ELIG_UNCLEAR,
    JobFilter,
    classify_degree_level,
    classify_internship_eligibility,
    extract_experience_info,
)
from pipeline.models import DataQualityReport, RawJobRecord
from pipeline.quality import format_quality_summary, validate_raw_records
from pipeline.seed import build_demo_records
from pipeline.storage import JobStore, save_raw_snapshot
from scoring.ghost_score import score_jobs
from scoring.profile_match import load_profile, score_profile_matches
from scoring.skills import extract_skills

logger = logging.getLogger("ghostjob_radar")
REPO_ROOT = Path(__file__).resolve().parent.parent


def load_config(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path)
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def _print_run_digest(
    report: DataQualityReport,
    source_stats: list[dict[str, Any]],
    payload: dict[str, Any],
) -> None:
    """Print a crisp terminal digest: per-source counts, new vs seen, and top 5 best-fit low-risk jobs."""
    print()
    print("=" * 72)
    print(f"  GHOSTJOB-RADAR  |  Mode: {report.mode.upper()}  |  Run: {report.run_id}")
    print("=" * 72)

    if source_stats:
        print("\n  Source Breakdown:")
        print(f"  {'Source':<16} {'Fetched':>8} {'Kept':>8} {'Skipped':>8} {'Notes'}")
        print(f"  {'-' * 16} {'-' * 8} {'-' * 8} {'-' * 8} {'-' * 24}")
        for st in source_stats:
            skipped_cnt = st.get("skipped", max(0, st["fetched"] - st["matched"]))
            print(
                f"  {st['source']:<16} {st['fetched']:>8} {st['matched']:>8} "
                f"{skipped_cnt:>8} {st['note']}"
            )

    if report.sources_skipped:
        print("\n  Skipped Sources:")
        for skipped in report.sources_skipped:
            print(f"    - {skipped}")

    if source_stats:
        skipped_lines = [st for st in source_stats if st.get("skipped_boards")]
        if skipped_lines:
            print("\n  Skipped ATS Boards (404/429/timeout):")
            for st in skipped_lines:
                sample = ", ".join(st["skipped_boards"][:18])
                extra = len(st["skipped_boards"]) - 18
                suffix = f" (+{extra} more)" if extra > 0 else ""
                print(f"    {st['source']}: {sample}{suffix}")

    kpis = payload.get("kpis", {})
    work_modes = payload.get("breakdowns", {}).get("work_modes", {})
    print(
        f"\n  Active DB Totals: {kpis.get('total_active', 0)} roles | "
        f"New: {report.new_jobs} | Seen/Updated: {report.updated_jobs} | "
        f"Reposts Flagged: {report.reposts_detected}"
    )
    print(
        f"  Work Mode Split:  Remote: {work_modes.get('Remote', 0)} | "
        f"Hybrid: {work_modes.get('Hybrid', 0)} | "
        f"On-site: {work_modes.get('On-site', 0)} | "
        f"Geocoded: {kpis.get('geocoded_count', 0)}"
    )
    med = kpis.get("median_salary")
    med_str = f"${round(med):,}" if med else "—"
    print(
        f"  Salary Disclosed: {kpis.get('disclosed_salary_count', 0)} roles "
        f"(median: {med_str})"
    )
    print(
        f"  Fresh (<14d Low): {kpis.get('fresh_low_risk_pct', 0)}% "
        f"({kpis.get('fresh_low_risk_count', 0)} roles) | "
        f"Avg Score: {kpis.get('avg_ghost_score', 0)}"
    )

    intern_bk = payload.get("breakdowns", {}).get("internship_eligibility", {})
    intern_total = sum(intern_bk.values()) if intern_bk else 0
    if intern_total:
        print(
            f"\n  Internship Eligibility Check ({intern_total} total internships):"
        )
        for label in (
            INTERN_ELIG_RECENT_GRAD_OK,
            INTERN_ELIG_UNCLEAR,
            INTERN_ELIG_REQUIRES_ENROLLMENT,
            INTERN_ELIG_GRAD_ONLY,
        ):
            print(f"    - {label:<26} {intern_bk.get(label, 0):>4}")

    track_matrix = payload.get("breakdowns", {}).get("track_exp_matrix", {})
    if track_matrix:
        tracks_meta = payload.get("tracks") or []
        print("\n  Track Breakdown Across Experience Buckets:")
        print(
            f"  {'Track':<10} {'0-1 yr':>7} {'1-2 yr':>7} {'0-2 yr':>7} "
            f"{'Unspec':>7} {'3-4 yr':>7} {'5+ yr':>7} {'Total':>7}"
        )
        print(
            f"  {'-' * 10} {'-' * 7} {'-' * 7} {'-' * 7} "
            f"{'-' * 7} {'-' * 7} {'-' * 7} {'-' * 7}"
        )
        ordered_ids = [t["id"] for t in tracks_meta if t["id"] in track_matrix]
        for tid in ordered_ids:
            row = track_matrix[tid]
            label = next((t.get("label", tid) for t in tracks_meta if t["id"] == tid), tid)
            print(
                f"  {label:<10} {row.get(EXP_BUCKET_FIRST_JOB, 0):>7} "
                f"{row.get(EXP_BUCKET_JUNIOR, 0):>7} {row.get('entry_friendly', 0):>7} "
                f"{row.get(EXP_BUCKET_UNSPECIFIED, 0):>7} {row.get(EXP_BUCKET_MID, 0):>7} "
                f"{row.get(EXP_BUCKET_SENIOR, 0):>7} {row.get('total', 0):>7}"
            )
        grad_only_fj = sum(
            1
            for j in payload.get("jobs", [])
            if j.get("exp_bucket") == EXP_BUCKET_FIRST_JOB and j.get("is_grad_degree_only")
        )
        if grad_only_fj:
            print(
                f"  (Note: {grad_only_fj} PhD/Master's-only role(s) in 0-1 yr are hidden by default)"
            )

    top_5 = payload.get("top_picks", [])[:5]
    if top_5:
        print("\n  Top 5 Freshest Low-Risk Postings:")
        for idx, job in enumerate(top_5, start=1):
            sal = ""
            if job.get("annual_salary_mid"):
                sal = f" | ~${round(job['annual_salary_mid']):,}"
            loc_lbl = job.get("city_label") or job.get("work_mode") or job.get("location")
            print(
                f"  {idx}. [{job['role_family']} · {job['experience_level']}] "
                f"{job['title']} — {job['company']} ({loc_lbl}{sal})"
            )
            print(
                f"     Fit: {job.get('resume_fit_score', 0)}% | Ghost: {job['ghost_score']}/100 ({job['risk_tier']}) | "
                f"Age: {job['days_open']}d | Source: {job['source']}"
            )
            if job.get("fit_reason"):
                print(f"     {job['fit_reason']}")
            print(f"     {job['url']}")

    print("=" * 72)
    print()


def run_pipeline(
    mode: str = "live",
    config_path: str | Path | None = None,
    sources_override: list[str] | None = None,
    db_path_override: str | Path | None = None,
    apply_location_filter: bool = True,
    mark_absent_inactive: bool = False,
) -> DataQualityReport:
    """Execute end-to-end ingestion -> validation -> DuckDB upsert -> scoring -> dashboard export."""
    # Always load .env silently without logging secret values.
    load_dotenv(REPO_ROOT / ".env", override=False)

    cfg = load_config(config_path or REPO_ROOT / "config" / "sources.yaml")
    if not apply_location_filter:
        cfg.setdefault("locations", {})["enabled"] = False

    job_filter = JobFilter(cfg)
    storage_cfg = cfg.get("storage", {})
    raw_dir = REPO_ROOT / storage_cfg.get("raw_dir", "data/raw")
    db_path = (
        Path(db_path_override)
        if db_path_override
        else REPO_ROOT / storage_cfg.get("duckdb_path", "data/ghostjob.duckdb")
    )
    dashboard_json = REPO_ROOT / storage_cfg.get("dashboard_json", "dashboard/data.json")
    dashboard_js = REPO_ROOT / storage_cfg.get("dashboard_js", "dashboard/data.js")

    started_at = datetime.now(timezone.utc)
    run_id = f"{mode}-{started_at.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    report = DataQualityReport(run_id=run_id, started_at=started_at, mode=mode)  # type: ignore[arg-type]

    accepted_records: list[tuple[RawJobRecord, str]] = []
    source_stats: list[dict[str, Any]] = []

    if mode == "demo":
        report.sources_run.append("demo_seed")
        raw_items = build_demo_records(reference_time=started_at)
        report.rows_fetched = len(raw_items)
        save_raw_snapshot(raw_dir, "demo_seed", raw_items, run_date=started_at)

        valid_records, invalid_dropped = validate_raw_records(raw_items, "demo_seed")
        report.invalid_rows_dropped += invalid_dropped

        matched_here = 0
        for rec in valid_records:
            role_family = job_filter.classify_role(rec.title)
            if role_family is None or not job_filter.matches_location(rec.location, rec.is_remote):
                report.rows_filtered_out += 1
                continue
            accepted_records.append((rec, role_family))
            matched_here += 1

        source_stats.append(
            {
                "source": "demo_seed",
                "fetched": len(raw_items),
                "matched": matched_here,
                "invalid": invalid_dropped,
                "note": "bundled demo dataset",
            }
        )
    else:
        connectors = build_connectors(cfg.get("sources", {}), only=sources_override)
        for conn in connectors:
            available, reason = conn.is_available()
            if not available:
                logger.info("Skipping source %s: %s", conn.name, reason)
                report.sources_skipped.append(f"{conn.name} ({reason})")
                continue

            try:
                raw_payload = conn.fetch()
            except Exception as exc:
                logger.warning("Source %s failed: %s", conn.name, type(exc).__name__)
                report.sources_skipped.append(f"{conn.name} (fetch error: {type(exc).__name__})")
                continue

            report.sources_run.append(conn.name)
            report.rows_fetched += len(raw_payload)
            save_raw_snapshot(raw_dir, conn.name, raw_payload, run_date=started_at)

            normalized_items: list[dict[str, Any]] = []
            norm_invalid = 0
            for item in raw_payload:
                norm = conn.normalize_item(item)
                if norm is not None:
                    normalized_items.append(norm)
                else:
                    norm_invalid += 1

            valid_records, val_invalid = validate_raw_records(normalized_items, conn.name)
            total_invalid = norm_invalid + val_invalid
            report.invalid_rows_dropped += total_invalid

            matched_here = 0
            for rec in valid_records:
                role_family = job_filter.classify_role(rec.title)
                if role_family is None or not job_filter.matches_location(rec.location, rec.is_remote):
                    report.rows_filtered_out += 1
                    continue
                accepted_records.append((rec, role_family))
                matched_here += 1

            note = ""
            board_stats = getattr(conn, "board_stats", None)
            skipped_boards = getattr(conn, "skipped_boards", None)
            if isinstance(board_stats, dict):
                note = f"{len(board_stats)} boards ok"
                if skipped_boards:
                    note += f", {len(skipped_boards)} skipped"

            source_stats.append(
                {
                    "source": conn.name,
                    "fetched": len(raw_payload),
                    "matched": matched_here,
                    "invalid": total_invalid,
                    "note": note,
                    "skipped_boards": list(skipped_boards) if isinstance(skipped_boards, list) else [],
                }
            )

    with JobStore(db_path) as store:
        if accepted_records:
            stats = store.upsert_jobs(
                accepted_records,
                run_id=run_id,
                now=started_at,
                mark_absent_inactive=mark_absent_inactive,
            )
            report.duplicates_merged = stats["duplicates_merged"]
            report.new_jobs = stats["new_jobs"]
            report.updated_jobs = stats["updated_jobs"]
            report.reposts_detected = stats["reposts_detected"]
        else:
            report.notes = "No matching target jobs remained after filtering."

        all_jobs = store.fetch_all_jobs(active_only=True)
        for job in all_jobs:
            job["skills"] = extract_skills(f"{job['title']}\n{job['description']}")
            exp_info = extract_experience_info(job["title"], job["description"])
            job["experience_level"] = exp_info["experience_level"]
            job["min_years_exp"] = exp_info["min_years_exp"]
            job["preferred_years_exp"] = exp_info["preferred_years_exp"]
            job["exp_bucket"] = exp_info["exp_bucket"]
            job["exp_reason"] = exp_info["exp_reason"]
            job["cohort_year"] = exp_info["cohort_year"]
            deg_info = classify_degree_level(job["title"], job["description"])
            job["degree_level"] = deg_info["degree_level"]
            job["degree_reason"] = deg_info["degree_reason"]
            elig_info = classify_internship_eligibility(job["title"], job["description"])
            job["internship_eligibility"] = elig_info["internship_eligibility"]
            job["eligibility_reason"] = elig_info["eligibility_reason"]
        profile = load_profile()
        score_profile_matches(all_jobs, profile=profile)
        score_jobs(all_jobs, cfg.get("scoring", {}))
        store.update_enrichments(all_jobs)

        report.finished_at = datetime.now(timezone.utc)
        store.record_pipeline_run(report)

        payload = build_dashboard_payload(store, job_filter, mode=mode)
        export_dashboard_data(payload, dashboard_json, dashboard_js)

    logger.info("\n%s", format_quality_summary(report))
    _print_run_digest(report, source_stats, payload)
    logger.info("Exported dashboard data to %s", dashboard_json)
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ghostjob-radar",
        description="Track live job postings across configured tracks, score ghost/repost risk, and extract skill demand.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--live",
        action="store_true",
        help="Fetch postings from live public API/ATS endpoints defined in config/sources.yaml (default).",
    )
    mode_group.add_argument(
        "--demo",
        action="store_true",
        help="Run using the opt-in bundled seed dataset (offline demo mode).",
    )
    parser.add_argument(
        "--sources",
        type=str,
        default=None,
        help="Comma-separated list of live sources to run (e.g., remotive,greenhouse,ashby,usajobs).",
    )
    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Path to YAML config file (defaults to config/sources.yaml).",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Override DuckDB file path.",
    )
    parser.add_argument(
        "--all-locations",
        action="store_true",
        help="Disable location filtering toggles for this run.",
    )
    parser.add_argument(
        "--sync-active",
        action="store_true",
        help="Mark previously stored jobs absent from this run as inactive.",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )
    return parser.parse_args(argv)


def _configure_logging(verbose: bool = False) -> None:
    """Route DEBUG/INFO to stdout and WARNING/ERROR to stderr so PS 5.1 doesn't flag INFO as NativeCommandError."""
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    for existing in list(root.handlers):
        root.removeHandler(existing)

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    stdout_handler = logging.StreamHandler(sys.stdout)
    stdout_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
    stdout_handler.addFilter(lambda rec: rec.levelno < logging.WARNING)
    stdout_handler.setFormatter(fmt)

    stderr_handler = logging.StreamHandler(sys.stderr)
    stderr_handler.setLevel(logging.WARNING)
    stderr_handler.setFormatter(fmt)

    root.addHandler(stdout_handler)
    root.addHandler(stderr_handler)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    _configure_logging(verbose=args.verbose)
    mode = "demo" if args.demo else "live"
    sources = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None
    run_pipeline(
        mode=mode,
        config_path=args.config,
        sources_override=sources,
        db_path_override=args.db_path,
        apply_location_filter=not args.all_locations,
        mark_absent_inactive=args.sync_active,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
