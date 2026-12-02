"""Which models a run's calls go to (pure).

A dimension runs either as one agent on the run's model or as a pool whose
agents use the pool model. Either falls back to the provider's own default
model (``ai_providers.json`` ``model``) when nothing chose one. The run, the
effort check and ``settings.json`` all resolve the models here, so the model
whose levels are checked is the model the calls go to.
"""
from __future__ import annotations

from collections.abc import Mapping


def provider_model(model: str | None, provider_cfg: Mapping[str, object]) -> str | None:
    """*model*, or the provider's default model when none was chosen."""
    default = provider_cfg.get("model")
    return model or (default if isinstance(default, str) and default else None)


def pool_model(subagent_model: str | None, subagent_override: str | None, ai_model: str | None) -> str | None:
    """The model a pool's agents use: the run's subagent model, else the
    environment's override (SUBAGENT_MODEL / QUODEQ_SUBAGENT_MODEL), else the run's model."""
    return subagent_model or subagent_override or ai_model


def run_models(
    provider_cfg: Mapping[str, object], ai_model: str | None, pool: str | None,
) -> tuple[str, ...]:
    """Every model the run may call: its own and its pool's, each with the
    provider default applied, without repeats."""
    models: list[str] = []
    for model in (provider_model(ai_model, provider_cfg), provider_model(pool, provider_cfg)):
        if model and model not in models:
            models.append(model)
    return tuple(models)
