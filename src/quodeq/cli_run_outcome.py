"""What the CLI says about a finished run: its coverage, per dimension and in all.

The dimension lines read each report; the run line is printed after the run
lifecycle has closed, when status.json holds the terminal state, the exit
reason and the summed coverage.
"""
from __future__ import annotations

from pathlib import Path

from quodeq.core.run.coverage import Coverage, format_coverage
from quodeq.data.fs.run_status_store import read_status


def report_coverage(report: dict) -> str | None:
    """``"15 of 50 files, time limit"`` from a dimension report, or None when it has no file counts."""
    coverage = Coverage.from_dict({
        "files_total": report.get("sourceFileCount"),
        "files_read": report.get("filesRead"),
        "files_failed": report.get("filesFailed") or 0,
        "files_excluded": report.get("filesExcluded") or 0,
    })
    not_reached = report.get("filesNotReached")
    if coverage is not None and isinstance(not_reached, int) and not isinstance(not_reached, bool):
        # The report's own total: a diff run asks for fewer files than the project holds.
        coverage = Coverage(coverage.files_read + coverage.files_failed + not_reached,
                            coverage.files_read, coverage.files_failed, coverage.files_excluded)
    return format_coverage(coverage, report.get("exitReason")) if coverage is not None else None


def run_coverage_line(run_dir: Path) -> str | None:
    """``"Coverage: 140 of 150 file analyses, time limit"``, or None when unknown.

    The run figure counts file analyses (files x dimensions), since each
    dimension reads the project on its own.
    """
    status = read_status(run_dir) or {}
    coverage = Coverage.from_dict(status.get("coverage"))
    if coverage is None:
        return None
    return f"Coverage: {format_coverage(coverage, status.get('exit_reason'), unit='file analyses')}"


def print_run_coverage(run_dir: Path) -> None:
    """Print the run's coverage line when status.json records one."""
    line = run_coverage_line(run_dir)
    if line is not None:
        print(line)
