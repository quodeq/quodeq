"""The call settings a dimension records are the ones its calls send."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("openai", reason="requires the openai SDK")

from quodeq.analysis.api_call_settings import ApiRunnerConfig, call_settings, record_call_settings
from quodeq.data.fs.run_settings_store import read_run_settings

_LOCAL = "http://localhost:11434/v1"


def test_local_call_records_the_default_output_cap_and_thinking_off():
    settings = call_settings(ApiRunnerConfig(model="gemma", api_base=_LOCAL), env={})
    assert (settings["max_tokens"], settings["reasoning_effort"], settings["enable_thinking"]) == (8192, "none", False)
    assert (settings["temperature"], settings["read_timeout_s"]) == (0.1, 500.0)
    assert settings["sources"] == {
        "temperature": "default", "max_tokens": "default", "read_timeout_s": "default", "context_size": "default",
    }


def test_a_temperature_the_run_set_is_recorded_as_sent_and_marked_env():
    config = ApiRunnerConfig(model="gemma", api_base=_LOCAL, temperature=0.7)
    settings = call_settings(config, env={"AI_TEMPERATURE": "0.7"})
    assert (settings["temperature"], settings["sources"]["temperature"]) == (0.7, "env")


def test_env_overrides_are_resolved_and_marked_as_env():
    env = {"QUODEQ_MAX_OUTPUT_TOKENS": "0", "QUODEQ_API_READ_TIMEOUT": "900"}
    config = ApiRunnerConfig(model="gemma", api_base=_LOCAL, max_tokens_override=0, read_timeout_s=900)
    settings = call_settings(config, env=env)
    assert (settings["max_tokens"], settings["read_timeout_s"]) == (None, 900.0)
    assert (settings["sources"]["max_tokens"], settings["sources"]["read_timeout_s"]) == ("env", "env")


def test_read_timeout_scales_with_the_pool_on_a_local_server():
    settings = call_settings(ApiRunnerConfig(model="gemma", api_base=_LOCAL, n_subagents=3), env={})
    assert (settings["read_timeout_s"], settings["n_subagents"]) == (1500.0, 3)


def test_api_base_and_key_never_carry_a_secret():
    config = ApiRunnerConfig(model="m", api_base="https://u:pw@example.test/v1?token=t", api_key="sk-secret")
    settings = call_settings(config, env={})
    assert settings["api_base"] == "https://example.test/v1"
    assert "sk-secret" not in repr(settings)


def test_record_writes_into_the_run_dir(tmp_path):
    cfg = SimpleNamespace(run_config=SimpleNamespace(run_dir=tmp_path), dimension="security", context_size=4096)
    record_call_settings(cfg, ApiRunnerConfig(model="gemma", api_base=_LOCAL, context_size=4096), env={})
    api = read_run_settings(tmp_path)["api"]
    assert (api["model"], api["context_size"], api["sources"]["context_size"]) == ("gemma", 4096, "provider")


def test_record_without_a_run_dir_writes_nothing(tmp_path):
    cfg = SimpleNamespace(run_config=None, dimension="security", context_size=0)
    record_call_settings(cfg, ApiRunnerConfig(model="gemma", api_base=_LOCAL), env={})
    assert list(tmp_path.iterdir()) == []


def test_the_call_default_is_the_run_default():
    """ApiRunnerConfig's own default and the run's default name one temperature."""
    from quodeq.core.run.temperature import DEFAULT_TEMPERATURE
    assert ApiRunnerConfig(model="gemma", api_base=_LOCAL).temperature == DEFAULT_TEMPERATURE


def test_no_seed_is_recorded_as_none_with_no_source():
    settings = call_settings(ApiRunnerConfig(model="gemma", api_base=_LOCAL), env={})
    assert settings["seed"] is None
    assert "seed" not in settings["sources"]


def test_a_seed_the_run_set_is_recorded_as_sent_and_marked_env():
    settings = call_settings(ApiRunnerConfig(model="gemma", api_base=_LOCAL, seed=42), env={"AI_SEED": "42"})
    assert (settings["seed"], settings["sources"]["seed"]) == (42, "env")


def _recorded_api(tmp_path, **kwargs) -> dict:
    cfg = SimpleNamespace(run_config=SimpleNamespace(run_dir=tmp_path), dimension="security", context_size=0)
    record_call_settings(cfg, ApiRunnerConfig(model="gemma", api_base=_LOCAL), env={}, **kwargs)
    return read_run_settings(tmp_path)["api"]


@pytest.mark.parametrize(("kwargs", "recorded"), [
    ({}, (3, "default")),
    ({"files_per_call": 3}, (3, "env")),
    ({"files_per_call": 1}, (1, "env")),
    ({"queued": False}, (None, "default")),
    ({"queued": False, "files_per_call": 3}, (None, "env")),
    ({"queued": False, "files_per_call": 2}, (2, "env")),
])
def test_the_record_states_the_files_per_call_that_applies(tmp_path, kwargs, recorded):
    """Off a queue the usual batching carries at most 3 files; the single-agent
    run without a queue has no count limit (None) unless one is set below 3."""
    api = _recorded_api(tmp_path, **kwargs)
    assert (api["batching"], api["files_per_call"], api["sources"]["files_per_call"]) == ("size_budgeted", *recorded)
