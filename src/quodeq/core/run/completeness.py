"""Whether a run that ran to its end read every file it set out to read (pure).

A run whose process finished cleanly can still have left files unread: the
time limit ran out, a dimension stopped after failures in a row, or some
files came back as errors. Such a run is incomplete: its state stays
``done`` and ``status.json`` carries an ``incomplete_reason``; its score
covers only the files it read and is shown as partial. The decision is
taken from the run's ``Coverage`` (summed over its dimensions) and the exit
reason the lifecycle recorded.
"""
from __future__ import annotations

from enum import StrEnum

from quodeq.core.run.coverage import Coverage
from quodeq.core.run.exit_reason import DEADLINE_EXIT_REASONS, ExitReason

# Exit reasons that mean the run stopped work before its time was up:
# the failure-streak breaker, or dimensions it then never started. Files
# left unread for no recorded reason (a dimension that ended on an error)
# read as failures, never as a stop the run did not make.
_STOP_EXIT_REASONS: frozenset[str] = frozenset({
    ExitReason.FAILURE_STREAK, ExitReason.CANCELLED, "incomplete_dimensions",
})


class IncompleteReason(StrEnum):
    """Why a finished run left files unread, as stored in ``status.json``."""

    TIME_LIMIT = "time_limit"  # the run's time budget ran out
    STOPPED = "stopped"  # a dimension stopped after failures in a row
    FAILURES = "failures"  # files or a whole dimension came back as errors; nothing stopped early


def incomplete_reason(coverage: Coverage | None, exit_reason: str | None) -> IncompleteReason | None:
    """Why the run is incomplete, or None when it read every file.

    A run with no coverage record (written before coverage existed, or one
    that recorded nothing) is not judged: None. The stop that cut the run
    short outranks the failures it may also have had, since it is what left
    the bulk of the files unread.
    """
    if coverage is None or coverage.complete:
        return None
    if exit_reason in DEADLINE_EXIT_REASONS:
        return IncompleteReason.TIME_LIMIT
    if exit_reason in _STOP_EXIT_REASONS:
        return IncompleteReason.STOPPED
    return IncompleteReason.FAILURES

