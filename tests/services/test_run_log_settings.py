"""The run log carries what each run was made with, from its settings.json;
a run that recorded none carries no ``settings`` key."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from quodeq.core.types.job import JobSnapshot
from quodeq.services.run_log import RunChangeFiller, build_run_log, clear_partial_memo

PROJECT = "proj"
STARTED = {"run-old": "2026-10-14T02:00:00Z", "run-new": "2026-10-15T02:00:00Z"}
RECORD = {"run": {"provider": "ollama", "model": "qwen3:8b", "effort": "none", "temperature": 0.1},
          "sources": {"temperature": "default"}, "api": {"enable_thinking": False}}


def _write_run(root: Path, run_id: str, settings: dict | None) -> None:
    run_dir = root / PROJECT / run_id
    (run_dir / "evaluation").mkdir(parents=True)
    (run_dir / "evaluation" / "security.json").write_text(json.dumps({
        "dimension": "security", "principles": [], "violations": [], "compliance": [],
    }), encoding="utf-8")
    (run_dir / "status.json").write_text(json.dumps({"state": "done", "started_at": STARTED[run_id]}), encoding="utf-8")
    if settings is not None:
        (run_dir / "settings.json").write_text(json.dumps(settings), encoding="utf-8")


class _Provider:
    def list_project_evaluations(self, project: str, reports_dir: str | None = None) -> list[JobSnapshot]:
        return [JobSnapshot(job_id=f"ext-{r}", status="done", started_at=s, output_project=PROJECT, output_run_id=r)
                for r, s in STARTED.items()]


@pytest.fixture
def evals(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "evaluations"
    _write_run(root, "run-old", None)
    _write_run(root, "run-new", RECORD)
    monkeypatch.setenv("QUODEQ_EVALUATIONS_DIR", str(root))
    monkeypatch.setenv("QUODEQ_INDEX_DB_PATH", str(tmp_path / "index.db"))
    monkeypatch.setenv("QUODEQ_SCORE_CACHE_PATH", str(tmp_path / "score_cache.db"))
    clear_partial_memo()
    yield root
    clear_partial_memo()


def test_run_log_entries_carry_settings_only_when_recorded(evals) -> None:
    runs = build_run_log(evals, PROJECT, provider=_Provider(), filler=RunChangeFiller(budget_s=60.0))["runs"]
    by_id = {r["runId"]: r for r in runs}
    assert by_id["run-new"]["settings"] == {
        "provider": "ollama", "models": ["qwen3:8b"], "effort": "none", "thinking": False,
        "temperature": 0.1, "temperatureDefault": True,
    }
    assert "settings" not in by_id["run-old"]
