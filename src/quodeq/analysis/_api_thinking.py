"""Thinking level for direct model calls.

Calls go out with thinking off: most local models then answer at once, and
with it on some burn thousands of hidden tokens before the JSON. A model that
keeps reasoning anyway spends its whole output budget before writing a
finding, so its answer comes back truncated however small the batch is. Such
a model is asked again at the lowest level that lets it think, and when that
answer is complete the model is remembered for the rest of the process.
"""
from __future__ import annotations

import dataclasses
import threading
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from quodeq.analysis._api_call import ApiRunnerConfig

# ``reasoning_effort`` values sent with a call.
REASONING_OFF = "none"
REASONING_LOW = "low"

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
