"""The seed plumbing: AI_SEED env -> AnalysisOptions.ai_seed (the cache key),
and a run started from the app never inheriting the server's own AI_SEED.
The calls themselves: tests/analysis/test_run_env_seed.py."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quodeq.analysis.cache import model_id_from
from quodeq.analysis.runner import AnalysisOptions
from quodeq.cli_evaluation import ResolvedInputs, build_run_config
from quodeq.cli_parser import build_parser
from quodeq.services.base import EvaluationOptions
from quodeq.services.filesystem import FilesystemActionProvider


class TestSeedInCacheKey:
    def _model_id(self, **options) -> str:
        return model_id_from(SimpleNamespace(options=AnalysisOptions(ai_model="gemma", **options)))

    def test_no_seed_keeps_existing_keys(self) -> None:
        assert self._model_id() == self._model_id(ai_seed=None) == "gemma"
        assert self._model_id(ai_effort="low", ai_temperature=0.7) == "gemma@low temp=0.7"

    def test_a_seed_suffixes_the_model_id(self) -> None:
        assert self._model_id(ai_seed=42) == "gemma seed=42"
        assert self._model_id(ai_seed=0) == "gemma seed=0"
        assert self._model_id(ai_effort="low", ai_temperature=0.0, ai_seed=7) == "gemma@low temp=0 seed=7"

    def test_each_seed_gets_its_own_key(self) -> None:
        keys = {self._model_id(ai_seed=seed) for seed in (None, 0, 1, 42)}
        assert len(keys) == 4


@pytest.mark.parametrize(("env", "expected"), [({"AI_SEED": "42"}, 42), ({}, None)])
def test_cli_reads_the_run_seed_from_env(tmp_path: Path, env, expected) -> None:
    (tmp_path / "app.py").write_text("")
    args = build_parser().parse_args(["evaluate", str(tmp_path), "-d", "security"])
    inputs = ResolvedInputs(src=tmp_path, language="python", manifest=None, dims_data={})
    with patch("quodeq.cli_evaluation.get_ai_model", return_value="m"):
        config = build_run_config(
            args, inputs=inputs, reports_root=tmp_path, evidence_dir=tmp_path,
            env={"HOME": str(tmp_path), **env},
        )
    assert config.options.ai_seed == expected


class _StubJobs:
    def __init__(self) -> None:
        self.env: dict = {}

    def start_job(self, cmd, launch=None):
        self.env = launch.env
        return {"jobId": "test"}


def test_the_server_s_own_ai_seed_never_reaches_a_run(tmp_path: Path, monkeypatch) -> None:
    """The app cannot set a seed yet, so a run it starts sends none."""
    monkeypatch.setenv("AI_SEED", "42")
    repo = tmp_path / "repo"
    repo.mkdir()
    jobs = _StubJobs()
    FilesystemActionProvider(job_manager=jobs).start_evaluation(
        repo=str(repo), reports_dir=str(tmp_path / "reports"), options=EvaluationOptions(),
    )
    assert jobs.env and "AI_SEED" not in jobs.env
