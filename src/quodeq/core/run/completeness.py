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
from typing import Any

from quodeq.core.run.coverage import Coverage
from quodeq.core.run.exit_reason import DEADLINE_EXIT_REASONS, ExitReason

# Exit reasons that mean the run stopped work before its time was up:
# the failure-streak breaker, or dimensions it never started (after the
# breaker, or because the run's output pipe broke). Files
# left unread for no recorded reason (a dimension that ended on an error)
# read as failures, never as a stop the run did not make.
_STOP_EXIT_REASONS: frozenset[str] = frozenset({
    ExitReason.FAILURE_STREAK, ExitReason.CANCELLED, "incomplete_dimensions",
})


# The word a finished run's log stream ends on when the run is incomplete,
# in place of ``done`` (api/_log_tail_helpers.stream_terminal_state). Not a
# run state: on disk the run stays ``done``.
INCOMPLETE_END = "incomplete"


class IncompleteReason(StrEnum):
    """Why a finished run left files unread, as stored in ``status.json``."""

    TIME_LIMIT = "time_limit"  # the run's time budget ran out
    STOPPED = "stopped"  # failures in a row, a broken pipe or unreached dimensions cut the run short
    FAILURES = "failures"  # files or a whole dimension came back as errors; nothing stopped early


def incomplete_reason(coverage: Coverage | None, exit_reason: str | None) -> IncompleteReason | None:
    """Why the run is incomplete, or None when it read every file.

    A run with no coverage record (written before coverage existed, or one
    stopped before any dimension recorded its counts) is judged by its exit
    reason alone: incomplete when the time limit or a stop cut it short,
    else not judged (None). A run that read no file because it had none
    to read (``Coverage(0, 0)``) is complete. The stop that cut the run
    short outranks the failures it may also have had, since it is what left
    the bulk of the files unread.
    """
    if coverage is None:
        return _stop_reason(exit_reason)
    if coverage.complete:
        return None
    return _stop_reason(exit_reason) or IncompleteReason.FAILURES


def _stop_reason(exit_reason: str | None) -> IncompleteReason | None:
    """The reason a recorded stop gives, or None when nothing stopped the run."""
    if exit_reason in DEADLINE_EXIT_REASONS:
        return IncompleteReason.TIME_LIMIT
    if exit_reason in _STOP_EXIT_REASONS:
        return IncompleteReason.STOPPED
    return None


def completeness_wire(coverage: Coverage | None, reason: str | None) -> dict[str, Any]:
    """The ``coverage`` and ``incompleteReason`` keys an API row of an incomplete run carries.

    Empty for a run that is not incomplete (*reason* None), so a complete
    run's payload stays exactly as it was. Counts are file analyses (files
    x dimensions), the same unit as ``status.json``.
    """
    if reason is None:
        return {}
    out: dict[str, Any] = {"incompleteReason": reason}
    if coverage is not None:
        out["coverage"] = {
            "filesTotal": coverage.files_total,
            "filesRead": coverage.files_read,
            "filesFailed": coverage.files_failed,
            "filesNotReached": coverage.files_not_reached,
            "filesExcluded": coverage.files_excluded,
        }
    return out
