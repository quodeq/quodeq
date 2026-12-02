"""``--require-complete``: any run that leaves files unread exits non-zero.

Wired like ``--time-limit``: a CLI flag, an env var the dashboard sets on
the subprocess (QUODEQ_REQUIRE_COMPLETE), and an API payload field.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from quodeq.api.routes_evaluation import build_evaluation_options
from quodeq.cli_evaluation import finalize_run_evaluate
from quodeq.cli_parser import build_parser
from quodeq.services.base import EvaluationOptions
from quodeq.services.evaluation_mixin import FsEvaluationMixin

_CUT = {"files_total": 50, "files_read": 15, "files_failed": 0, "files_not_reached": 35}


def _time_limited_run(tmp_path: Path) -> Path:
    (tmp_path / "status.json").write_text(
        json.dumps({"state": "done", "exit_reason": "time_limit", "coverage": _CUT}), encoding="utf-8")
    (tmp_path / "dimensions.json").write_text(json.dumps({"dimensions": {
        "security": {"state": "done", "exit_reason": "time_limit", "coverage": _CUT}}}), encoding="utf-8")
    return tmp_path


def _finish(run: Path, *, flag: bool) -> int:
    args = argparse.Namespace(diff_from="main", evidence_only=False, sarif=None, require_complete=flag)
    return finalize_run_evaluate(args, run / "evaluation", 0)


def test_the_flag_parses():
    assert build_parser().parse_args(["evaluate", ".", "--require-complete"]).require_complete is True
    assert build_parser().parse_args(["evaluate", "."]).require_complete is False


def test_a_time_limited_run_exits_five_and_says_why(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("QUODEQ_REQUIRE_COMPLETE", raising=False)
    assert _finish(_time_limited_run(tmp_path), flag=True) == 5
    assert "15 of 50 file analyses, time limit" in capsys.readouterr().err


def test_without_the_flag_a_time_limited_run_exits_zero(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("QUODEQ_REQUIRE_COMPLETE", raising=False)
    assert _finish(_time_limited_run(tmp_path), flag=False) == 0


def test_the_env_var_asks_for_it_too(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("QUODEQ_REQUIRE_COMPLETE", "1")
    assert _finish(_time_limited_run(tmp_path), flag=False) == 5


def test_the_api_option_reaches_the_subprocess_env():
    options = build_evaluation_options({"repo": ".", "requireComplete": True})
    env = FsEvaluationMixin()._build_eval_env(options, env={})
    assert (options.require_complete, env["QUODEQ_REQUIRE_COMPLETE"]) == (True, "1")
    assert "QUODEQ_REQUIRE_COMPLETE" not in FsEvaluationMixin()._build_eval_env(EvaluationOptions(), env={})


def test_a_run_with_only_excluded_files_left_passes(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.delenv("QUODEQ_REQUIRE_COMPLETE", raising=False)
    coverage = {"files_total": 48, "files_read": 48, "files_failed": 0, "files_not_reached": 0, "files_excluded": 2}
    (tmp_path / "status.json").write_text(json.dumps({"state": "done", "coverage": coverage}), encoding="utf-8")
    (tmp_path / "dimensions.json").write_text(json.dumps({"dimensions": {
        "security": {"state": "done", "coverage": coverage}}}), encoding="utf-8")
    assert _finish(tmp_path, flag=True) == 0
    assert "Coverage: 48 of 48 file analyses, 2 excluded" in capsys.readouterr().out
