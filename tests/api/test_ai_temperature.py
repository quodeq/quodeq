"""Tests for the temperature plumbing: evaluate payload ``aiTemperature`` ->
AI_TEMPERATURE env -> AnalysisOptions.ai_temperature (the cache key) and the
API call's temperature (see tests/analysis/test_run_env_temperature.py)."""
from __future__ import annotations

from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quodeq.analysis.cache import model_id_from
from quodeq.analysis.runner import AnalysisOptions
from quodeq.api.app import create_app
from quodeq.cli_evaluation import ResolvedInputs, build_run_config
from quodeq.cli_parser import build_parser
from quodeq.core.run.temperature import parse_temperature, temperature_text
from quodeq.services.base import ActionProvider, EvaluationOptions
from quodeq.services.filesystem import FilesystemActionProvider


class TestTemperatureInCacheKey:
    def _model_id(self, **options) -> str:
        return model_id_from(SimpleNamespace(options=AnalysisOptions(ai_model="gemma", **options)))

    @pytest.mark.parametrize("temperature", [None, 0.1])
    def test_default_temperature_keeps_existing_keys(self, temperature) -> None:
        assert self._model_id(ai_temperature=temperature) == "gemma"
        assert self._model_id(ai_effort="low", ai_temperature=temperature) == "gemma@low"

    def test_negative_zero_shares_the_key_of_zero(self) -> None:
        assert self._model_id(ai_temperature=-0.0) == self._model_id(ai_temperature=0.0) == "gemma temp=0"

    def test_another_temperature_suffixes_the_model_id(self) -> None:
        assert self._model_id(ai_temperature=0.7) == "gemma temp=0.7"
        assert self._model_id(ai_effort="low", ai_temperature=0.0) == "gemma@low temp=0"

    def test_each_temperature_gets_its_own_key(self) -> None:
        assert self._model_id(ai_temperature=0.2) != self._model_id(ai_temperature=0.3)

    def test_every_accepted_temperature_has_a_key_of_its_own_in_plain_decimals(self) -> None:
        """0 to 2 in steps of 0.01 is every temperature the rule accepts."""
        keys = [self._model_id(ai_temperature=step / 100) for step in range(201)]
        assert len(set(keys)) == len(keys)
        assert not [key for key in keys if "e" in key.partition("temp=")[2]]


def test_every_accepted_temperature_prints_as_a_plain_decimal_that_parses_back() -> None:
    values = [step / 100 for step in range(201)]
    assert [parse_temperature(temperature_text(value)) for value in values] == values


@pytest.mark.parametrize(("env", "expected"), [({"AI_TEMPERATURE": "0.4"}, 0.4), ({}, None)])
def test_cli_reads_the_run_temperature_from_env(tmp_path: Path, env, expected) -> None:
    (tmp_path / "app.py").write_text("")
    args = build_parser().parse_args(["evaluate", str(tmp_path), "-d", "security"])
    inputs = ResolvedInputs(src=tmp_path, language="python", manifest=None, dims_data={})
    with patch("quodeq.cli_evaluation.get_ai_model", return_value="m"):
        config = build_run_config(
            args, inputs=inputs, reports_root=tmp_path, evidence_dir=tmp_path,
            env={"HOME": str(tmp_path), **env},
        )
    assert config.options.ai_temperature == expected


class _StubJobs:
    def __init__(self) -> None:
        self.env: dict = {}

    def start_job(self, cmd, launch=None):
        self.env = launch.env
        return {"jobId": "test"}


@pytest.mark.parametrize(("temperature", "exported"), [(0.7, "0.7"), (0.0, "0"), (0.01, "0.01"), (2.0, "2"), (None, None)])
def test_temperature_exported_to_the_run_env(tmp_path: Path, temperature, exported) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    jobs = _StubJobs()
    FilesystemActionProvider(job_manager=jobs).start_evaluation(
        repo=str(repo), reports_dir=str(tmp_path / "reports"),
        options=EvaluationOptions(ai_temperature=temperature),
    )
    assert jobs.env.get("AI_TEMPERATURE") == exported


@pytest.mark.parametrize(("temperature", "exported"), [(None, None), (0.3, "0.3")])
def test_the_server_s_own_ai_temperature_never_reaches_a_run(tmp_path: Path, monkeypatch, temperature, exported) -> None:
    """A run started from the app carries only the temperature its request asked for."""
    monkeypatch.setenv("AI_TEMPERATURE", "1.5")
    repo = tmp_path / "repo"
    repo.mkdir()
    jobs = _StubJobs()
    FilesystemActionProvider(job_manager=jobs).start_evaluation(
        repo=str(repo), reports_dir=str(tmp_path / "reports"),
        options=EvaluationOptions(ai_temperature=temperature),
    )
    assert jobs.env.get("AI_TEMPERATURE") == exported


class _CapturingProvider(ActionProvider):
    def __init__(self, captured: dict) -> None:
        self.captured = captured

    def start_evaluation(self, repo, reports_dir, options: EvaluationOptions):
        self.captured["options"] = options
        return {"jobId": "j1", "status": "running", "logs": []}

    def __getattr__(self, name):  # every other ActionProvider call is unused here
        return lambda *a, **k: {}


class TestEvaluateRoute:
    def _post(self, tmp_path: Path, body: dict) -> tuple[int, dict, dict]:
        captured: dict = {}
        client = create_app(_CapturingProvider(captured)).test_client()
        with patch("pathlib.Path.home", new=classmethod(lambda cls: tmp_path)):
            response = client.post(
                "/api/evaluations", json={"repo": str(tmp_path), "aiModel": "m", **body},
                headers={"Origin": "http://localhost"},
            )
        return response.status_code, captured, response.get_json()

    def test_negative_zero_reaches_the_options_as_zero(self, tmp_path: Path) -> None:
        status, captured, _ = self._post(tmp_path, {"aiCmd": "ollama", "aiTemperature": -0.0})
        assert status == HTTPStatus.ACCEPTED
        assert str(captured["options"].ai_temperature) == "0.0"

    @pytest.mark.parametrize("temperature", [0, 0.7, 2, 0.01, 1.25])
    def test_temperature_in_range_reaches_the_options(self, tmp_path: Path, temperature) -> None:
        status, captured, _ = self._post(tmp_path, {"aiCmd": "ollama", "aiTemperature": temperature})
        assert status == HTTPStatus.ACCEPTED
        assert captured["options"].ai_temperature == temperature

    def test_no_temperature_leaves_the_default(self, tmp_path: Path) -> None:
        status, captured, _ = self._post(tmp_path, {"aiCmd": "ollama"})
        assert status == HTTPStatus.ACCEPTED
        assert captured["options"].ai_temperature is None

    @pytest.mark.parametrize("temperature", [-0.5, 2.5, "0.7", True, 0.00001, 0.7000001])
    def test_bad_temperature_is_rejected_without_echo(self, tmp_path: Path, temperature) -> None:
        status, captured, body = self._post(tmp_path, {"aiCmd": "ollama", "aiTemperature": temperature})
        assert status == HTTPStatus.BAD_REQUEST
        assert body["error"] == "Temperature must be a number from 0 to 2 with at most two decimals."
        assert "options" not in captured

    @pytest.mark.parametrize("provider", ["claude", "openrouter", "custom"])
    def test_a_provider_that_is_not_a_local_model_server_takes_no_temperature(
        self, tmp_path: Path, provider,
    ) -> None:
        status, captured, body = self._post(tmp_path, {"aiCmd": provider, "aiTemperature": 0.5})
        assert status == HTTPStatus.BAD_REQUEST
        assert body["error"] == "This provider has no temperature setting. Only llamacpp, ollama, omlx take one."
        assert "options" not in captured

    def test_without_aicmd_the_server_default_provider_decides(self, tmp_path: Path, monkeypatch) -> None:
        monkeypatch.setenv("AI_CMD", "ollama")
        status, captured, _ = self._post(tmp_path, {"aiTemperature": 0.5})
        assert status == HTTPStatus.ACCEPTED
        assert captured["options"].ai_temperature == 0.5
