"""``quodeq evaluate --dry-run`` evaluates nothing, so it leaves no run among
the evaluations; its resolved settings stay available to the caller."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import pytest

from quodeq import cli_evaluation
from quodeq.cli_dry_run import dry_runs_root, route_dry_run_output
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


def test_dry_run_goes_to_the_dry_runs_folder_whatever_output_says(tmp_path):
    args = argparse.Namespace(dry_run=True, output=str(tmp_path / "evaluations"))
    route_dry_run_output(args)
    assert Path(args.output) == Path(os.environ["QUODEQ_DIR"]) / "dry-runs" == dry_runs_root()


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

    # The resolved settings are on disk where the CLI says, and printed.
    settings = json.loads((run_dir / "settings.json").read_text(encoding="utf-8"))
    assert settings["run"]["dimensions"] == ["security"]
    assert "sources" in settings
    out = capsys.readouterr().out
    assert '"sources"' in out and '"dimensions"' in out


def test_a_real_run_still_lands_among_the_evaluations(src, tmp_path, monkeypatch):
    """Same path minus --dry-run: the run folder is in --output, listed as done."""
    evaluations = tmp_path / "evaluations"
    monkeypatch.setattr(cli_evaluation, "check_evaluate_prereqs", lambda env=None: None)
    monkeypatch.setattr("quodeq._cli_pipeline_exec.run_full", lambda *a, **k: {})
    _evaluate(str(src), "-d", "security", "-o", str(evaluations))

    [run_dir] = _run_dirs(evaluations)
    assert [r.run_id for r in list_runs(evaluations, run_dir.parent.name)] == [run_dir.name]
    assert not dry_runs_root().exists()
