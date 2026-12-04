"""The effort a run asks for is the one its model calls send, and settings.json says so."""
from __future__ import annotations

import argparse
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from quodeq.analysis.run_types import RunConfig
from quodeq.analysis.runner import AnalysisOptions
from quodeq.analysis.subprocess import AnalysisConfig, run_analysis
from quodeq.cli_run_settings import record_run_settings
from quodeq.data.fs.run_settings_store import read_run_settings

pytest.importorskip("openai", reason="requires the openai SDK")

# The model's /api/show thinking.values, as the fake server lists them.
_MODEL_VALUES = [False, "minimal", "low", "high", "xhigh"]
_OLLAMA = {"ollama": {"type": "api", "model": "m", "api_base": "http://localhost:11434/v1"}}


class _FakeClient:
    def __init__(self, **_kwargs):
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def _create(self, **_kwargs):
        msg = SimpleNamespace(content='{"findings": []}')
        return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=msg)])


def _record_for(tmp_path: Path, monkeypatch, effort: str | None, *, adaptive_retries: bool = True) -> dict:
    """Run one API dimension the way ``quodeq evaluate`` does and read its settings.json."""
    monkeypatch.setattr("sys.argv", ["quodeq", "evaluate"])
    repo, run_dir = tmp_path / "repo", tmp_path / "run"
    repo.mkdir()
    run_dir.mkdir()
    (repo / "main.py").write_text("x = 1\n")
    run_config = RunConfig(src=str(repo), language="python", run_dir=run_dir,
                           options=AnalysisOptions(ai_model="m", ai_effort=effort))
    args = argparse.Namespace(pool_budget=None, require_complete=False)
    record_run_settings(args, run_config, run_dir, provider="ollama", model="m",
                        thinking_values=lambda *_: _MODEL_VALUES)
    cfg = AnalysisConfig(ai_cmd="ollama", ai_model="m", ai_effort=effort, dimension="security",
                         jsonl_file=tmp_path / "e.jsonl", run_config=run_config,
                         adaptive_retries=adaptive_retries)
    with patch("quodeq.analysis.subprocess.get_provider_configs", return_value=_OLLAMA), \
         patch("quodeq.analysis._api_batch.assemble_api_prompt", return_value="prompt"), \
         patch("openai.OpenAI", side_effect=_FakeClient):
        run_analysis(repo, "unused", tmp_path / "s.stream", cfg)
    return read_run_settings(run_dir)


@pytest.mark.parametrize("effort, thinking", [
    ("none", False), ("minimal", True), ("low", True), ("high", True), ("xhigh", True),
])
def test_the_asked_effort_is_the_one_sent(tmp_path, monkeypatch, effort, thinking):
    record = _record_for(tmp_path, monkeypatch, effort)
    assert record["run"]["effort"] == record["api"]["reasoning_effort"] == effort
    assert effort in record["run"]["effort_levels"][0]["levels"]
    assert (record["api"]["enable_thinking"], record["api"]["truncated_retry"]) == (thinking, "halves")


def test_default_effort_sends_thinking_off_and_may_raise_it(tmp_path, monkeypatch):
    record = _record_for(tmp_path, monkeypatch, None)
    assert (record["run"]["effort"], record["api"]["reasoning_effort"]) == (None, "none")
    assert record["api"]["truncated_retry"] == "halves_then_thinking"


@pytest.mark.parametrize("effort", [None, "high"])
def test_without_adaptive_retries_a_cut_answer_is_never_sent_again(tmp_path, monkeypatch, effort):
    record = _record_for(tmp_path, monkeypatch, effort, adaptive_retries=False)
    assert record["api"]["truncated_retry"] == "none"


def test_the_record_names_the_file_order_rule(tmp_path, monkeypatch):
    record = _record_for(tmp_path, monkeypatch, None)
    # No queue was built for this dimension, so no previous run ranked its files.
    assert (record["api"]["file_order"], record["api"]["file_order_previous_run"]) == (
        "priority_then_path", False)


def _recorded_previous_run(tmp_path: Path, run_config) -> bool:
    from quodeq.analysis.api_call_settings import ApiRunnerConfig, record_call_settings

    cfg = SimpleNamespace(run_config=run_config, dimension="security", context_size=0)
    record_call_settings(cfg, ApiRunnerConfig(model="m", api_base="http://localhost:11434/v1"), {})
    return read_run_settings(tmp_path)["api"]["file_order_previous_run"]


def test_the_record_says_whether_the_previous_run_ranked_the_queue(tmp_path):
    ranked = RunConfig(src=str(tmp_path), language="python", run_dir=tmp_path)
    ranked.previous_run_ranked["security"] = True
    assert _recorded_previous_run(tmp_path, ranked) is True


def test_a_run_config_without_options_records_no_previous_run(tmp_path):
    bare = SimpleNamespace(run_dir=tmp_path)
    assert _recorded_previous_run(tmp_path, bare) is False
