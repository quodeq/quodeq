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


def test_finish_run_exits_four_when_a_dimension_stopped_after_failures(tmp_path: Path, capsys) -> None:
    from quodeq.cli_run_outcome import finish_run
    run = _status(tmp_path, exit_reason="failure_streak", coverage={
        "files_total": 50, "files_read": 1, "files_failed": 5, "files_not_reached": 44})
    assert finish_run(run, 0) == 4
    assert "Coverage: 1 of 50 file analyses, 5 failed" in capsys.readouterr().out


def test_finish_run_keeps_zero_for_a_time_limited_run(tmp_path: Path) -> None:
    from quodeq.cli_run_outcome import finish_run
    assert finish_run(_status(tmp_path, exit_reason="time_limit"), 0) == 0


def test_evaluate_returns_the_run_exit_code(tmp_path: Path) -> None:
    import argparse
    from quodeq.cli_evaluation import finalize_run_evaluate
    run = _status(tmp_path, exit_reason="failure_streak")
    args = argparse.Namespace(diff_from="main", evidence_only=False, sarif=None, require_complete=False)
    assert finalize_run_evaluate(args, run / "evaluation", 0) == 4


def test_the_run_line_names_excluded_files(tmp_path: Path) -> None:
    run = _status(tmp_path, exit_reason=None, coverage={
        "files_total": 96, "files_read": 96, "files_failed": 0, "files_not_reached": 0, "files_excluded": 4})
    assert run_coverage_line(run) == "Coverage: 96 of 96 file analyses, 4 excluded"


def test_the_dimension_line_names_excluded_files() -> None:
    from quodeq.cli_run_outcome import report_coverage
    report = {"sourceFileCount": 48, "filesRead": 48, "filesFailed": 0, "filesNotReached": 0, "filesExcluded": 2}
    assert report_coverage(report) == "48 of 48 files, 2 excluded"
