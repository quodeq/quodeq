"""Which efforts a run may ask for, and whether it asked for one of them (pure).

Each provider lists its levels in ``ai_providers.json`` (``effort_levels``):
the CLI levels for a CLI, the thinking levels for a model server. A model
server that says which levels each of its models has (Ollama's
``thinking.values``) is asked instead, so the levels are the model's own. The
API and ``quodeq evaluate`` both refuse any other level before the run
starts: a run never falls back or maps to a level nobody asked for.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

# The level that turns thinking off, and the one that turns it on for a model
# whose thinking is a plain switch (Ollama ``thinking.values`` [false, true]).
EFFORT_OFF = "none"
EFFORT_ON = "on"

# Where a run's levels came from, as ``settings.json`` records it.
LEVELS_FROM_MODEL = "model"
LEVELS_FROM_PROVIDER = "provider"


@dataclass(frozen=True)
class EffortLevels:
    """The levels a run may ask for, and whether the model or the provider listed them."""

    levels: tuple[str, ...]
    source: str


def model_effort_levels(thinking_values: Sequence[object]) -> tuple[str, ...]:
    """A model's own thinking values in quodeq's vocabulary, in the model's order.

    ``false`` is ``none`` (thinking off). ``true`` is ``on`` only for a model
    whose thinking is a plain switch: a model that also names its levels is
    asked by name, since "on" would leave the level to the server. Named
    levels are kept as they are.
    """
    named = [v for v in thinking_values if isinstance(v, str) and v]
    has_named_level = any(v != EFFORT_OFF for v in named)
    levels: list[str] = []
    for value in thinking_values:
        if value is False:
            level = EFFORT_OFF
        elif value is True:
            level = None if has_named_level else EFFORT_ON
        else:
            level = value if isinstance(value, str) and value else None
        if level is not None and level not in levels:
            levels.append(level)
    return tuple(levels)


def run_effort_levels(
    provider: str | None, provider_configs: Mapping[str, dict],
    thinking_values: Sequence[object] | None = None,
) -> EffortLevels:
    """The levels a run on *provider* may ask for.

    *thinking_values* is what the model server says the selected model has,
    or None when the server cannot tell (or was not asked): the provider's
    own list then applies.
    """
    if thinking_values is not None:
        return EffortLevels(model_effort_levels(thinking_values), LEVELS_FROM_MODEL)
    listed = provider_configs.get(provider or "", {}).get("effort_levels", ())
    return EffortLevels(tuple(listed), LEVELS_FROM_PROVIDER)


def effort_error(provider: str | None, effort: str | None, provider_configs: Mapping[str, dict]) -> str | None:
    """Why *provider* cannot run at *effort* by its own list, or None when it can
    (or no effort is asked). ``models_effort_error`` checks the run's models.

    The message names the accepted levels, never *effort*, so a caller can
    show it without echoing its input.
    """
    return models_effort_error(effort, (ModelLevels(None, run_effort_levels(provider, provider_configs)),))


@dataclass(frozen=True)
class ModelLevels:
    """The levels one of the run's models offers (*model* None: the run names no model)."""

    model: str | None
    offered: EffortLevels


def models_effort_levels(
    provider: str | None, provider_configs: Mapping[str, dict], models: Sequence[str],
    thinking_values: Callable[[str], Sequence[object] | None],
) -> tuple[ModelLevels, ...]:
    """The levels each of *models* offers (``run_models``); the provider's when
    the run names no model. *thinking_values* asks the model server for one model."""
    if not models:
        return (ModelLevels(None, run_effort_levels(provider, provider_configs)),)
    return tuple(
        ModelLevels(model, run_effort_levels(provider, provider_configs, thinking_values(model)))
        for model in models
    )


def models_effort_error(
    effort: str | None, levels: Sequence[ModelLevels], *, name_model: bool = True,
) -> str | None:
    """Why the run cannot ask for *effort*: the first of its models that lacks
    it, named when the levels are its own (unless *name_model* is False, for
    a caller that must not echo its input). None when every model offers it."""
    if not effort:
        return None
    for entry in levels:
        if effort in entry.offered.levels:
            continue
        if not entry.offered.levels:
            return "This provider has no effort setting."
        if entry.offered.source == LEVELS_FROM_MODEL:
            holder = f"Model {entry.model}" if name_model else "This model"
            return f"Unsupported effort. {holder} accepts: {', '.join(entry.offered.levels)}."
        return f"Unsupported effort. This provider accepts: {', '.join(entry.offered.levels)}."
    return None
