"""Every payload that names a run carries what it was made with when the run
recorded it (settings.json), and nothing for a run that recorded none."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from quodeq.core.run.settings_summary import RunSettingsSummary
from quodeq.core.run.state import RunState
from quodeq.core.types import DimensionSummary
from quodeq.data.fs.report_parser import RunInfo
from quodeq.data.fs.report_parser.runs import list_runs
from quodeq.services.dashboard import build_dashboard
from quodeq.services.dashboard_trend import build_accumulated_trend
from tests.services._dashboard_fixtures import _dim

_SUMMARY = RunSettingsSummary("ollama", ("qwen3:8b",), "low", True, 0.1, True, effort_asked="low")
_WIRE = {"provider": "ollama", "models": ["qwen3:8b"], "effort": "low", "thinking": True,
         "temperature": 0.1, "temperatureDefault": True}


def _write_run(run_dir: Path, settings: dict | None) -> None:
    run_dir.mkdir(parents=True)
    (run_dir / "status.json").write_text(json.dumps({"state": "done"}), encoding="utf-8")
    if settings is not None:
        (run_dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")


def test_list_runs_reads_the_settings_record(tmp_path: Path) -> None:
    _write_run(tmp_path / "proj" / "new", {"run": {"provider": "ollama", "model": "m", "effort": "none",
                                                   "temperature": 0.0}, "sources": {"temperature": "env"}})
    _write_run(tmp_path / "proj" / "old", None)
    by_id = {r.run_id: r.settings for r in list_runs(tmp_path, "proj")}
    assert (by_id["new"].models, by_id["new"].effort, by_id["new"].temperature, by_id["old"]) == (
        ("m",), "none", 0.0, None)


def _infos() -> list[RunInfo]:
    return [
        RunInfo("new", "2024-03-01", "2024-03-01", status=RunState.DONE, settings=_SUMMARY),
        RunInfo("old", "2024-02-01", "2024-02-01", status=RunState.DONE),
    ]


def test_trend_rows_carry_settings_only_when_recorded() -> None:
    trend = build_accumulated_trend(_infos(), lambda _rid: [_dim("security", "B", "7.0")])
    assert [(e["runId"], e.get("settings")) for e in trend] == [("new", _WIRE), ("old", None)]


def _dashboard(tmp_path: Path, run: str) -> dict:
    summary = DimensionSummary(dimensions_count=1, overall_grade="B", numeric_average=7.0)
    with (
        patch("quodeq.services.dashboard.list_runs", return_value=_infos()),
        patch("quodeq.services.dashboard.read_run_data", return_value=[_dim("security", "B", "7.0")]),
        patch("quodeq.services.dashboard.summarize_dimensions", return_value=summary),
    ):
        return build_dashboard(str(tmp_path), "proj", run)


def test_available_runs_carry_settings_only_when_recorded(tmp_path: Path) -> None:
    runs = _dashboard(tmp_path, "latest")["availableRuns"]
    assert (runs[0]["settings"], "settings" in runs[1]) == (_WIRE, False)


def test_selected_run_carries_its_settings(tmp_path: Path) -> None:
    assert _dashboard(tmp_path, "latest")["selectedRun"]["settings"] == _WIRE


def test_an_old_selected_run_has_no_settings_key(tmp_path: Path) -> None:
    assert "settings" not in _dashboard(tmp_path, "old")["selectedRun"]
