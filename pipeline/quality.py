"""Schema validation and data-quality reporting helpers."""

from __future__ import annotations

import logging
from typing import Any

from pydantic import ValidationError

from pipeline.models import DataQualityReport, RawJobRecord

logger = logging.getLogger(__name__)


def validate_raw_records(
    items: list[dict[str, Any]],
    source_name: str,
) -> tuple[list[RawJobRecord], int]:
    """Validate normalized connector dicts against RawJobRecord schema.

    Returns (valid_records, invalid_rows_dropped).
    """
    valid: list[RawJobRecord] = []
    invalid_count = 0

    for item in items:
        try:
            record = RawJobRecord.model_validate(item)
            # Basic sanity checks beyond Pydantic field types
            if (
                record.salary_min is not None
                and record.salary_max is not None
                and record.salary_max < record.salary_min
            ):
                record.salary_min, record.salary_max = record.salary_max, record.salary_min
            valid.append(record)
        except ValidationError as exc:
            invalid_count += 1
            logger.debug("Dropped invalid row from %s: %s", source_name, exc.errors()[0])

    return valid, invalid_count


def format_quality_summary(report: DataQualityReport) -> str:
    """Render a concise human-readable data-quality log block."""
    duration = ""
    if report.finished_at:
        secs = (report.finished_at - report.started_at).total_seconds()
        duration = f" ({secs:.2f}s)"
    lines = [
        f"=== Pipeline Quality Summary [{report.run_id}]{duration} ===",
        f"  Mode:                 {report.mode}",
        f"  Sources run:          {', '.join(report.sources_run) or 'none'}",
        f"  Sources skipped:      {', '.join(report.sources_skipped) or 'none'}",
        f"  Rows fetched:         {report.rows_fetched}",
        f"  Invalid rows dropped: {report.invalid_rows_dropped}",
        f"  Filtered out:         {report.rows_filtered_out}",
        f"  Duplicates merged:    {report.duplicates_merged}",
        f"  New jobs inserted:    {report.new_jobs}",
        f"  Existing updated:     {report.updated_jobs}",
        f"  Reposts detected:     {report.reposts_detected}",
    ]
    if report.notes:
        lines.append(f"  Notes:                {report.notes}")
    return "\n".join(lines)
