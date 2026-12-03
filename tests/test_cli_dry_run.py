"""``quodeq evaluate --dry-run`` evaluates nothing, so it leaves no run among
the evaluations; its resolved settings stay available to the caller."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import pytest

from quodeq import cli_evaluation
from quodeq.cli_dry_run import KEEP_DRY_RUNS, dry_runs_root, route_dry_run_output
from quodeq.cli_parser import build_parser
from quodeq.data.fs.report_parser.runs import list_runs


@pytest.fixture
def src(tmp_path: Path) -> Path:
    folder = tmp_path / "src"
    folder.mkdir()
    (folder / "a.py").write_text("def f():\n    return 1\n", encoding="utf-8")
    return folder


def _evaluate(*argv: str) -> int:
    return cli_evaluation.run_evaluate(build_parser().parse_args(["evaluate", *argv]))


def _run_dirs(root: Path) -> list[Path]:
    return [run for project in root.iterdir() if project.is_dir() for run in project.iterdir() if run.is_dir()]


def test_dry_run_goes_to_the_dry_runs_folder_whatever_output_says(tmp_path, caplog):
    args = argparse.Namespace(dry_run=True, output=str(tmp_path / "out"))
    route_dry_run_output(args)
    assert Path(args.output) == Path(os.environ["QUODEQ_DIR"]) / "dry-runs" == dry_runs_root()
    assert f"--output is ignored by a dry run: it writes to {dry_runs_root()}" in caplog.text


def test_no_warning_without_output(caplog):
    """argparse's default -o is the evaluations folder: nothing was asked."""
    args = argparse.Namespace(dry_run=True, output=os.environ["QUODEQ_EVALUATIONS_DIR"])
    route_dry_run_output(args)
    assert "--output" not in caplog.text


def test_a_real_run_keeps_its_output(tmp_path):
    args = argparse.Namespace(dry_run=False, output=str(tmp_path / "evaluations"))
    route_dry_run_output(args)
    assert args.output == str(tmp_path / "evaluations")


def test_dry_run_leaves_nothing_list_runs_returns(src, tmp_path, capsys):
    evaluations = tmp_path / "evaluations"
    assert _evaluate(str(src), "--dry-run", "-d", "security", "-o", str(evaluations)) == 0

    leftovers = [p for p in evaluations.rglob("*")] if evaluations.exists() else []
    assert leftovers == []
    [run_dir] = _run_dirs(dry_runs_root())
    assert list_runs(evaluations, run_dir.parent.name) == []

    # The last line of stdout is the settings, as one JSON object; the file holds the same.
    last = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert last["dry_run"] is True and Path(last["settings_path"]) == run_dir / "settings.json"
    assert last["settings"] == json.loads((run_dir / "settings.json").read_text(encoding="utf-8"))
    assert last["settings"]["run"]["dimensions"] == ["security"] and "sources" in last["settings"]


def test_a_dry_run_never_takes_a_turn_on_the_model_server(src, monkeypatch):
    """No model call, so no queue: --exclusive and --queue-timeout are checked, then unused."""
    monkeypatch.setenv("AI_PROVIDER", "ollama")
    monkeypatch.delenv("AI_CMD", raising=False)
    monkeypatch.setattr("quodeq.cli_run_identity.record_run_identity", lambda *a, **k: None)
    assert _evaluate(str(src), "--dry-run", "-d", "security", "--exclusive", "--queue-timeout", "1") == 0
    [run_dir] = _run_dirs(dry_runs_root())
    assert "queue" not in json.loads((run_dir / "settings.json").read_text(encoding="utf-8"))
    assert not (Path(os.environ["QUODEQ_DIR"]) / "model_server_queue").exists()


def test_only_the_newest_dry_runs_are_kept(src):
    for _ in range(KEEP_DRY_RUNS + 2):
        assert _evaluate(str(src), "--dry-run", "-d", "security") == 0
    assert len(_run_dirs(dry_runs_root())) == KEEP_DRY_RUNS


def test_a_real_run_still_lands_among_the_evaluations(src, tmp_path, monkeypatch):
    """Same path minus --dry-run: the run folder is in --output, listed as done."""
    evaluations = tmp_path / "evaluations"
    monkeypatch.setattr(cli_evaluation, "check_evaluate_prereqs", lambda env=None: None)
    monkeypatch.setattr("quodeq._cli_pipeline_exec.run_full", lambda *a, **k: {})
    _evaluate(str(src), "-d", "security", "-o", str(evaluations))

    [run_dir] = _run_dirs(evaluations)
    assert [r.run_id for r in list_runs(evaluations, run_dir.parent.name)] == [run_dir.name]
    assert not dry_runs_root().exists()
