"""The files-per-call plumbing: QUODEQ_FILES_PER_CALL env -> AnalysisOptions
(the cache key), and a run started from the app never inheriting the server's
own value. The calls themselves: tests/analysis/test_run_env_files_per_call.py."""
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

_VAR = "QUODEQ_FILES_PER_CALL"


class TestFilesPerCallInCacheKey:
    def _model_id(self, **options) -> str:
        return model_id_from(SimpleNamespace(options=AnalysisOptions(ai_model="gemma", **options)))

    def test_unset_or_the_default_keeps_existing_keys(self) -> None:
        assert self._model_id() == self._model_id(files_per_call=None) == self._model_id(files_per_call=3) == "gemma"
        assert self._model_id(ai_effort="low", ai_seed=7, files_per_call=3) == "gemma@low seed=7"

    def test_a_lower_count_suffixes_the_model_id(self) -> None:
        assert self._model_id(files_per_call=1) == "gemma files_per_call=1"
        assert self._model_id(ai_effort="low", ai_temperature=0.7, ai_seed=7, files_per_call=2) == (
            "gemma@low temp=0.7 seed=7 files_per_call=2")

    def test_files_judged_alone_never_share_a_key_with_batched_ones(self) -> None:
        keys = {self._model_id(files_per_call=value) for value in (None, 1, 2)}
        assert len(keys) == 3


@pytest.mark.parametrize(("env", "expected"), [({_VAR: "1"}, 1), ({_VAR: "3"}, 3), ({}, None)])
def test_cli_reads_the_run_count_from_env(tmp_path: Path, env, expected) -> None:
    (tmp_path / "app.py").write_text("")
    args = build_parser().parse_args(["evaluate", str(tmp_path), "-d", "security"])
    inputs = ResolvedInputs(src=tmp_path, language="python", manifest=None, dims_data={})
    with patch("quodeq.cli_evaluation.get_ai_model", return_value="m"):
        config = build_run_config(
            args, inputs=inputs, reports_root=tmp_path, evidence_dir=tmp_path,
            env={"HOME": str(tmp_path), **env},
        )
    assert config.options.files_per_call == expected


class _StubJobs:
    def __init__(self) -> None:
        self.env: dict = {}

    def start_job(self, cmd, launch=None):
        self.env = launch.env
        return {"jobId": "test"}


def test_the_server_s_own_count_never_reaches_a_run(tmp_path: Path, monkeypatch) -> None:
    """The app cannot set a count, so a run it starts batches as usual."""
    monkeypatch.setenv(_VAR, "1")
    repo = tmp_path / "repo"
    repo.mkdir()
    jobs = _StubJobs()
    FilesystemActionProvider(job_manager=jobs).start_evaluation(
        repo=str(repo), reports_dir=str(tmp_path / "reports"), options=EvaluationOptions(),
    )
    assert jobs.env and _VAR not in jobs.env
