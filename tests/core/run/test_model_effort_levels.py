"""A run's levels are the model's own when its server lists them, else the provider's."""
from __future__ import annotations

import pytest

from quodeq.core.run.effort import (
    LEVELS_FROM_MODEL, LEVELS_FROM_PROVIDER, model_effort_levels, models_effort_error, models_effort_levels,
    run_effort_levels,
)

_CONFIGS = {"ollama": {"effort_levels": ["none", "minimal", "low", "medium", "high"]}}

# What Ollama 0.40.18 lists in /api/show thinking.values (2026-12-02).
_GEMMA = [False, True]
_QWEN = [False, "low", "medium", "xhigh"]
_INKLING = [False, True, "none", "minimal", "low", "medium", "high", "xhigh", "max"]


@pytest.mark.parametrize(("values", "levels"), [
    (_GEMMA, ("none", "on")),
    (_QWEN, ("none", "low", "medium", "xhigh")),
    (_INKLING, ("none", "minimal", "low", "medium", "high", "xhigh", "max")),
    ([False], ("none",)),
    ([True], ("on",)),
])
def test_thinking_values_read_in_our_vocabulary(values, levels):
    assert model_effort_levels(values) == levels


def test_the_model_list_wins_over_the_provider_list():
    offered = run_effort_levels("ollama", _CONFIGS, _QWEN)
    assert (offered.levels, offered.source) == (("none", "low", "medium", "xhigh"), LEVELS_FROM_MODEL)


def test_without_model_values_the_provider_list_applies():
    offered = run_effort_levels("ollama", _CONFIGS, None)
    assert (offered.levels, offered.source) == (tuple(_CONFIGS["ollama"]["effort_levels"]), LEVELS_FROM_PROVIDER)


@pytest.mark.parametrize(("values", "effort"), [(_GEMMA, "low"), (_GEMMA, "high"), (_QWEN, "high"), (_QWEN, "minimal")])
def test_a_level_the_model_lacks_is_refused_even_if_the_provider_lists_it(values, effort):
    accepted = ", ".join(model_effort_levels(values))
    levels = models_effort_levels("ollama", _CONFIGS, ["m"], lambda _model: values)
    assert models_effort_error(effort, levels) == f"Unsupported effort. Model m accepts: {accepted}."
    assert models_effort_error(effort, levels, name_model=False) == f"Unsupported effort. This model accepts: {accepted}."


@pytest.mark.parametrize(("values", "effort"), [(_GEMMA, "on"), (_GEMMA, "none"), (_QWEN, "xhigh"), (_QWEN, None)])
def test_a_level_the_model_has_is_accepted(values, effort):
    assert models_effort_error(effort, models_effort_levels("ollama", _CONFIGS, ["m"], lambda _model: values)) is None


def test_every_model_of_the_run_must_offer_the_level():
    by_model = {"gemma": _GEMMA, "qwen": _QWEN}
    levels = models_effort_levels("ollama", _CONFIGS, ["qwen", "gemma"], by_model.get)
    assert models_effort_error("low", levels) == "Unsupported effort. Model gemma accepts: none, on."
    assert models_effort_error("none", levels) is None


def test_a_run_without_a_model_is_checked_against_the_provider():
    levels = models_effort_levels("ollama", _CONFIGS, [], lambda _model: _GEMMA)
    assert [(e.model, e.offered.source) for e in levels] == [(None, LEVELS_FROM_PROVIDER)]
