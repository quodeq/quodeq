"""File priority scoring — ranks source files by analysis importance.

This module is the public entry point.  Implementation is split across:
- priority_config: configuration loading and shared constants
- priority_scoring: individual scoring layers
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from quodeq.analysis.subagents._git_scoring import compute_git_scores
from quodeq.analysis.subagents.priority_config import (
    ScoringInputs,
    LANG_ALIASES,
    load_priority_config,
    reset_priority_config_cache,
)
from quodeq.analysis.subagents.priority_scoring import (
    compute_base_score,
    compute_dimension_boost,
    compute_fan_in,
    compute_previous_violations,
)
from quodeq.core.observability import NULL_LOG, LogSink

# Re-export everything that consumers import from this module
__all__ = [
    "LANG_ALIASES",
    "ScoringInputs",
    "compute_base_score",
    "compute_dimension_boost",
    "compute_fan_in",
    "compute_git_scores",
    "compute_previous_violations",
    "load_priority_config",
    "reset_priority_config_cache",
    "PriorityContext",
    "RankedFiles",
    "prioritize_files",
    "rank_files",
]

_DEFAULT_FAN_IN_DIVISOR = 3
_DEFAULT_FAN_IN_MAX = 5
_DEFAULT_PREV_VIOLATIONS_MAX = 5


@dataclass
class PriorityContext:
    """Optional scoring context for file prioritization."""
    category: str | None = None
    language: str | None = None
    evidence_dir: Path | None = None
    config: Any = None
    log: LogSink = NULL_LOG
    # False leaves the previous run's violations out of the ranking: a clean
    # scan reads nothing from earlier runs (see ``analysis.file_order``).
    use_previous_run: bool = True
    # None = production default (load_priority_config(), looked up at call
    # time so tests can inject a fixed config without patching the loader).
    priority_config: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class RankedFiles:
    """Files in priority order, and the ones the previous run's violations scored."""
    files: list[str]
    previous_run_scored: frozenset[str]


def prioritize_files(
    files: list[str],
    src: Path,
    dimension: str,
    *,
    context: PriorityContext | None = None,
) -> list[str]:
    """Score and sort files by analysis priority (highest first), ties by path.

    See ``analysis.file_order`` for why the order matters and what it reads.
    """
    return rank_files(files, src, dimension, context=context).files


def rank_files(
    files: list[str],
    src: Path,
    dimension: str,
    *,
    context: PriorityContext | None = None,
) -> RankedFiles:
    """``prioritize_files``, also naming the files the previous run's violations scored."""
    category = context.category if context else None
    language = context.language if context else None
    evidence_dir = context.evidence_dir if context else None
    config = context.config if context else None
    log = context.log if context else NULL_LOG
    use_previous_run = context.use_previous_run if context else True
    injected_priority_config = context.priority_config if context else None
    priority_config = (
        injected_priority_config if injected_priority_config is not None
        else load_priority_config()
    )
    fan_in_divisor = priority_config.get("fan_in_divisor", _DEFAULT_FAN_IN_DIVISOR)
    fan_in_max = priority_config.get("fan_in_max", _DEFAULT_FAN_IN_MAX)
    max_prev_violations = priority_config.get("previous_violations_max", _DEFAULT_PREV_VIOLATIONS_MAX)

    # Batch computations (one pass each)
    fan_in = compute_fan_in(files, src, language or "", config=priority_config) if language else {}
    git_scores = compute_git_scores(files, src, config=priority_config)
    prev_violations = (
        compute_previous_violations(config, evidence_dir, dimension)
        if evidence_dir and config and use_previous_run else {}
    )

    inputs = ScoringInputs(
        fan_in=fan_in, fan_in_divisor=fan_in_divisor, fan_in_max=fan_in_max,
        git_scores=git_scores, prev_violations=prev_violations,
        max_prev_violations=max_prev_violations, log=log,
    )
    scored = _score_files(files, src, dimension, category, inputs)
    scored.sort(key=lambda x: (-x[0], x[1]))
    return RankedFiles(
        files=[f for _, f in scored],
        previous_run_scored=frozenset(f for f in files if prev_violations.get(f, 0) > 0),
    )


def _score_files(
    files: list[str], src: Path, dimension: str, category: str | None,
    inputs: ScoringInputs,
) -> list[tuple[float, str]]:
    """Compute composite priority scores for each file."""
    scored: list[tuple[float, str]] = []
    for f in files:
        base = compute_base_score(f, category)
        file_size = 0
        try:
            file_size = (src / f).stat().st_size
        except OSError as exc:
            inputs.log.debug(f"file size unavailable for {f}: {exc}")
        dim_boost = compute_dimension_boost(f, dimension, file_size=file_size)
        fi_raw = inputs.fan_in.get(f, 0)
        fi_score = min(inputs.fan_in_max, fi_raw / inputs.fan_in_divisor) if fi_raw > 0 else 0
        git_score = inputs.git_scores.get(f, 0)
        pv_count = inputs.prev_violations.get(f, 0)
        pv_score = min(inputs.max_prev_violations, pv_count)
        total = base + dim_boost + fi_score + git_score + pv_score
        scored.append((total, f))
    return scored
