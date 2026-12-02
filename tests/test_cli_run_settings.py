"""The run-level settings record: resolved values and where they came from."""
from __future__ import annotations

import argparse
import socket

from quodeq.cli_run_settings import record_run_settings, run_settings
from quodeq.analysis.runner import AnalysisOptions
from quodeq.analysis.run_types import RunConfig
from quodeq.data.fs.run_settings_store import read_run_settings
from quodeq.shared.constants import DEFAULT_TIME_LIMIT


def _config(**options) -> RunConfig:
    return RunConfig(src=".", language="python", options=AnalysisOptions(**options))


def _args(**values) -> argparse.Namespace:
    return argparse.Namespace(**{"pool_budget": None, "require_complete": False, **values})


def test_defaults_are_resolved_and_marked_default():
    run, sources = run_settings(_args(), _config(), provider="ollama", model="gemma", env={}, argv=[])
    assert (run["provider"], run["model"], run["time_limit_s"], run["time_limit_auto"]) == (
        "ollama", "gemma", DEFAULT_TIME_LIMIT, True)
    assert (run["require_complete"], run["clean_scan"], run["n_subagents"]) == (False, False, 1)
    assert set(sources.values()) == {"default"}


def test_flags_win_and_are_marked_flag():
    args = _args(pool_budget=1200, require_complete=True)
    config = _config(time_limit=1200, max_subagents=2, incremental=False)
    run, sources = run_settings(args, config, provider="ollama", model="gemma", env={},
                                argv=["--time-limit", "1200", "--n-subagents=2", "--require-complete"])
    assert (run["time_limit_s"], run["time_limit_auto"], run["require_complete"], run["clean_scan"]) == (
        1200, False, True, True)
    assert (sources["time_limit_s"], sources["n_subagents"], sources["require_complete"]) == ("flag",) * 3


def test_environment_values_are_marked_env():
    env = {"QUODEQ_TIME_LIMIT": "300", "AI_EFFORT": "high", "QUODEQ_REQUIRE_COMPLETE": "1", "AI_MODEL": "m"}
    run, sources = run_settings(_args(), _config(time_limit=300, ai_effort="high"), provider="ollama",
                                model="m", env=env, argv=[])
    assert (run["effort"], run["require_complete"]) == ("high", True)
    assert [sources[k] for k in ("time_limit_s", "effort", "require_complete", "model")] == ["env"] * 4


def test_record_writes_settings_json(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.argv", ["quodeq", "evaluate"])
    record_run_settings(_args(), _config(), tmp_path, provider="ollama", model="gemma",
                        thinking_values=lambda *_: None)
    record = read_run_settings(tmp_path)
    assert record["run"]["provider"] == "ollama"
    assert "quodeq_version" in record["run"]
    assert record["run"]["effort_levels"] == [
        {"model": "gemma", "levels": ["none", "minimal", "low", "medium", "high"], "source": "provider"}]


def test_record_states_the_levels_each_model_offered(tmp_path, monkeypatch):
    monkeypatch.setattr("sys.argv", ["quodeq", "evaluate"])
    by_model = {"gemma4": [False, True], "qwen": [False, "low"]}
    record_run_settings(_args(), _config(ai_effort="none", subagent_model="qwen"), tmp_path, provider="ollama",
                        model="gemma4", thinking_values=lambda _p, model: by_model[model])
    record = read_run_settings(tmp_path)
    assert record["run"]["effort_levels"] == [
        {"model": "gemma4", "levels": ["none", "on"], "source": "model"},
        {"model": "qwen", "levels": ["none", "low"], "source": "model"},
    ]


def test_recording_with_the_real_adapter_opens_no_socket(tmp_path, monkeypatch):
    """The autouse guard (tests/_offline_thinking_levels.py) keeps every run
    record off a real Ollama; without it this test fails."""
    monkeypatch.setattr("sys.argv", ["quodeq", "evaluate"])

    def refuse(*_a, **_k):
        raise AssertionError("a test opened a socket")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    record_run_settings(_args(), _config(), tmp_path, provider="ollama", model="gemma")
    assert read_run_settings(tmp_path)["run"]["effort_levels"][0]["source"] == "provider"
