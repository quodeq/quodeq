"""An effort the provider does not take is refused before the run, never swapped for another."""
from __future__ import annotations

import argparse
from unittest.mock import patch

import pytest

from quodeq.analysis.effort import THINKING_LEVELS, effort_error, reasoning_level, run_effort_error
from quodeq.analysis.provider_cache import get_provider_configs
from quodeq.core.types.provider import ProviderType

_CONFIGS = {"ollama": {"type": "api", "effort_levels": ["none", "low"]}, "gemini": {"type": "cli"}}


@pytest.mark.parametrize("effort", [None, "", "none", "low"])
def test_no_effort_or_a_listed_level_is_accepted(effort):
    assert effort_error("ollama", effort, _CONFIGS) is None


def test_an_unlisted_level_names_the_accepted_ones_without_echoing_it():
    message = effort_error("ollama", "xhigh", _CONFIGS)
    assert message == "Unsupported effort. This provider accepts: none, low."


@pytest.mark.parametrize("provider", ["gemini", "unknown"])
def test_a_provider_without_levels_takes_no_effort(provider):
    assert effort_error(provider, "low", _CONFIGS) == "This provider has no effort setting."


def test_the_run_error_names_the_variable_value_and_provider():
    with patch("quodeq.analysis.effort.get_provider_configs", return_value=_CONFIGS):
        message = run_effort_error(
            {"AI_CMD": "ollama", "AI_EFFORT": "max"}, ai_model="m", subagent_model=None,
            thinking_values=lambda *_: None,
        )
    assert message.startswith("AI_EFFORT='max' for ollama: Unsupported effort. This provider accepts")


def test_without_a_model_the_provider_default_is_the_model_checked():
    asked = []
    run_effort_error(
        {"AI_CMD": "ollama", "AI_EFFORT": "minimal"}, ai_model=None, subagent_model=None,
        thinking_values=lambda provider, model: asked.append(model) or [False, True],
    )
    assert asked == [get_provider_configs()["ollama"]["model"]]


def test_the_pool_model_is_checked_too():
    by_model = {"qwen": [False, "low"], "gemma": [False, True]}
    message = run_effort_error(
        {"AI_CMD": "ollama", "AI_EFFORT": "low", "QUODEQ_SUBAGENT_MODEL": "gemma"}, ai_model="qwen",
        subagent_model=None, thinking_values=lambda _p, model: by_model[model],
    )
    assert message == "AI_EFFORT='low' for ollama: Unsupported effort. Model gemma accepts: none, on."


def test_model_servers_take_every_thinking_level_minimal_included():
    for provider_id in ("ollama", "omlx", "llamacpp"):
        assert get_provider_configs()[provider_id]["effort_levels"] == ["none", "minimal", "low", "medium", "high"]
    assert reasoning_level("minimal") == "minimal"


def test_every_model_server_level_is_a_thinking_level():
    """A level a local provider lists must reach its calls as itself."""
    for provider_id, cfg in get_provider_configs().items():
        if cfg.get("type") == ProviderType.API:
            assert set(cfg.get("effort_levels", ())) <= THINKING_LEVELS, provider_id


def test_reasoning_level_is_off_on_default_and_refuses_unknown_levels():
    assert (reasoning_level(None), reasoning_level("medium")) == ("none", "medium")
    with pytest.raises(ValueError, match="not a thinking level"):
        reasoning_level("bogus")


def test_evaluate_exits_2_before_any_check_when_the_effort_is_refused(monkeypatch, capsys):
    from quodeq.cli import run_evaluate
    monkeypatch.setenv("AI_CMD", "ollama")
    monkeypatch.setenv("AI_MODEL", "gemma4")
    monkeypatch.setenv("AI_EFFORT", "low")
    with patch("quodeq.cli_evaluation.check_evaluate_prereqs") as prereqs, \
         patch("quodeq.cli_evaluation.model_thinking_values", return_value=[False, True]):
        assert run_evaluate(argparse.Namespace()) == 2
    prereqs.assert_not_called()
    assert "AI_EFFORT='low' for ollama: Unsupported effort. Model gemma4 accepts: none, on." in (
        capsys.readouterr().err)
