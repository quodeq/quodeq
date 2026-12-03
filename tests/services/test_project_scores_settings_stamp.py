"""The project scores memo sees an in-flight run's settings record, which the
run fills in while it runs; the persisted row fingerprint ignores it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from quodeq.data.fs.run_files import run_fingerprint, run_settings_stamp
from quodeq.services.scoring import get_project_scores_stamped


def _write_settings(run_dir: Path, api: dict) -> None:
    (run_dir / "settings.json").write_text(json.dumps({"run": {"provider": "ollama"}, "api": api}), encoding="utf-8")


@pytest.fixture
def running_run(tmp_path, monkeypatch) -> Path:
    run_dir = tmp_path / "evaluations" / "proj" / "run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "status.json").write_text(json.dumps({"state": "running"}), encoding="utf-8")
    monkeypatch.setenv("QUODEQ_EVALUATIONS_DIR", str(tmp_path / "evaluations"))
    monkeypatch.setenv("QUODEQ_INDEX_DB_PATH", str(tmp_path / "index.db"))
    monkeypatch.setenv("QUODEQ_SCORE_CACHE_PATH", str(tmp_path / "score_cache.db"))
    # A live process holds the run, so it reads as in flight.
    monkeypatch.setattr("quodeq.data.fs.report_parser.runs.resolve_external_pid", lambda *_a: 4242)
    return run_dir


def test_an_in_flight_run_recording_its_call_settings_changes_the_stamp(running_run: Path) -> None:
    root = running_run.parent.parent
    _write_settings(running_run, {})
    _, before = get_project_scores_stamped(root, "proj")
    _write_settings(running_run, {"reasoning_effort": "none", "temperature": 0.1})
    _, after = get_project_scores_stamped(root, "proj")
    assert before is not None and after != before


def test_the_settings_record_stays_out_of_the_persisted_row_fingerprint(tmp_path: Path) -> None:
    before = run_fingerprint(tmp_path)
    _write_settings(tmp_path, {"temperature": 0.1})
    assert (run_fingerprint(tmp_path), run_settings_stamp(tmp_path) is not None) == (before, True)
