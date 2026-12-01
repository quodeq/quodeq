"""The CLI's end-of-run coverage line, read from status.json."""
from __future__ import annotations

import json
from pathlib import Path

from quodeq.cli_run_outcome import run_coverage_line


def _status(run_dir: Path, **fields) -> Path:
    (run_dir / "status.json").write_text(json.dumps({"state": "done", **fields}), encoding="utf-8")
    return run_dir


def test_a_cut_run_says_how_much_it_covered_and_why(tmp_path: Path) -> None:
    run = _status(tmp_path, exit_reason="time_limit", coverage={
        "files_total": 150, "files_read": 65, "files_failed": 0, "files_not_reached": 85})
    assert run_coverage_line(run) == "Coverage: 65 of 150 file analyses, time limit"


def test_a_complete_run_reads_all_of_all(tmp_path: Path) -> None:
    run = _status(tmp_path, exit_reason=None, coverage={
        "files_total": 150, "files_read": 150, "files_failed": 0, "files_not_reached": 0})
    assert run_coverage_line(run) == "Coverage: 150 of 150 file analyses"


def test_no_line_without_a_coverage_record(tmp_path: Path) -> None:
    assert run_coverage_line(_status(tmp_path)) is None
