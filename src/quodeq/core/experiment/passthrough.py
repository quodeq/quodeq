"""``extra_args`` and ``extra_env``: passed to every run as given, but never over a fixed setting or the cell.

The runner sets the provider, model, the varied factor, the sampling
settings, the output cap, the time limit and the strict exit itself, per
run. A plan that passed one of them again through the pass-through lists
would run with settings the plan does not show, so it is refused.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from quodeq.core.experiment.fields import Section, kind_of

# Set by the runner from the plan and the cell; extra_env may not set them.
RUNNER_ENV = frozenset({
    "AI_PROVIDER", "AI_MODEL", "AI_EFFORT", "QUODEQ_REASONING_EFFORT", "AI_TEMPERATURE", "AI_SEED",
    "QUODEQ_MAX_OUTPUT_TOKENS", "QUODEQ_FILES_PER_CALL", "QUODEQ_REQUIRE_COMPLETE",
    "QUODEQ_TIME_LIMIT", "QUODEQ_POOL_BUDGET",
})
# Passed by the runner from the plan; extra_args may not pass them again.
RUNNER_ARGS = frozenset({
    "-o", "--output", "-d", "--dimensions", "--n-subagents", "--max-subagents", "--time-limit",
    "--pool-budget", "--require-complete", "--clean-scan", "--incremental",
})


def extra_args(section: Section, key: str) -> tuple[str, ...]:
    """The pass-through command line arguments, none of them one the runner passes."""
    values = section.items(key, required=False, empty_ok=True)
    if values is None:
        return ()
    bad = [v for v in values if not isinstance(v, str) or not v]
    if bad:
        section.problem(f"{section.place(key)} must hold only non-empty text, got {bad!r}")
        return ()
    clash = sorted({v.split("=", 1)[0] for v in values} & RUNNER_ARGS)
    if clash:
        section.problem(f"{section.place(key)} may not pass {clash}: the runner passes them from the plan")
    return tuple(values)


def extra_env(section: Section, key: str) -> tuple[tuple[str, str], ...]:
    """The pass-through environment as sorted (name, value) pairs, none of them one the runner sets."""
    if not section.present(key, required=False):
        return ()
    value: Any = section.data[key]
    if not isinstance(value, Mapping):
        section.problem(f"{section.place(key)} must be an object of NAME: text, got {kind_of(value)}")
        return ()
    bad = sorted(k for k, v in value.items() if not isinstance(v, str))
    if bad:
        section.problem(f"{section.place(key)} values must be text; not text for {bad}")
        return ()
    clash = sorted(set(value) & RUNNER_ENV)
    if clash:
        section.problem(f"{section.place(key)} may not set {clash}: the runner sets them from the plan")
    return tuple(sorted(value.items()))
