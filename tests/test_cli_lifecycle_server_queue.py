"""The run lifecycle and the model-server queue: the wait sits inside the cleanup envelope."""
from __future__ import annotations

import argparse
import json
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from quodeq import cli_evaluation
from quodeq.analysis.runner import EvaluationError
from quodeq.cli import ResolvedInputs
from quodeq.analysis.manifest_models import SourceManifest


@pytest.fixture
def run(tmp_path: Path, monkeypatch):
    src = tmp_path / "src"
    src.mkdir()
    evaluation_dir = tmp_path / "reports" / "proj" / "run1" / "evaluation"
    evaluation_dir.mkdir(parents=True)
    evidence_dir = evaluation_dir.parent / "evidence"
    evidence_dir.mkdir()
    config = MagicMock()
    config.options.dimensions = []
    config.options.deadline_at = None
    pipeline_calls: list[int] = []
    monkeypatch.setattr(cli_evaluation, "build_run_config", lambda *a, **k: config)
    monkeypatch.setattr(cli_evaluation, "execute_pipeline", lambda *a, **k: pipeline_calls.append(1) or 0)
    monkeypatch.setattr(cli_evaluation, "save_manifest", lambda *a: None)
    monkeypatch.setattr(cli_evaluation, "emit_marker", lambda *a, **k: None)
    monkeypatch.setattr("quodeq._cli_lifecycle.record_run_start", lambda *a, **k: None)
    inputs = ResolvedInputs(src=src, language="python", manifest=SourceManifest(), dims_data={})
    args = argparse.Namespace(repo=str(src), dry_run=False, queue_class=None, exclusive=False, queue_timeout=None)
    paths = (tmp_path / "reports", evidence_dir, evaluation_dir)
    return args, inputs, paths, pipeline_calls, evaluation_dir.parent


def test_a_queue_timeout_fails_the_run_and_still_cleans_up(run, monkeypatch):
    args, inputs, paths, pipeline_calls, run_dir = run

    @contextmanager
    def timed_out(*_a, **_k):
        raise EvaluationError("Gave up after waiting 10s for the model server")
        yield  # pragma: no cover

    monkeypatch.setattr("quodeq._cli_lifecycle.model_server_turn", timed_out)
    assert cli_evaluation.run_pipeline_with_cleanup(args, inputs, paths) == 1
    assert pipeline_calls == []
    assert not (run_dir / ".pid").exists()
    assert json.loads((run_dir / "status.json").read_text(encoding="utf-8"))["state"] == "failed"


def test_a_local_server_run_records_its_queue_block(run, monkeypatch):
    args, inputs, paths, pipeline_calls, run_dir = run
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    monkeypatch.delenv("AI_CMD", raising=False)
    monkeypatch.delenv("QUODEQ_QUEUE_CLASS", raising=False)
    assert cli_evaluation.run_pipeline_with_cleanup(args, inputs, paths) == 0
    assert pipeline_calls == [1]
    queue = json.loads((run_dir / "settings.json").read_text(encoding="utf-8"))["queue"]
    assert queue["server"] == "http://localhost:11434" and queue["class"] == "manual"
    assert queue["waited_s"] == 0 and queue["yields"] == 0 and queue["outcome"] == "held"


def test_bad_queue_options_at_run_start_exit_2(run, monkeypatch):
    args, inputs, paths, pipeline_calls, run_dir = run
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    monkeypatch.delenv("AI_CMD", raising=False)
    monkeypatch.setenv("QUODEQ_EXCLUSIVE", "maybe")
    assert cli_evaluation.run_pipeline_with_cleanup(args, inputs, paths) == 2
    assert pipeline_calls == [] and not (run_dir / ".pid").exists()
