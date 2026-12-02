"""The exit codes of ``quodeq evaluate`` and how a finished run maps to them (pure).

| Code | Meaning |
|---|---|
| 0 | The run finished. It may be partial: a run cut by the time limit keeps what it read, and the next run carries on. |
| 1 | The run could not start or failed. |
| 2 | Bad command-line arguments (argparse), or an AI_EFFORT the provider does not take. |
| 4 | The run finished but a dimension stopped after files failed in a row: its report rests on part of the files. |
| 5 | ``--require-complete`` was asked and the run left files unread: time limit, failed files, or dimensions not reached. |

3 is ``quodeq status``'s "not running", so ``evaluate`` does not use it.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from quodeq.core.run.coverage import Coverage
from quodeq.core.run.dimensions import DimState
from quodeq.core.run.exit_reason import ExitReason

# Why a dimension was left INCOMPLETE when the failure-streak breaker stopped
# it before any file succeeded (analysis/errors.py REASON_CIRCUIT_BREAKER and
# REASON_AGENT_FAILURE_STREAK), so its findings were never kept.
_BREAKER_INCOMPLETE_REASONS = frozenset({"circuit_breaker", "agent_failure_streak"})


class RunExitCode(IntEnum):
    """What ``quodeq evaluate`` returns to the shell."""

    OK = 0
    ERROR = 1
    BAD_ARGUMENTS = 2
    STOPPED_BY_FAILURES = 4
    INCOMPLETE = 5


# Run reasons that mean files were left unread even when no coverage record says so.
_INCOMPLETE_RUN_REASONS = frozenset({
    ExitReason.TIME_LIMIT, ExitReason.DEADLINE, ExitReason.FAILURE_STREAK, "incomplete_dimensions",
})


@dataclass(frozen=True, slots=True)
class RunOutcome:
    """What a finished run recorded about itself, as the exit code reads it."""

    exit_reason: str | None
    dimensions: Mapping[str, Any]
    coverage: Coverage | None = None


def is_incomplete(outcome: RunOutcome) -> bool:
    """True when the run left any file unread, for any reason.

    Covers a coverage record short of its total (files failed or not
    reached), a dimension that did not finish, and a run reason that says
    the run stopped early.
    """
    if outcome.coverage is not None and not outcome.coverage.complete:
        return True
    if outcome.exit_reason in _INCOMPLETE_RUN_REASONS:
        return True
    return any(
        isinstance(record, Mapping) and record.get("state") != DimState.DONE
        for record in outcome.dimensions.values()
    )


def stopped_by_failures(run_exit_reason: str | None, dimensions: Mapping[str, Any]) -> bool:
    """True when the run, or any of its dimensions, was stopped by files failing in a row.

    The run's own reason is not enough: a time limit set on the run as a
    whole outranks a dimension's ``failure_streak`` there, and a dimension
    the breaker stopped before any file succeeded is left ``incomplete``
    with the breaker's reason, while the run reads ``incomplete_dimensions``.
    """
    if run_exit_reason == ExitReason.FAILURE_STREAK:
        return True
    for record in dimensions.values():
        if not isinstance(record, Mapping):
            continue
        if record.get("exit_reason") == ExitReason.FAILURE_STREAK:
            return True
        if record.get("reason") in _BREAKER_INCOMPLETE_REASONS:
            return True
    return False


def run_exit_code(pipeline_code: int, outcome: RunOutcome, *, require_complete: bool = False) -> int:
    """The process exit code for a run whose pipeline returned *pipeline_code*.

    A pipeline that already failed keeps its own code. A run stopped by
    failures is 4 either way; with *require_complete*, any other
    incomplete run is 5. Otherwise a finished run is 0, a time-limited one
    included.
    """
    if pipeline_code != RunExitCode.OK:
        return pipeline_code
    if stopped_by_failures(outcome.exit_reason, outcome.dimensions):
        return RunExitCode.STOPPED_BY_FAILURES
    if require_complete and is_incomplete(outcome):
        return RunExitCode.INCOMPLETE
    return RunExitCode.OK
