"""Incomplete runs (done plus an incomplete_reason in status.json) carry their
coverage and reason on every payload that names them, and still feed the
trend; a complete run's payloads are unchanged."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from quodeq.core.run.completeness import completeness_wire
from quodeq.core.run.coverage import Coverage
from quodeq.core.run.state import RunState
from quodeq.core.types import DimensionSummary
from quodeq.data.fs.report_parser import RunInfo
from quodeq.data.fs.report_parser.runs import list_runs
from quodeq.services.dashboard import build_dashboard
from quodeq.services.dashboard_trend import build_accumulated_trend, run_info_payload
from tests.services._dashboard_fixtures import _dim

_COVERAGE = Coverage(50, 29, 2)
_WIRE = {"filesTotal": 50, "filesRead": 29, "filesFailed": 2, "filesNotReached": 19, "filesExcluded": 0}


def _info(run_id: str, *, incomplete: bool, day: str = "2024-03-01") -> RunInfo:
    if incomplete:
        return RunInfo(run_id, day, day, status=RunState.DONE, coverage=_COVERAGE, incomplete_reason="time_limit")
    return RunInfo(run_id, day, day, status=RunState.DONE)


def _write_status(run_dir: Path, status: dict) -> None:
    run_dir.mkdir(parents=True)
    (run_dir / "status.json").write_text(json.dumps(status), encoding="utf-8")


def test_list_runs_reads_a_done_runs_incomplete_reason(tmp_path: Path) -> None:
    _write_status(tmp_path / "proj" / "run-a", {
        "state": "done", "incomplete_reason": "time_limit", "coverage": _COVERAGE.to_dict(),
    })
    info = list_runs(tmp_path, "proj")[0]
    assert (info.status, info.coverage, info.incomplete_reason) == (RunState.DONE, _COVERAGE, "time_limit")


def test_a_cancelled_run_carries_no_coverage_detail(tmp_path: Path) -> None:
    _write_status(tmp_path / "proj" / "run-a", {
        "state": "cancelled", "incomplete_reason": "time_limit", "coverage": _COVERAGE.to_dict(),
    })
    assert list_runs(tmp_path, "proj")[0].incomplete_reason is None


def test_a_done_run_carries_no_coverage_detail(tmp_path: Path) -> None:
    _write_status(tmp_path / "proj" / "run-a", {"state": "done", "coverage": Coverage(50, 50).to_dict()})
    info = list_runs(tmp_path, "proj")[0]
    assert (info.status, info.coverage, info.incomplete_reason) == (RunState.DONE, None, None)


def test_run_payload_carries_coverage_only_when_incomplete() -> None:
    incomplete = run_info_payload(_info("i", incomplete=True))
    done = run_info_payload(_info("d", incomplete=False))
    assert (incomplete["incompleteReason"], incomplete["coverage"], set(done)) == (
        "time_limit", _WIRE, {"runId", "dateISO", "dateLabel"})


def test_completeness_wire_is_empty_without_a_reason() -> None:
    assert completeness_wire(_COVERAGE, None) == {}


def test_an_incomplete_run_is_a_trend_point_that_says_so() -> None:
    runs = [_info("i", incomplete=True), _info("d", incomplete=False, day="2024-02-01")]
    trend = build_accumulated_trend(runs, lambda _rid: [_dim("security", "B", "7.0")])
    assert [(e["runId"], e.get("incompleteReason")) for e in trend] == [("i", "time_limit"), ("d", None)]


def _dashboard(tmp_path: Path, run: str) -> dict:
    summary = DimensionSummary(dimensions_count=1, overall_grade="B", numeric_average=7.0)
    runs = [_info("new", incomplete=True), _info("old", incomplete=False, day="2024-02-01")]
    with (
        patch("quodeq.services.dashboard.list_runs", return_value=runs),
        patch("quodeq.services.dashboard.read_run_data", return_value=[_dim("security", "B", "7.0")]),
        patch("quodeq.services.dashboard.summarize_dimensions", return_value=summary),
    ):
        return build_dashboard(str(tmp_path), "proj", run)


def test_dashboard_lists_an_incomplete_run_with_its_reason(tmp_path: Path) -> None:
    result = _dashboard(tmp_path, "latest")
    assert (result["availableRuns"][0]["incompleteReason"], "incompleteReason" in result["availableRuns"][1]) == (
        "time_limit", False)


def test_an_incomplete_run_is_still_the_latest_and_says_so(tmp_path: Path) -> None:
    selected = _dashboard(tmp_path, "latest")["selectedRun"]
    assert (selected["runId"], selected["incompleteReason"]) == ("new", "time_limit")


def test_dashboard_selected_incomplete_run_carries_coverage(tmp_path: Path) -> None:
    selected = _dashboard(tmp_path, "new")["selectedRun"]
    assert (selected["incompleteReason"], selected["coverage"]) == ("time_limit", _WIRE)
