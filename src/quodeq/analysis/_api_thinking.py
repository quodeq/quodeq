"""Thinking level for direct model calls.

Calls go out with thinking off: most local models then answer at once, and
with it on some burn thousands of hidden tokens before the JSON. A model that
keeps reasoning anyway spends its whole output budget before writing a
finding, so its answer comes back truncated however small the batch is. Such
a model is asked again at the lowest level that lets it think, and when that
answer is complete the model is remembered for the rest of the process.

That retry only runs when the run left the effort on Default. An effort the
user picked (AI_EFFORT) is sent with every call, ``none`` included, and never
raised: an experiment must run at the level it asked for, and a cut answer
then only takes the halving retry.
"""
from __future__ import annotations

import dataclasses
import threading
from typing import TYPE_CHECKING

from quodeq.core.run.effort import EFFORT_ON

if TYPE_CHECKING:
    from quodeq.analysis._api_call import ApiRunnerConfig

# ``reasoning_effort`` values sent with a call.
REASONING_OFF = "none"
REASONING_LOW = "low"
# Every level a run may send, as is: the model servers' ``effort_levels``
# (ai_providers.json) and the levels Ollama models define themselves
# (``thinking.values``; ``on`` stands for the plain ``true`` of a model whose
# thinking is a switch, see ``core.run.effort``). Which of them the selected
# model takes is checked when the run starts.
REASONING_LEVELS = frozenset({
    REASONING_OFF, EFFORT_ON, "minimal", REASONING_LOW, "medium", "high", "xhigh", "max",
})

# (api_base, model) pairs that only answer with thinking allowed. Kept for the
# process, not the dispatch call: a dimension's files arrive a few per call,
# and each call would otherwise pay for a truncated answer to find out again.
_needs_thinking: set[tuple[str, str]] = set()
_needs_thinking_lock = threading.Lock()


def with_thinking_allowed(config: ApiRunnerConfig) -> ApiRunnerConfig | None:
    """*config* with thinking at its lowest level, or None when it is
    already allowed and there is nothing left to try."""
    if config.reasoning_effort != REASONING_OFF:
        return None
    return dataclasses.replace(config, reasoning_effort=REASONING_LOW)


def remember_needs_thinking(config: ApiRunnerConfig) -> None:
    """Record that *config*'s model, on its server, answers with thinking allowed."""
    with _needs_thinking_lock:
        _needs_thinking.add((config.api_base, config.model))


def apply_learned_thinking(config: ApiRunnerConfig) -> ApiRunnerConfig:
    """*config* with thinking allowed when its model is known to need it."""
    with _needs_thinking_lock:
        known = (config.api_base, config.model) in _needs_thinking
    return (with_thinking_allowed(config) or config) if known else config


def reasoning_level(effort: str | None) -> str:
    """The thinking level sent for *effort* (the run's AI_EFFORT); off when unset.

    Raises ValueError for a level no model server takes. The run start
    already refuses any level the selected model lacks
    (``analysis.effort.run_effort_error``); a silent fallback here would send
    a level nobody asked for.
    """
    if not effort:
        return REASONING_OFF
    if effort not in REASONING_LEVELS:
        raise ValueError(
            f"Effort {effort!r} is not a thinking level. Model servers take: "
            f"{', '.join(sorted(REASONING_LEVELS))}."
        )
    return effort
