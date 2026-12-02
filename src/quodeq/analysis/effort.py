"""The run's effort (AI_EFFORT) checked against what its models offer, and as a thinking level.

The rules are ``core.run.effort`` (levels) and ``core.run.run_models`` (which
models the calls go to, resolved as the run resolves them). This reads the
provider and effort the environment selects, for ``quodeq evaluate``'s check
before the run starts and for the levels ``settings.json`` records. What the
model server says a model has comes from the caller (*thinking_values*): the
adapter lives in ``llm_bridge``, which this layer does not import.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from quodeq.analysis._api_thinking import REASONING_LEVELS as THINKING_LEVELS
from quodeq.analysis._api_thinking import reasoning_level
from quodeq.analysis.provider_cache import get_provider_configs
from quodeq.config.analysis_env import subagent_model_override
from quodeq.core.run.effort import ModelLevels, effort_error, models_effort_error, models_effort_levels
from quodeq.core.run.run_models import pool_model, run_models
from quodeq.shared.utils import get_ai_cmd, get_ai_effort

__all__ = [
    "THINKING_LEVELS", "ThinkingValues", "effort_error", "reasoning_level",
    "run_effort_error", "run_model_levels",
]

# (provider, model) -> the thinking values the model server lists for that
# model, or None when it cannot tell.
ThinkingValues = Callable[[str | None, str | None], Sequence[object] | None]


def run_model_levels(
    provider: str | None, ai_model: str | None, subagent_model: str | None,
    env: Mapping[str, str] | None, thinking_values: ThinkingValues,
) -> tuple[ModelLevels, ...]:
    """The levels each model the run calls offers: its own model and its pool's,
    resolved as the run resolves them (``core.run.run_models``)."""
    configs = get_provider_configs()
    environ = dict(env) if env is not None else None
    pool = pool_model(subagent_model, subagent_model_override(environ), ai_model)
    models = run_models(configs.get(provider or "", {}), ai_model, pool)
    return models_effort_levels(provider, configs, models, lambda model: thinking_values(provider, model))


def run_effort_error(
    env: Mapping[str, str] | None, *, ai_model: str | None, subagent_model: str | None,
    thinking_values: ThinkingValues,
) -> str | None:
    """The AI_EFFORT error for the provider *env* selects and the run's models, or None.

    The model server is only asked when an effort is set: Default needs no check.
    """
    environ = dict(env) if env is not None else None
    provider, effort = get_ai_cmd(environ), get_ai_effort(environ)
    if not effort:
        return None
    levels = run_model_levels(provider, ai_model, subagent_model, env, thinking_values)
    error = models_effort_error(effort, levels)
    return f"AI_EFFORT={effort!r} for {provider}: {error}" if error else None
