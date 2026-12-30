"""CLI entrypoint for ghostjob-radar: `python -m pipeline.run --demo | --live`."""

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
from pipeline.filters import JobFilter
from pipeline.models import DataQualityReport, RawJobRecord
from pipeline.quality import format_quality_summary, validate_raw_records
from pipeline.seed import build_demo_records
from pipeline.storage import JobStore, save_raw_snapshot
from scoring.ghost_score import score_jobs
from scoring.skills import extract_skills

logger = logging.getLogger("ghostjob_radar")
REPO_ROOT = Path(__file__).resolve().parent.parent


def load_config(config_path: str | Path) -> dict[str, Any]:
    path = Path(config_path)
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


def run_pipeline(
    mode: str = "demo",
    config_path: str | Path | None = None,
    sources_override: list[str] | None = None,
    db_path_override: str | Path | None = None,
    apply_location_filter: bool = True,
    mark_absent_inactive: bool = False,
) -> DataQualityReport:
    """Execute end-to-end ingestion -> validation -> DuckDB upsert -> scoring -> dashboard export."""
    load_dotenv(REPO_ROOT / ".env")
    cfg = load_config(config_path or REPO_ROOT / "config" / "sources.yaml")
    if not apply_location_filter:
        cfg.setdefault("locations", {})["enabled"] = False

    job_filter = JobFilter(cfg)
    storage_cfg = cfg.get("storage", {})
    raw_dir = REPO_ROOT / storage_cfg.get("raw_dir", "data/raw")
    db_path = Path(db_path_override) if db_path_override else REPO_ROOT / storage_cfg.get("duckdb_path", "data/ghostjob.duckdb")
    dashboard_json = REPO_ROOT / storage_cfg.get("dashboard_json", "dashboard/data.json")
    dashboard_js = REPO_ROOT / storage_cfg.get("dashboard_js", "dashboard/data.js")

    started_at = datetime.now(timezone.utc)
    run_id = f"{mode}-{started_at.strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:6]}"
    report = DataQualityReport(run_id=run_id, started_at=started_at, mode=mode)  # type: ignore[arg-type]

    accepted_records: list[tuple[RawJobRecord, str]] = []

    if mode == "demo":
        report.sources_run.append("demo_seed")
        raw_items = build_demo_records(reference_time=started_at)
        report.rows_fetched = len(raw_items)
        save_raw_snapshot(raw_dir, "demo_seed", raw_items, run_date=started_at)

        valid_records, invalid_dropped = validate_raw_records(raw_items, "demo_seed")
        report.invalid_rows_dropped += invalid_dropped

        for rec in valid_records:
            role_family = job_filter.classify_role(rec.title)
            if role_family is None or not job_filter.matches_location(rec.location, rec.is_remote):
                report.rows_filtered_out += 1
                continue
            accepted_records.append((rec, role_family))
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
                logger.warning("Source %s failed: %s", conn.name, exc)
                report.sources_skipped.append(f"{conn.name} (fetch error: {exc})")
                continue

            report.sources_run.append(conn.name)
            report.rows_fetched += len(raw_payload)
            save_raw_snapshot(raw_dir, conn.name, raw_payload, run_date=started_at)

            normalized_items: list[dict[str, Any]] = []
            for item in raw_payload:
                norm = conn.normalize_item(item)
                if norm is not None:
                    normalized_items.append(norm)
                else:
                    report.invalid_rows_dropped += 1

            valid_records, invalid_dropped = validate_raw_records(normalized_items, conn.name)
            report.invalid_rows_dropped += invalid_dropped

            for rec in valid_records:
                role_family = job_filter.classify_role(rec.title)
                if role_family is None or not job_filter.matches_location(rec.location, rec.is_remote):
                    report.rows_filtered_out += 1
                    continue
                accepted_records.append((rec, role_family))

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
        score_jobs(all_jobs, cfg.get("scoring", {}))
        store.update_enrichments(all_jobs)

        report.finished_at = datetime.now(timezone.utc)
        store.record_pipeline_run(report)

        payload = build_dashboard_payload(store, job_filter, mode=mode)
        export_dashboard_data(payload, dashboard_json, dashboard_js)

    logger.info("\n%s", format_quality_summary(report))
    logger.info("Exported dashboard data to %s", dashboard_json)
    return report


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ghostjob-radar",
        description="Track DA/DE/DS job postings, score ghost/repost risk, and extract skill demand.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--demo",
        action="store_true",
        help="Run using the realistic bundled seed dataset (default when no mode is specified).",
    )
    mode_group.add_argument(
        "--live",
        action="store_true",
        help="Fetch postings from live public API/ATS endpoints defined in config/sources.yaml.",
    )
    parser.add_argument(
        "--sources",
        type=str,
        default=None,
        help="Comma-separated list of live sources to run (e.g., remotive,greenhouse).",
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


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    mode = "live" if args.live else "demo"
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
