"""The exit codes of ``quodeq evaluate`` and how a finished run maps to them (pure).

| Code | Meaning |
|---|---|
| 0 | The run finished. It may be partial: a run cut by the time limit keeps what it read, and the next run carries on. |
| 1 | The run could not start or failed. |
| 2 | Bad command-line arguments (argparse). |
| 4 | The run finished but a dimension stopped after files failed in a row: its report rests on part of the files. |

3 is ``quodeq status``'s "not running", so ``evaluate`` does not use it.
"""
from __future__ import annotations

from collections.abc import Mapping
from enum import IntEnum
from typing import Any

from quodeq.core.run.exit_reason import ExitReason

# Why a dimension was left INCOMPLETE when the failure-streak breaker stopped
# it before any file succeeded (analysis/errors.py REASON_CIRCUIT_BREAKER and
# REASON_AGENT_FAILURE_STREAK), so its findings were never kept.
_BREAKER_INCOMPLETE_REASONS = frozenset({"circuit_breaker", "agent_failure_streak"})


class RunExitCode(IntEnum):
    """What ``quodeq evaluate`` returns to the shell."""

    OK = 0
    ERROR = 1
    STOPPED_BY_FAILURES = 4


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


def run_exit_code(pipeline_code: int, run_exit_reason: str | None, dimensions: Mapping[str, Any]) -> int:
    """The process exit code for a run whose pipeline returned *pipeline_code*.

    A pipeline that already failed keeps its own code; a run that finished
    is 0 unless a dimension was stopped by failures.
    """
    if pipeline_code != RunExitCode.OK:
        return pipeline_code
    if stopped_by_failures(run_exit_reason, dimensions):
        return RunExitCode.STOPPED_BY_FAILURES
    return RunExitCode.OK
