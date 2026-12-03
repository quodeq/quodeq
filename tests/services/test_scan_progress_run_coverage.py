"""The progress API exposes the coverage of each dimension and of the run."""
from __future__ import annotations

import json
from pathlib import Path

from quodeq.services.scan_progress import build_scan_progress
from quodeq.shared.serialization import to_camel_dict

_COVERAGE = {"files_total": 50, "files_read": 15, "files_failed": 5, "files_not_reached": 30, "files_excluded": 2}


def _progress(tmp_path: Path, run_coverage: object, **status: object) -> dict:
    project = tmp_path / "proj"
    run = project / "run"
    run.mkdir(parents=True)
    (project / "scan.json").write_text(json.dumps({"total_files": 50}), encoding="utf-8")
    (run / "status.json").write_text(json.dumps({
        "state": "done", "exit_reason": "time_limit", "coverage": run_coverage,
        "started_at": "2026-12-01T08:00:00+00:00", "dimensions": ["security"], **status,
    }), encoding="utf-8")
    (run / "dimensions.json").write_text(json.dumps({
        "dimensions": {"security": {"state": "done", "exit_reason": "time_limit", "coverage": _COVERAGE}},
    }), encoding="utf-8")
    return to_camel_dict(build_scan_progress("job-1", run, time_limit_s=None))


def test_the_progress_carries_run_and_dimension_coverage(tmp_path: Path) -> None:
    progress = _progress(tmp_path, _COVERAGE)
    security = next(d for d in progress["dimensions"] if d["id"] == "security")
    assert progress["coverage"]["filesNotReached"] == 30
    assert security["coverage"]["filesFailed"] == 5
    assert (progress["coverage"]["filesExcluded"], security["coverage"]["filesExcluded"]) == (2, 2)


def test_a_run_without_coverage_reports_none(tmp_path: Path) -> None:
    assert "coverage" not in _progress(tmp_path, None)


def test_an_incomplete_run_says_why(tmp_path: Path) -> None:
    progress = _progress(tmp_path, _COVERAGE, incomplete_reason="time_limit")
    assert (progress["state"], progress["incompleteReason"]) == ("done", "time_limit")
